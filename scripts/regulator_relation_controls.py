"""Authored controls for driven rail MOS and conditional regulator relations.

Real transistor circuits exercise decompose; explicitly synthetic stage tags
isolate route-witness validation. No simulation, electrical qualification,
pytest, opaque-device guessing or reserved corpus cases are involved.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import sys

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))

from spice_canonical.canonical_netlist import from_text  # noqa: E402
from netlist_decomposition import decompose, measurement_candidates  # noqa: E402
from netlist_decomposition.engine import BlockCandidate, BlockIndex, CircuitGraph  # noqa: E402
from recognition_corpus import renamed_match  # noqa: E402

RAILS = {"vdd_nets": ["vdd"], "vss_nets": ["0"]}
REGULATOR_MEASUREMENTS = {"load_regulation", "line_regulation", "dropout_voltage", "load_step_response", "loop_response"}
RELATIONS = {"driven_rail_mos", "pass_device_candidate", "regulator_loop_candidate"}


def parsed(body):
    text = ("* Authored regulator-relation control\n.model N NMOS\n.model P PMOS\n"
            ".subckt DUT vdd vout vref ctrl fb aux\n" + body + ".ends DUT\n")
    result = from_text(text, spice_format="ngspice")
    return text, result.subcircuits[0], result.diagnostics


def fixture(polarity="P", feedback="direct", reference="vref", multistage=False):
    input_net = "vout" if feedback == "direct" else "fb"
    body = (f"M1 left {input_net} tail 0 N\nM2 right {reference} tail 0 N\n"
            "MT tail ctrl 0 0 N\nML1 left left vdd vdd P\nML2 right left vdd vdd P\n")
    gate = "right"
    if multistage:
        body += "MS gate2 right vdd vdd P\nMF gate2 bias 0 0 N\nMR bias bias 0 0 N\n"
        gate = "gate2"
    body += (f"MPASS vout {gate} vdd vdd P\n" if polarity == "P"
             else f"MPASS vdd {gate} vout 0 N\n")
    if feedback == "divider":
        body += "RU vout fb 20k\nRD fb 0 10k\n"
    elif feedback == "opaque":
        body += "Xfeedback vout fb 0 unavailable_divider\n"
    return body + "CL vout 0 1u\nRL vout 0 1k\nIL vout 0 DC 1m\n"


def real_cases():
    for polarity in ("P", "N"):
        for feedback in ("direct", "divider"):
            yield {"name": f"{polarity.lower()}_{feedback}", "body": fixture(polarity, feedback),
                   "driven": True, "loop": True, "feedback": feedback, "polarity": polarity}
        yield {"name": f"{polarity.lower()}_multistage", "body": fixture(polarity, multistage=True),
               "driven": True, "loop": True, "feedback": "direct", "polarity": polarity, "multistage": True}
        yield {"name": f"{polarity.lower()}_open", "body": fixture(polarity, "open"),
               "driven": True, "loop": False}
        for reference in ("vdd", "0"):
            yield {"name": f"{polarity.lower()}_reference_{reference}", "body": fixture(polarity, reference=reference),
                   "driven": True, "loop": True, "feedback": "direct", "polarity": polarity, "reference": reference}
    body = fixture()
    for name, changed, driven in (
        ("wrong_pass_supply", body.replace("MPASS vout right vdd", "MPASS vout right aux"), False),
        ("nmos_sink_not_pass", body.replace("MPASS vout right vdd vdd P", "MPASS vout right 0 0 N"), False),
        ("pass_control_unattached", body.replace("MPASS vout right", "MPASS vout unconnected"), False),
        ("equal_feedback_reference_gates", body.replace("M2 right vref", "M2 right vout"), False),
        ("opaque_feedback", fixture(feedback="opaque"), True),
        ("divider_undeclared_return", fixture(feedback="divider").replace("RD fb 0", "RD fb aux"), True),
        ("divider_extra_branch", fixture(feedback="divider") + "REXTRA fb aux 10k\n", True),
    ):
        yield {"name": name, "body": changed, "driven": driven, "loop": False,
               "opaque": name == "opaque_feedback"}
    yield {"name": "malformed_pass_missing_gate", "body": body, "mutate": "missing_gate", "driven": False, "loop": False}
    yield {"name": "direct_without_return_context", "body": body, "rails": {"vdd_nets": ["vdd"]},
           "driven": True, "loop": False}
    for name, changed in (
        ("unrelated_declared_return", body),
        ("return_touching_only_gate_and_bulk", body.replace("M1 left vout tail 0", "M1 left vout tail phantom")
         .replace("MT tail ctrl", "MT tail phantom")),
    ):
        yield {"name": name, "body": changed, "rails": {"vdd_nets": ["vdd"], "vss_nets": ["0", "phantom"]},
               "driven": True, "loop": True, "feedback": "direct", "polarity": "P"}


def serial(tag):
    return {**asdict(tag), "members": sorted(tag.members)}


def synthetic(variant):
    """Deliberate stage evidence isolates relation validation, not stage discovery."""
    body = ("M1 a vout tail 0 N\nM2 b vref tail 0 N\nMMID mid a 0 0 N\n"
            "MEND control mid 0 0 N\nMSECONDARY unused a 0 0 N\n"
            "MPASS vout control vdd vdd P\nRSHARED unused 0 1k\n")
    text, circuit, _ = parsed(body)
    graph, blocks = CircuitGraph(circuit, **RAILS), BlockIndex()
    blocks.add(BlockCandidate("normal_transistor", frozenset({"MPASS"}),
                             (("device", ("MPASS",)),),
                             (("drain", "vout"), ("gate", "control"), ("source", "vdd")),
                             (("mos_type", "pmos"),)), rule="Synthetic transistor witness")
    root_members, mid_members, end_members = {"M1", "M2"}, {"MMID"}, {"MEND"}
    if variant == "transitive_overlap":
        root_members.add("RSHARED")
        end_members.add("RSHARED")
    if variant == "pass_in_ancestor":
        root_members.add("MPASS")
    if variant == "pass_in_driver":
        end_members.add("MPASS")
    if variant == "upstream_output_controls_driver":
        end_members.add("MSECONDARY")
    roots = (("in_1", "vout"), ("in_2", "vout" if variant == "equal_root_inputs" else "vref"),
             ("out_1", "a"), ("out_2", "b"))
    stage_specs = [(root_members, roots), (mid_members, (("in_1", "a"), ("out_1", "mid"))),
                   (end_members, (("in_1", "mid"), ("out_1", "control")))]
    stages = []
    for members, nets in stage_specs:
        blocks.add(BlockCandidate("amplification_stage_candidate", frozenset(members),
                                 (("transconductance", tuple(sorted(members))),), nets,
                                 (("operation", "unresolved"),)), rule="Synthetic stage witness")
        stages.append(blocks.of_kind("amplification_stage_candidate")[-1])
    for index, (producer, consumer) in enumerate(zip(stages, stages[1:])):
        if index == 0 and variant == "missing_route":
            continue
        signal = producer.net_for("out_1")
        roles = (("producer", tuple(sorted(producer.members))), ("consumer", tuple(sorted(consumer.members))))
        target = consumer.id
        input_role = "in_1"
        if index == 0:
            if variant == "forged_signal":
                signal = "unconnected"
            elif variant == "stale_edge_projection":
                # Edge roles are a redundant projection. Referenced stage
                # objects and their actual interfaces remain the route proof.
                roles = (("producer", ()), ("consumer", ()))
            elif variant == "unknown_consumer_tag":
                target = "amplification_stage_candidate:9999"
            elif variant == "wrong_consumer_input":
                input_role = "in_2"
        blocks.add(BlockCandidate("stage_signal_connection", producer.members | consumer.members, roles,
                                 (("signal", signal),), (("producer_tag", producer.id), ("consumer_tag", target),
                                 ("consumer_input", input_role), ("relation", "local_signal_attachment"),
                                 ("operation", "unresolved"))), rule="Synthetic edge witness")
    from netlist_decomposition.regulators import resolve_output_relations
    resolve_output_relations(graph, blocks)
    return text, blocks.as_tuple()


def run():
    checks, rows = [], []

    def check(name, passed, detail=None):
        checks.append({"name": name, "passed": bool(passed), **({"detail": detail} if detail is not None else {})})

    def inspect(name, tags, loop_expected, driven_expected, case=None):
        by_id = {t.id: t for t in tags}
        driven = [t for t in tags if t.kind == "driven_rail_mos" and t.devices_for("device") == ("MPASS",)]
        loops = [t for t in tags if t.kind == "regulator_loop_candidate" and t.devices_for("pass_device") == ("MPASS",)]
        passes = [t for t in tags if t.kind == "pass_device_candidate" and "MPASS" in t.members]
        check(name + "/driven_evidence", bool(driven) == driven_expected, [serial(t) for t in driven])
        check(name + "/loop_evidence", bool(loops) == loop_expected, [serial(t) for t in loops])
        check(name + "/pass_requires_loop", bool(passes) == loop_expected, [serial(t) for t in passes])
        check(name + "/unresolved_and_level", all(t.level == 4 and dict(t.properties).get("operation") == "unresolved"
                                                   for t in (*driven, *passes, *loops)))
        options = [c for c in measurement_candidates(tags) if c.measurement in REGULATOR_MEASUREMENTS]
        check(name + "/measurement_requires_loop", bool(options) == loop_expected)
        for i, neutral in enumerate(driven):
            driver = by_id.get(dict(neutral.properties).get("driver_tag"))
            check(name + f"/driver_{i}_proof", driver is not None and "MPASS" not in driver.members
                  and set(neutral.devices_for("driver")) == driver.members
                  and neutral.net_for("control") in {n for role, n in driver.nets if role.startswith("out_")})
            if case:
                check(name + f"/driver_{i}_configuration", dict(neutral.properties).get("configuration") ==
                      ("pmos_common_source" if case["polarity"] == "P" else "nmos_source_follower"))
        for i, loop in enumerate(loops):
            props = dict(loop.properties)
            references = [props.get("root_stage_tag"), props.get("driver_tag"), props.get("pass_tag"), props.get("driven_mos_tag")]
            if "feedback_network_tag" in props:
                references.append(props["feedback_network_tag"])
            references += [value for key, value in loop.properties if key.startswith("stage_path_") and key.endswith("_tag")]
            check(name + f"/loop_{i}_references", all(reference in by_id for reference in references))
            check(name + f"/loop_{i}_interfaces", loop.net_for("supply") == "vdd"
                  and loop.net_for("output") == "vout" and loop.net_for("return") == "0")
            check(name + f"/loop_{i}_own_devices", "MPASS" not in loop.devices_for("amplifier_devices"))
            check(name + f"/loop_{i}_sign_unresolved", props.get("feedback_sign") == "unresolved"
                  and props.get("reference_role") == "comparison_input")
            check(name + f"/loop_{i}_return_basis", props.get("return_basis") ==
                  ("divider_connection" if props.get("feedback_kind") == "resistive_divider" else "amplifier_rail_incidence"))
            if case:
                check(name + f"/loop_{i}_feedback", props.get("feedback_kind") ==
                      ("resistive_divider" if case["feedback"] == "divider" else "direct")
                      and loop.net_for("feedback") == ("fb" if case["feedback"] == "divider" else "vout")
                      and loop.net_for("reference") == case.get("reference", "vref")
                      and set(loop.devices_for("feedback_resistors")) == ({"RU", "RD"} if case["feedback"] == "divider" else set()))
                if case["feedback"] == "divider":
                    network = by_id.get(props.get("feedback_network_tag"))
                    check(name + f"/loop_{i}_divider_tap_context", network is not None
                          and props.get("feedback_tap_loading") == dict(network.properties).get("tap_loading")
                          and props.get("feedback_tap_scope") == dict(network.properties).get("tap_scope"))
                check(name + f"/loop_{i}_output_loads", set(loop.devices_for("load_capacitors")) == {"CL"}
                      and set(loop.devices_for("load_resistors")) == {"RL"}
                      and set(loop.devices_for("load_current_sources")) == {"IL"})
                if case.get("multistage"):
                    check(name + f"/loop_{i}_multistage_witness", props.get("root_stage_tag") != props.get("driver_tag")
                          and len([k for k, _ in loop.properties if k.startswith("stage_path_") and k.endswith("_tag")]) >= 2)
        return [serial(t) for t in tags if t.kind in RELATIONS]

    for case in real_cases():
        text, circuit, diagnostics = parsed(case["body"])
        if case.get("mutate") == "missing_gate":
            circuit = replace(circuit, devices=tuple(replace(d, connections=tuple(c for c in d.connections if c.pin != "g"))
                                                      if d.name == "MPASS" else d for d in circuit.devices))
        rails = case.get("rails", RAILS)
        tags = decompose(circuit, **rails)
        check(case["name"] + "/extraction", not diagnostics or (case.get("opaque", False)
              and all("unavailable_divider" in d.message for d in diagnostics)), [d.message for d in diagnostics])
        check(case["name"] + "/rename", renamed_match(circuit, tags, rails))
        relations = inspect(case["name"], tags, case["loop"], case["driven"], case if case["loop"] else None)
        rows.append({"name": case["name"], "basis": "real_transistor_decomposition", "netlist": text,
                     "mutation": case.get("mutate"), "rails": rails, "relations": relations})
    for variant in ("valid", "missing_route", "forged_signal", "stale_edge_projection", "unknown_consumer_tag",
                    "wrong_consumer_input", "transitive_overlap", "pass_in_ancestor", "pass_in_driver",
                    "upstream_output_controls_driver", "equal_root_inputs"):
        text, tags = synthetic(variant)
        relations = inspect("synthetic_" + variant, tags, variant in {"valid", "stale_edge_projection"}, variant != "pass_in_driver")
        rows.append({"name": "synthetic_" + variant, "basis": "synthetic_stage_and_edge_witnesses",
                     "netlist": text, "rails": RAILS, "relations": relations})
    sources = [Path(__file__), UNIT / "scripts/recognition_corpus.py", *sorted((UNIT / "src/netlist_decomposition").glob("*.py"))]
    return {"scope": "Authored structural regulator relations; no electrical or independent corpus qualification",
            "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
            "cases": rows, "checks": checks, "passed": sum(c["passed"] for c in checks), "total": len(checks)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"{result['passed']}/{result['total']} regulator-relation controls pass; {args.output}")
    return 0 if result["passed"] == result["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
