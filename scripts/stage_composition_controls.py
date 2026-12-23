"""Source-authored controls for automatic differential-stage composition.

These are static connectivity experiments, not simulated or held-out circuit
qualification. Expected memberships and roles come from the authored circuits.
One explicitly synthetic stage-level control isolates the ancestry exclusion.
Use the containing ASS .venv/bin/python; this script does not invoke pytest.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))

from spice_canonical.canonical_netlist import from_text  # noqa: E402
from netlist_decomposition import decompose  # noqa: E402
from netlist_decomposition.engine import BlockCandidate, BlockIndex, CircuitGraph  # noqa: E402
from netlist_decomposition.stages import _Stage, _inverting_stages  # noqa: E402
from recognition_corpus import renamed_match  # noqa: E402

RAILS = {"vdd_nets": ["vdd"], "vss_nets": ["0"]}
MODELS = "* Authored stage-composition control\n.model N NMOS\n.model P PMOS\n"


def parsed(body, ports="in1 in2 ctrl vdd"):
    text = MODELS + f".subckt DUT {ports}\n{body}.ends DUT\n"
    result = from_text(text, spice_format="ngspice")
    return text, result.subcircuits[0], result.diagnostics


def simple(polarity="N", *, cascoded=False, tail="mos", loads=True):
    rail, opposite, other = ("0", "vdd", "P") if polarity == "N" else ("vdd", "0", "N")
    a, b = ("low1", "low2") if cascoded else ("left", "right")
    body = f"M1 {a} in1 tail {rail} {polarity}\nM2 {b} in2 tail {rail} {polarity}\n"
    if cascoded:
        body += f"MC1 left cas {a} {rail} {polarity}\nMC2 right cas {b} {rail} {polarity}\n"
    if tail == "mos":
        body += f"MT tail ctrl {rail} {rail} {polarity}\n"
    elif tail == "ideal":
        body += f"IT tail {rail} DC 1u\n"
    elif tail == "ideal_reversed":
        body += f"IT {rail} tail DC -1u\n"
    elif tail == "paper":
        body += f"MR bias bias {rail} {rail} {polarity}\nMT tail bias {rail} {rail} {polarity}\n"
    if loads:
        body += f"ML1 left left {opposite} {opposite} {other}\nML2 right left {opposite} {opposite} {other}\n"
    return body


def cases():
    for polarity in ("N", "P"):
        for variant in ("external_gate", "clock_control", "ideal", "ideal_reversed", "boundary", "cascode"):
            tail = variant if variant in {"ideal", "ideal_reversed", "boundary"} else "mos"
            body = simple(polarity, tail=tail, cascoded=variant == "cascode")
            if variant == "clock_control":
                body += "VC ctrl 0 PULSE(0 1 0 1n 1n 5n 10n)\n"
            feeding = [] if tail == "boundary" else ["IT"] if tail.startswith("ideal") else ["MT"]
            yield {"name": f"{polarity.lower()}_{variant}", "body": body,
                   "ports": "in1 in2 ctrl cas vdd" + (" tail" if tail == "boundary" else ""),
                   "expected_inputs": [["M1", "M2"]], "expected_stage_count": 1,
                   "expected_tc": ["M1", "M2"] + (["MC1", "MC2"] if variant == "cascode" else []),
                   "expected_load": ["ML1", "ML2"], "expected_feeding": feeding,
                   "mechanism": "boundary_terminal" if tail == "boundary" else
                                "ideal_current_source" if tail.startswith("ideal") else "mos_stack",
                   "control_connection": "connected" if variant == "clock_control" else "gate_only",
                   "cascode": variant == "cascode"}
        for variant, body in (
            ("missing_load", simple(polarity, loads=False)),
            ("no_tail_evidence", simple(polarity, tail="none")),
            ("reciprocal_gates", simple(polarity).replace("left in1", "left right").replace("right in2", "right left")),
        ):
            yield {"name": f"{polarity.lower()}_{variant}", "body": body,
                   "ports": "in1 in2 ctrl vdd", "expected_stage_count": 0,
                   "expected_inputs": [["M1", "M2"]] if variant == "missing_load" else []}

    shared = """M1 left in1 tail1 0 N
M2 right in2 tail1 0 N
MT1 tail1 ctrl1 0 0 N
M3 left in3 tail2 0 N
M4 right in4 tail2 0 N
MT2 tail2 ctrl2 0 0 N
"""
    for has_load in (False, True):
        body = shared + ("ML1 left left vdd vdd P\nML2 right left vdd vdd P\n" if has_load else "")
        yield {"name": "independent_shared_outputs_" + ("with_load" if has_load else "without_load"),
               "body": body, "ports": "in1 in2 in3 in4 ctrl1 ctrl2 vdd",
               "expected_inputs": [["M1", "M2"], ["M3", "M4"]],
               "expected_stage_count": 2 if has_load else 0,
               "forbidden_load": ["M1", "M2", "M3", "M4", "MT1", "MT2"]}

    complementary = """M1 na in1 nt 0 N
M2 nb in2 nt 0 N
MR bias bias 0 0 N
MTN nt bias 0 0 N
M3 pa in1 pt vdd P
M4 pb in2 pt vdd P
MTP pt ctrl vdd vdd P
MLN1 na na vdd vdd P
MLN2 nb na vdd vdd P
MLP1 pa pa 0 0 N
MLP2 pb pa 0 0 N
"""
    yield {"name": "mixed_paper_and_inferred_complementary", "body": complementary,
           "ports": "in1 in2 ctrl vdd", "expected_inputs": [["M1", "M2"], ["M3", "M4"]],
           "expected_stage_count": 1, "expected_tc": ["M1", "M2", "M3", "M4"],
           "expected_load": ["MLN1", "MLN2", "MLP1", "MLP2"],
           "expected_feeding": ["MTN", "MTP"], "tc_type": "tcc", "allow_paper": True}
    yield {"name": "paper_stage_has_no_duplicate_candidate", "body": simple(tail="paper"),
           "ports": "in1 in2 vdd", "expected_inputs": [["M1", "M2"]],
           "expected_stage_count": 0, "allow_paper": True, "paper_count": 1}


def serial(tag):
    return {**asdict(tag), "members": sorted(tag.members)}


def run():
    checks, rows = [], []

    def check(name, passed, detail=None):
        checks.append({"name": name, "passed": bool(passed), **({"detail": detail} if detail is not None else {})})

    for case in cases():
        name = case["name"]
        text, circuit, diagnostics = parsed(case["body"], case["ports"])
        tags = decompose(circuit, **RAILS)
        inputs = [t for t in tags if t.kind == "differential_input"]
        stages = [t for t in tags if t.kind == "amplification_stage_candidate"]
        check(name + "/extraction", not diagnostics, [d.message for d in diagnostics])
        check(name + "/input_members", {t.members for t in inputs}
              == {frozenset(m) for m in case["expected_inputs"]})
        check(name + "/stage_count", len(stages) == case["expected_stage_count"], len(stages))
        check(name + "/unresolved_and_level", all(t.level == 4 and dict(t.properties).get("operation") == "unresolved"
                                                   for t in stages))
        check(name + "/rename", renamed_match(circuit, tags, RAILS))
        if not case.get("allow_paper"):
            check(name + "/no_paper_promotion", not any(t.kind in {"differential_pair", "amplification_stage"}
                                                       and {"M1", "M2"} <= t.members for t in tags))
        if "paper_count" in case:
            check(name + "/paper_count", sum(t.kind == "amplification_stage" for t in tags) == case["paper_count"])
        if "expected_tc" in case:
            check(name + "/component_roles", len(stages) == 1 and
                  set(stages[0].devices_for("transconductance")) == set(case["expected_tc"]) and
                  set(stages[0].devices_for("load")) == set(case["expected_load"]) and
                  set(stages[0].devices_for("feeding_devices")) == set(case["expected_feeding"]))
            check(name + "/pair_not_false_inverter", not any(t.kind == "analog_inverter"
                  and t.members & set(case["expected_tc"]) for t in tags))
        if "mechanism" in case:
            check(name + "/path_mechanism", len(stages) == 1 and
                  dict(stages[0].properties).get("path_1_mechanism") == case["mechanism"])
            check(name + "/diffusion_not_gate_is_current_entry", len(stages) == 1 and
                  stages[0].net_for("current_input_1") == "tail" and
                  all(net != "ctrl" for key, net in stages[0].nets if key.startswith("current_input_")))
            if case["mechanism"] == "mos_stack":
                check(name + "/gate_control", len(stages) == 1 and
                      stages[0].net_for("control_1_1") == "ctrl" and
                      dict(stages[0].properties).get("path_1_control_1_connection") == case["control_connection"])
            if case["mechanism"] == "boundary_terminal":
                check(name + "/no_invented_boundary_device", len(stages) == 1 and
                      stages[0].members == frozenset({"M1", "M2", "ML1", "ML2"}))
        if "forbidden_load" in case:
            check(name + "/other_input_is_not_load", all(not set(t.devices_for("load")) & set(case["forbidden_load"])
                                                         for t in stages))
        if "tc_type" in case:
            check(name + "/tc_type", len(stages) == 1 and dict(stages[0].properties).get("tc_type") == case["tc_type"])
        if name == "n_external_gate":
            for level in (1, 2, 3, 4):
                limited = decompose(circuit, max_level=level, **RAILS)
                check(name + f"/max_level_{level}", all(t.level is None or t.level <= level for t in limited)
                      and any(t.kind == "differential_input" for t in limited) == (level >= 2)
                      and any(t.kind == "amplification_stage_candidate" for t in limited) == (level == 4))
        rows.append({"name": name, "netlist": text,
                     "interpretations": [serial(t) for t in tags if t.kind in
                        {"differential_input", "differential_pair", "amplification_stage", "amplification_stage_candidate"}]})

    # The new unit deliberately shares one input gate, which would perturb
    # Eq.20's negative condition if the broader pair universe leaked into it.
    original = simple(tail="paper")
    addition = """Q1 xa in1 xt 0 N
Q2 xb extra xt 0 N
QT xt xctrl 0 0 N
QL1 xa xa vdd vdd P
QL2 xb xa vdd vdd P
""".replace("Q", "MX")
    text0, circuit0, _ = parsed(original)
    text1, circuit1, _ = parsed(original + addition, "in1 in2 ctrl extra xctrl vdd")
    old, new = decompose(circuit0, **RAILS), decompose(circuit1, **RAILS)
    core = frozenset(d.name for d in circuit0.devices)
    projection_kinds = {"differential_pair", "cascode_differential_pair", "transconductance", "load", "stage_bias", "amplification_stage"}

    def projection(tags):
        return {(t.kind, t.members, t.roles, t.nets, t.properties) for t in tags
                if t.kind in projection_kinds and t.members <= core}

    check("unrelated_new_input/paper_projection_preserved", projection(old) == projection(new))
    check("unrelated_new_input/actually_added", any(t.kind == "differential_input" and t.members == {"MX1", "MX2"} for t in new))
    rows.append({"name": "unrelated_new_input", "before_netlist": text0, "after_netlist": text1,
                 "before_paper_stages": [serial(t) for t in old if t.kind == "amplification_stage"],
                 "after_paper_stages": [serial(t) for t in new if t.kind == "amplification_stage"]})

    # An additional sink on the first-stage output forms an inverter using an
    # existing load transistor; it is not a new downstream stage.
    text, circuit, diagnostics = parsed(simple(tail="paper") + "Mextra right bias 0 0 N\n")
    tags = decompose(circuit, **RAILS)
    paper_stages = [t for t in tags if t.kind == "amplification_stage"]
    check("self_overlap/one_stage_only", len(paper_stages) == 1 and not diagnostics)
    check("self_overlap/no_stage_two", not any(dict(t.properties).get("stage_index") == "2" for t in paper_stages))
    rows.append({"name": "self_overlap", "netlist": text, "paper_stages": [serial(t) for t in paper_stages]})

    # Synthetic stage-level evidence isolates transitive overlap from parsing
    # or the upstream stage detector. The disjoint control must still compose.
    _, circuit, _ = parsed("MPold out driven vdd vdd P\nMsink out bias 0 0 N\n")
    graph = CircuitGraph(circuit, **RAILS)
    for overlap in (False, True):
        blocks = BlockIndex()
        blocks.add(BlockCandidate("current_mirror_branch", frozenset({"Msink"}),
                                  (("ordered_devices", ("Msink",)),),
                                  (("source", "0"), ("drain", "out")), (("mos_type", "nmos"),)), rule="Authored seed")
        blocks.add(BlockCandidate("analog_inverter", frozenset({"MPold", "Msink"}),
                                  (("stack_pmos", ("MPold",)), ("stack_nmos", ("Msink",))),
                                  (("output", "out"),)), rule="Authored seed")
        seeds = [_Stage(2, "as", frozenset({"prior_stage"}), ("driven",),
                        ancestor_members=frozenset({"MPold"}) if overlap else frozenset())]
        _inverting_stages(graph, blocks, seeds)
        observed = blocks.of_kind("amplification_stage")
        check("ancestor_overlap/" + ("reject_ancestor" if overlap else "allow_disjoint"), bool(observed) != overlap)

    # Exercise the symmetric-stage producer itself: the candidate third stage
    # reuses MPold from the first-stage seed. Forgetting ancestry on the ainvv
    # stage would make the downstream stage loop accept that reused device.
    symmetric_body = """Mvb1 first_a first_a vdd vdd P
Mvb2 first_b first_b vdd vdd P
Msym symout first_a vdd vdd P
MvbN symout symout 0 0 N
MPold final symout vdd vdd P
Mnext final ctrl 0 0 N
"""
    text, circuit, diagnostics = parsed(symmetric_body)
    graph, blocks = CircuitGraph(circuit, **RAILS), BlockIndex()
    for device, drain, source, doping in (("Mvb1", "first_a", "vdd", "pmos"),
                                          ("Mvb2", "first_b", "vdd", "pmos"),
                                          ("MvbN", "symout", "0", "nmos")):
        blocks.add(BlockCandidate("voltage_bias", frozenset({device}),
                                  (("ordered_devices", (device,)),),
                                  (("source", source), ("drain", drain)), (("mos_type", doping),)), rule="Authored seed")
    blocks.add(BlockCandidate("transistor_stack", frozenset({"Msym"}),
                              (("ordered_devices", ("Msym",)),),
                              (("source", "vdd"), ("drain", "symout")),
                              (("mos_type", "pmos"), ("member_classes", "nt"))), rule="Authored seed")
    blocks.add(BlockCandidate("current_mirror_branch", frozenset({"Mnext"}),
                              (("ordered_devices", ("Mnext",)),),
                              (("source", "0"), ("drain", "final")), (("mos_type", "nmos"),)), rule="Authored seed")
    blocks.add(BlockCandidate("analog_inverter", frozenset({"MPold", "Mnext"}),
                              (("stack_pmos", ("MPold",)), ("stack_nmos", ("Mnext",))),
                              (("output", "final"),)), rule="Authored seed")
    first_members = frozenset({"Mvb1", "Mvb2", "MPold"})
    seeds = [_Stage(1, "as", first_members, ("first_a", "first_b"), load_parts=((), ("Mvb1", "Mvb2"))),
             _Stage(2, "ainvc", frozenset({"known_stage"}), ("knownout",), bias_gates=("symout",),
                    ancestor_members=first_members)]
    _inverting_stages(graph, blocks, seeds)
    emitted = blocks.of_kind("amplification_stage")
    symmetric = [stage for stage in seeds if stage.stage_class == "ainvv"]
    check("symmetric_ancestor/actually_composed", len(symmetric) == 1 and not diagnostics)
    check("symmetric_ancestor/first_stage_retained", len(symmetric) == 1
          and first_members <= symmetric[0].ancestor_members)
    check("symmetric_ancestor/no_reused_third_stage", len(emitted) == 1
          and dict(emitted[0].properties).get("stage_class") == "ainvv")
    rows.append({"name": "symmetric_ancestor", "scope": "Synthetic upstream stage and bias tags; actual symmetric and inverting composition",
                 "netlist": text, "emitted": [serial(t) for t in emitted]})

    sources = [Path(__file__), UNIT / "scripts/recognition_corpus.py", *sorted((UNIT / "src/netlist_decomposition").glob("*.py"))]
    return {"scope": "Authored structural-composition controls; no simulation, pytest or independent accuracy claim",
            "python": sys.version, "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
            "circuits": rows, "checks": checks, "passed": sum(c["passed"] for c in checks), "total": len(checks)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"{result['passed']}/{result['total']} stage-composition controls pass; {args.output}")
    for check in result["checks"]:
        if not check["passed"]:
            print("FAILED", check["name"], check.get("detail", ""))
    return int(result["passed"] != result["total"])


if __name__ == "__main__":
    raise SystemExit(main())
