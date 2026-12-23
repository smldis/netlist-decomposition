"""Standalone analog composition controls and prospectively frozen source roles."""

from __future__ import annotations

import argparse
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import sys

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))

from spice_canonical.canonical_netlist import BlackBox, Circuit, Connection, Device  # noqa: E402
from netlist_decomposition import decompose, measurement_candidates  # noqa: E402
from netlist_decomposition.engine import BlockCandidate, BlockIndex, CircuitGraph  # noqa: E402
from netlist_decomposition.output_composition import resolve_output_compositions  # noqa: E402
from recognition_corpus import cases as corpus_cases, prepare, signature  # noqa: E402

KINDS = ("source_output_feedback_feed", "dual_control_output_pair",
         "output_pair_stage_connection", "stage_driven_output_pair")
RAILS = {"vdd_nets": ["hi"], "vss_nets": ["lo"]}


def mos(name, kind, d, g, s, b=None):
    return Device(name, kind, tuple(Connection(pin, net) for pin, net in
                                   zip(("d", "g", "s", "b"), (d, g, s, b or s))))


def alter(devices, name, *, pin=None, net=None, **fields):
    return tuple(replace(d, connections=tuple(replace(c, net=net) if c.pin == pin else c
                                              for c in d.connections), **fields)
                 if d.name == name and pin else replace(d, **fields)
                 if d.name == name else d for d in devices)


def feed_base(kind):
    rail, opposite, other = (("lo", "hi", "pmos") if kind == "nmos" else ("hi", "lo", "nmos"))
    return (mos("F", kind, "f", "input", "out", rail),
            mos("B", kind, "out", "f", rail),
            mos("P", other, "f", "bias", opposite),
            mos("R", other, "bias", "bias", opposite))


def feed_cases():
    for kind in ("nmos", "pmos"):
        b = feed_base(kind)
        rail, opposite, other = (("lo", "hi", "pmos") if kind == "nmos" else ("hi", "lo", "nmos"))
        def row(name, devices=b, count=1, **kw):
            return {"name": kind + "/" + name, "devices": devices, "feed_count": count, **kw}
        yield row("complete")
        yield row("reverse_occurrences", tuple(reversed(b)))
        yield row("body_separate", alter(b, "F", pin="b", net="well"))
        yield row("body_absent", alter(b, "F", connections=b[0].connections[:3]))
        yield row("mapped_wrapper", alter(b, "F", black_box=BlackBox("mapped_mos", "named")))
        yield row("input_is_rail", alter(b, "F", pin="g", net=opposite))
        yield row("additional_load", b + (Device("C", "capacitor", (Connection("p", "f"), Connection("n", rail))),))
        yield row("additional_output_branch", b + (mos("EX", kind, "out", "external", rail),))
        yield row("parallel_feed", b + (mos("P2", other, "f", "bias", opposite),), 2)
        yield row("weak_mirror_basis", b + (mos("SENSE", other, "unused", "f", opposite),))
        series = alter(alter(b, "P", pin="s", net="mid"), "R", pin="s", net="lower_bias")
        yield row("series_feed", series + (mos("PL", other, "mid", "lower_bias", opposite),
                                            mos("RL", other, "lower_bias", "lower_bias", opposite)))
        yield row("missing_feed", tuple(d for d in b if d.name != "P"), 0)
        yield row("unsupported_feed_control", tuple(d for d in b if d.name != "R"), 0)
        yield row("wrong_feed_rail", alter(b, "P", pin="s", net=rail), 0)
        yield row("feed_unknown_return", alter(b, "P", pin="s", net="local_return"), 0)
        yield row("wrong_feed_node", alter(b, "P", pin="d", net="other"), 0)
        yield row("wrong_feedback_gate", alter(b, "B", pin="g", net="other"), 0)
        yield row("wrong_feedback_output", alter(b, "B", pin="d", net="other"), 0)
        yield row("wrong_feedback_return", alter(b, "B", pin="s", net=opposite), 0)
        yield row("mixed_core", alter(b, "B", type=other), 0)
        yield row("feed_unknown_polarity", alter(b, "P", type="mosfet"), 0)
        yield row("core_diode", alter(b, "F", pin="g", net="f"), 0)
        yield row("core_source_short", alter(b, "F", pin="g", net="out"), 0)
        yield row("ambiguous_rails", b, 0, rails={"vdd_nets": ["hi", "lo"], "vss_nets": ["hi", "lo"]})
        for target in ("F", "B", "P"):
            device = next(d for d in b if d.name == target)
            for pin in ("d", "g", "s", "b"):
                variants = (("duplicate", device.connections + (next(c for c in device.connections if c.pin == pin),)),
                            ("empty", tuple(replace(c, net="") if c.pin == pin else c for c in device.connections)))
                if pin != "b":
                    variants += (("missing", tuple(c for c in device.connections if c.pin != pin)),)
                for label, connections in variants:
                    yield row(f"{target}_{pin}_{label}", alter(b, target, connections=connections), 0)


def stage(name, members, outputs, kind="amplification_stage"):
    return BlockCandidate(kind, frozenset(members), (("fixture_core", tuple(members)),),
                          tuple((f"out_{i}", net) for i, net in enumerate(outputs, 1)),
                          (("fixture", name),))


def pair_base():
    return (mos("N", "nmos", "out", "a", "lo"), mos("P", "pmos", "out", "b", "hi"),
            mos("A", "nmos", "a", "ia", "lo"), mos("B", "pmos", "b", "ib", "hi"))


def pair_cases():
    b = pair_base()
    stages = (stage("a", ("A",), ("a",)), stage("b", ("B",), ("b",), "amplification_stage_candidate"))
    def row(name, devices=b, counts=(1, 2, 1), producers=stages, **kw):
        return dict(name="pair/" + name, devices=devices, counts=counts, producers=producers, **kw)
    yield row("separate_producers")
    yield row("same_multioutput_producer", producers=(stage("both", ("A", "B"), ("a", "b")),))
    yield row("shared_upstream_ancestry", alter(b, "B", pin="g", net="a"))
    yield row("body_separate", alter(alter(b, "N", pin="b", net="nb"), "P", pin="b", net="pb"))
    yield row("body_absent", alter(b, "N", connections=b[0].connections[:3]))
    yield row("additional_output_branch", b + (mos("X", "nmos", "out", "cx", "lo"),), (2, 3, 1))
    yield row("overlapping_producer_interpretations", counts=(1, 2, 0),
              producers=(stage("a", ("A", "B"), ("a",)), stage("b", ("A", "B"), ("b",), "amplification_stage_candidate")))
    yield row("producer_owns_other_pair_branch", counts=(1, 1, 0),
              producers=(stage("a", ("A", "P"), ("a",)), stages[1]))
    yield row("producer_owns_controlled_branch", counts=(1, 1, 0),
              producers=(stage("a", ("A", "N"), ("a",)), stages[1]))
    yield row("missing_n_producer", counts=(1, 1, 0), producers=stages[1:])
    yield row("missing_both_producers", counts=(1, 0, 0), producers=())
    yield row("unrepresented_stage_output", counts=(1, 1, 0), producers=(stage("fake", ("B",), ("a",)), stages[1]))
    yield row("stage_output_only_on_gate", alter(b, "A", pin="d", net="different"), (1, 1, 0),
              producers=(stage("fake", ("B",), ("a",)), stages[1]))
    for kind in ("capacitor", "resistor"):
        yield row(kind + "_is_not_direct", alter(b, "N", pin="g", net="coupled") +
                  (Device("X", kind, (Connection("p", "a"), Connection("n", "coupled"))),), (1, 1, 0))
    for branch, pin, net in (("N", "g", "out"), ("P", "g", "out"), ("N", "g", "hi"),
                             ("P", "g", "lo"), ("N", "g", "b"), ("N", "s", "hi"),
                             ("P", "s", "lo"), ("N", "s", "unknown"), ("N", "d", "elsewhere")):
        yield row(f"{branch}_{pin}_{net}", alter(b, branch, pin=pin, net=net), (0, 0, 0))
    yield row("ambiguous_rail", b, (0, 0, 0), rails={"vdd_nets": ["hi", "lo"], "vss_nets": ["lo"]})
    yield row("unknown_type", alter(b, "N", type="mosfet"), (0, 0, 0))
    yield row("same_polarity", alter(b, "P", type="nmos"), (0, 0, 0))
    for target in ("N", "P"):
        device = next(d for d in b if d.name == target)
        for pin in ("d", "g", "s", "b"):
            variants = (("duplicate", device.connections + (next(c for c in device.connections if c.pin == pin),)),
                        ("empty", tuple(replace(c, net="") if c.pin == pin else c for c in device.connections)))
            if pin != "b":
                variants += (("missing", tuple(c for c in device.connections if c.pin != pin)),)
            for label, connections in variants:
                yield row(f"{target}_{pin}_{label}", alter(b, target, connections=connections), (0, 0, 0))


def selected(tags):
    return tuple(t for t in tags if t.kind in KINDS)


def serialized(tag):
    return {**asdict(tag), "members": sorted(tag.members)}


def analyze(circuit, rails, producers=None):
    graph, blocks = CircuitGraph(circuit, **rails), BlockIndex()
    if producers is None:
        baseline = decompose(circuit, **rails)
        # Preserve exact tag IDs; pruned bias counters cannot be reconstructed
        # by adding the final list to a fresh BlockIndex.
        from netlist_decomposition.engine import COMPOSITION_PASSES, DEFAULT_RULES
        for step in COMPOSITION_PASSES:
            step.run(graph, blocks, DEFAULT_RULES)
    else:
        baseline = ()
        for producer in producers:
            blocks.add(producer, rule="Authored trusted stage-interface fixture")
    resolve_output_compositions(graph, blocks)
    before = blocks.as_tuple()
    resolve_output_compositions(graph, blocks)
    return before, before == blocks.as_tuple(), baseline


def renamed(circuit, rails, producers):
    dm = {d.name: f"D{i}" for i, d in enumerate(circuit.devices)}
    all_nets = dict.fromkeys([c.net for d in circuit.devices for c in d.connections]
                            + list(circuit.pins) + [n for group in rails.values() for n in group])
    nm = {n: f"N{i}" if n else "" for i, n in enumerate(all_nets)}
    other = replace(circuit, pins=tuple(nm[n] for n in circuit.pins), devices=tuple(
        replace(d, name=dm[d.name], connections=tuple(replace(c, net=nm[c.net]) for c in d.connections))
        for d in circuit.devices))
    if producers is not None:
        producers = tuple(replace(t, members=frozenset(dm[n] for n in t.members),
                                  roles=tuple((r, tuple(dm[n] for n in names)) for r, names in t.roles),
                                  nets=tuple((r, nm[n]) for r, n in t.nets)) for t in producers)
    tags, _, _ = analyze(other, {key: [nm[n] for n in vals] for key, vals in rails.items()}, producers)
    return signature(tags, {v: k for k, v in dm.items()}, {v: k for k, v in nm.items()})


def run():
    checks, rows = [], []
    def check(name, condition, detail=None):
        checks.append({"name": name, "passed": bool(condition), **({"detail": detail} if detail is not None else {})})
    for case in (*feed_cases(), *pair_cases()):
        name, rails = case["name"], case.get("rails", RAILS)
        circuit = Circuit(name, ("input",), case["devices"])
        tags, stable, baseline = analyze(circuit, rails, case.get("producers"))
        new = selected(tags)
        counts = tuple(sum(t.kind == k for t in new) for k in KINDS)
        if "feed_count" in case:
            check(name + "/feed_count", counts[0] == case["feed_count"], [counts[0], case["feed_count"]])
            check(name + "/default_pipeline", tags == baseline)
        else:
            check(name + "/pair_counts", counts[1:] == case["counts"], [counts[1:], case["counts"]])
        check(name + "/idempotent", stable)
        check(name + "/rename", signature(tags) == renamed(circuit, rails, case.get("producers")))
        check(name + "/neutral", all(dict(t.properties).get("operation") == "unresolved" for t in new))
        check(name + "/level", all(t.level == 3 for t in new))
        ids = {t.id for t in tags}
        check(name + "/references", all(v in ids for t in new for k, v in t.properties if k.endswith("_tag")))
        check(name + "/no_measurement_claim", not any(set(option.evidence) & {t.id for t in new}
                                                     for option in measurement_candidates(tags)))
        if name.endswith("additional_load"):
            check(name + "/capacitor_is_context", any("C" in t.devices_for("feedback_node_other_devices") for t in new))
        if name.endswith("weak_mirror_basis"):
            check(name + "/candidate_basis", any(dict(t.properties).get("feed_segment_1_basis") == "current_mirror_block_candidate"
                                                   for t in new if t.kind == KINDS[0]))
        rows.append({"name": name, "circuit": asdict(circuit), "rails": rails,
                     "scope": "trusted stage interfaces" if "producers" in case else "default pipeline",
                     "tags": [serialized(t) for t in new]})

    # Independent complete transistor/resistor circuits exercise the default
    # producer pipeline rather than relying solely on injected interfaces.
    for polarity in ("nmos", "pmos"):
        rail, load_rail = ("lo", "hi") if polarity == "nmos" else ("hi", "lo")
        devices = (mos("D1", polarity, "a", "ip", "tail", rail),
                   mos("D2", polarity, "b", "im", "tail", rail),
                   mos("T", polarity, "tail", "automatic_control", rail),
                   Device("R1", "resistor", (Connection("p", load_rail), Connection("n", "a"))),
                   Device("R2", "resistor", (Connection("p", load_rail), Connection("n", "b"))),
                   *pair_base()[:2])
        for missing in (False, True):
            name = f"default_driver/{polarity}/{'missing_load' if missing else 'complete'}"
            circuit = Circuit(name, ("ip", "im", "automatic_control", "out"),
                              tuple(d for d in devices if not missing or d.name != "R2"))
            tags, stable, baseline = analyze(circuit, RAILS)
            full = tuple(t for t in tags if t.kind == KINDS[3])
            check(name + "/one_complete_composition", len(full) == (0 if missing else 1))
            check(name + "/default_pipeline", tags == baseline)
            check(name + "/rename", signature(tags) == renamed(circuit, RAILS, None))
            check(name + "/idempotent", stable)
            if full:
                t, = full
                props = dict(t.properties)
                check(name + "/same_two_output_stage", props["producer_relation"] == "same_stage"
                      and props["n_producer_tag"] == props["p_producer_tag"]
                      and t.net_for("n_control") == "a" and t.net_for("p_control") == "b")
                producer = next(p for p in tags if p.id == props["n_producer_tag"])
                check(name + "/exact_source_members", producer.members == frozenset(("D1", "D2", "T", "R1", "R2")))
            rows.append({"name": name, "circuit": asdict(circuit), "rails": RAILS,
                         "scope": "default pipeline", "tags": [serialized(t) for t in selected(tags)]})

    # Corrupt individual supporting witnesses without changing connectivity.
    # These checks exercise revalidation, not the paper recognition algorithm.
    graph = CircuitGraph(Circuit("witness_corruption", (), feed_base("nmos")), **RAILS)
    original = decompose(graph.circuit, **RAILS)
    support = tuple(t for t in original if t.kind == "source_output_local_feedback"
                    or t.kind in {"current_mirror_branch", "transistor_stack"} and t.members == frozenset(("P",)))
    for variant in ("feedback_net", "feed_source", "core_witness_reuse", "stack_member_reuse", "wrong_order"):
        blocks = BlockIndex()
        for tag in support:
            candidate = BlockCandidate(tag.kind, tag.members, tag.roles, tag.nets, tag.properties)
            if variant == "feedback_net" and tag.kind == "source_output_local_feedback":
                candidate = replace(candidate, nets=tuple((k, "bad" if k == "feedback_node" else v) for k, v in tag.nets))
            if variant == "feed_source" and tag.kind == "transistor_stack":
                candidate = replace(candidate, nets=tuple((k, "bad" if k == "source" else v) for k, v in tag.nets))
            if variant == "core_witness_reuse" and tag.kind == "current_mirror_branch":
                candidate = replace(candidate, members=tag.members | {"F"})
            if variant == "stack_member_reuse" and tag.kind == "transistor_stack":
                candidate = replace(candidate, members=tag.members | {"F"})
            if variant == "wrong_order" and tag.kind == "transistor_stack":
                candidate = replace(candidate, roles=(("ordered_devices", ("R", "P")),))
            blocks.add(candidate, rule="Authored corrupt supporting witness")
        resolve_output_compositions(graph, blocks)
        check("support/" + variant, not blocks.of_kind(KINDS[0]))

    frozen = UNIT / "evaluation/fixtures/output-composition/expectations.json"
    expected = json.loads(frozen.read_text())
    inventory = {c["id"]: c for c in corpus_cases(UNIT.parent, include_reserve=True)}
    before = json.loads((UNIT / "evaluation/runs/2026-10-05-iterations/after.json").read_text())
    source_rows = []
    for ex in expected["cases"]:
        name, source = ex["id"], UNIT / ex["source"]
        check(name + "/source_hash", hashlib.sha256(source.read_bytes()).hexdigest() == ex["sha256"])
        case = inventory[name]
        circuit, preparation = prepare(source, case)
        rails = {k: case[k] for k in RAILS}
        tags, stable, baseline = analyze(circuit, rails)
        new = selected(tags)
        check(name + "/counts", [sum(t.kind == k for t in new) for k in KINDS] == ex["counts"],
              [sum(t.kind == k for t in new) for k in KINDS])
        check(name + "/default_pipeline", tags == baseline)
        check(name + "/idempotent", stable)
        check(name + "/rename", signature(tags) == renamed(circuit, rails, None))
        check(name + "/untruncated", not preparation["truncated"])
        for field, kind in (("feedback", KINDS[0]), ("final_pair", KINDS[1]), ("additional_pair", KINDS[1])):
            if field not in ex:
                continue
            matches = [t for t in new if t.kind == kind and all(
                list(t.devices_for(key)) == value if isinstance(value, list) else t.net_for(key) == value
                for key, value in ex[field].items())]
            check(name + "/" + field + "_exact_incidence", len(matches) == 1)
        full = [t for t in new if t.kind == KINDS[3]]
        for branch, wanted in ex.get("drivers", {}).items():
            check(name + "/" + branch + "_producer_one", len(full) == 1)
            if not full:
                continue
            relation = full[0]
            props = dict(relation.properties)
            producer = next(t for t in tags if t.id == props[branch + "_producer_tag"])
            check(name + "/" + branch + "_producer_exact", producer.kind == wanted["kind"]
                  and producer.members == frozenset(wanted["members"])
                  and props[branch + "_producer_output"] == wanted["output_role"]
                  and producer.net_for(wanted["output_role"]) == wanted["output_net"])
        old = next(c for c in before["cases"] if c["id"] == name)
        current = json.loads(json.dumps([serialized(t) for t in tags]))
        check(name + "/old_tags_preserved", all(t in current for t in old["tags"]))
        check(name + "/measurements_preserved", json.loads(json.dumps([o.to_dict() for o in measurement_candidates(tags)]))
              == old["measurement_candidates"])
        source_rows.append({"id": name, "circuit": asdict(circuit), "preparation": preparation,
                            "tags": [serialized(t) for t in new]})
    gilbert = next(c for c in before["cases"] if c["id"] == "parallel/gilbert_mixer")
    case = inventory[gilbert["id"]]
    circuit, _ = prepare(case["path"], case)
    tags = decompose(circuit, **{k: case[k] for k in RAILS})
    current = json.loads(json.dumps([serialized(t) for t in tags]))
    check("gilbert/old_tags_preserved", all(t in current for t in gilbert["tags"]))
    check("gilbert/measurements_preserved", json.loads(json.dumps([o.to_dict() for o in measurement_candidates(tags)]))
          == gilbert["measurement_candidates"])
    files = [Path(__file__), frozen, UNIT / "scripts/recognition_corpus.py",
             UNIT / "evaluation/parallel-cases.json",
             UNIT / "evaluation/runs/2026-10-05-iterations/after.json",
             *sorted((UNIT / "src/netlist_decomposition").glob("*.py")),
             *(UNIT / c["source"] for c in expected["cases"]), case["path"]]
    canonical = sorted((UNIT.parent / "spice-canonical/src/spice_canonical").glob("*.py"))
    return {"scope": "Authored geometry and trusted stage-interface controls; frozen source incidence. No independent accuracy or electrical equivalence claim.",
            "python": sys.version, "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
            "canonical_sha256": {str(p.relative_to(UNIT.parent)): hashlib.sha256(p.read_bytes()).hexdigest() for p in canonical},
            "cases": rows, "source_cases": source_rows, "checks": checks,
            "passed": sum(c["passed"] for c in checks), "total": len(checks)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = run()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, default=str) + "\n")
    print(json.dumps({k: result[k] for k in ("passed", "total")}))
    for check in result["checks"]:
        if not check["passed"]:
            print(json.dumps(check))
    raise SystemExit(result["passed"] != result["total"])


if __name__ == "__main__":
    main()
