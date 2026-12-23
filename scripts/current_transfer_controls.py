"""Standalone structural controls and frozen Gilbert-source witness checks."""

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
from netlist_decomposition.current_transfer import resolve_current_transfer_relations  # noqa: E402
from netlist_decomposition.engine import BlockIndex, COMPOSITION_PASSES, CircuitGraph, DEFAULT_RULES  # noqa: E402
from recognition_corpus import prepare, signature  # noqa: E402

KINDS = ("current_transfer_branch", "resistor_coupled_current_transfer", "current_transfer_resistor_attachment")
RAILS = {"vdd_nets": ["hi"], "vss_nets": ["lo"]}


def transistor(name, kind, drain, gate, source, body=None):
    return Device(name, kind, tuple(Connection(pin, net) for pin, net in
                                   zip(("d", "g", "s", "b"), (drain, gate, source, body or source))))


def resistor(name, first, second):
    return Device(name, "resistor", (Connection("p", first), Connection("n", second)))


def change(devices, name, *, pin=None, net=None, **fields):
    return tuple(replace(device, connections=tuple(replace(c, net=net) if c.pin == pin else c
                                                  for c in device.connections), **fields)
                 if device.name == name and pin else replace(device, **fields)
                 if device.name == name else device for device in devices)


def base(kind):
    ground, supply = ("lo", "hi") if kind == "nmos" else ("hi", "lo")
    return (
        transistor("RF1", kind, "j1", "ip", "s1", ground),
        transistor("RF2", kind, "j2", "im", "s2", "separate_body"),
        transistor("F1", kind, "s1", "bias1", ground),
        transistor("F2", kind, "s2", "bias2", ground),
        resistor("RD", "s1", "s2"),
        transistor("U1", kind, "op", "cp", "j1", ground),
        transistor("U2", kind, "om", "cm", "j1", ground),
        transistor("U3", kind, "om", "cp", "j2", ground),
        transistor("U4", kind, "op", "cm", "j2", ground),
        resistor("RP", supply, "op"), resistor("RN", supply, "om"),
    )


def cases():
    for kind in ("nmos", "pmos"):
        b = base(kind)
        ground, supply, other = (("lo", "hi", "pmos") if kind == "nmos" else ("hi", "lo", "nmos"))
        def row(name, devices=b, counts=(2, 1, 4), **kwargs):
            return dict(name=f"{kind}/{name}", devices=devices, counts=counts, **kwargs)
        yield row("complete")
        yield row("permuted", tuple(reversed(b)), permutation=True)
        yield row("body_variants", tuple(replace(d, connections=tuple(c for c in d.connections if c.pin != "b"))
                                         if d.name == "U1" else d for d in b))
        yield row("mapped_mos_wrapper", change(b, "U1", black_box=BlackBox("documented_n_or_p", "named")))
        yield row("rail_control", change(b, "U1", pin="g", net=supply))
        yield row("extra_junction_loading", b + (resistor("RX", "j1", "other"),))
        yield row("parallel_resistor", b + (resistor("RPP", "op", supply),), (2, 1, 6))
        yield row("reverse_loads", b[:-2] + (resistor("RP", "op", supply), resistor("RN", "om", supply)))
        yield row("wrong_rail_resistor_is_neutral", b[:-2] + (resistor("RP", ground, "op"), b[-1]))
        yield row("missing_load", b[:-1], (2, 1, 2))
        yield row("opaque_load", change(b, "RP", black_box=BlackBox("resistor_cell", "named")), (2, 1, 2))
        yield row("malformed_load", change(b, "RP", connections=(Connection("p", supply), Connection("p", "op"))), (2, 1, 2))
        yield row("missing_upper", tuple(d for d in b if d.name != "U2"), (1, 0, 2))
        yield row("wrong_upper_source", change(b, "U2", pin="s", net="s2"), (1, 0, 2))
        yield row("crossed_upper_source", change(b, "U2", pin="s", net="j2"), (1, 0, 2))
        yield row("shorted_upper_outputs", change(b, "U1", pin="d", net="om"), (1, 0, 2))
        yield row("upper_cross_gate", change(b, "U1", pin="g", net="om"), (1, 0, 2))
        yield row("upper_mixed_polarity", change(b, "U1", type=other), (1, 0, 2))
        yield row("upper_unknown_polarity", change(b, "U1", type="mosfet"), (1, 0, 2))
        yield row("lower_mixed_polarity", change(b, "RF1", type=other), (0, 0, 0))
        yield row("lower_diode", change(b, "RF1", pin="g", net="j1"), (0, 0, 0))
        for pin in ("d", "g", "s"):
            for target in ("RF1", "U1", "F1"):
                device = next(d for d in b if d.name == target)
                expected = (0, 0, 0) if target == "RF1" else (1, 0, 2) if target == "U1" else (2, 0, 4)
                for label, connections in (
                    ("missing", tuple(c for c in device.connections if c.pin != pin)),
                    ("duplicate", device.connections + (next(c for c in device.connections if c.pin == pin),)),
                    ("empty", tuple(replace(c, net="") if c.pin == pin else c for c in device.connections)),
                ):
                    yield row(f"{target}_{pin}_{label}", change(b, target, connections=connections), expected)
        rail_junction = change(change(change(b, "RF1", pin="d", net=supply), "U1", pin="s", net=supply), "U2", pin="s", net=supply)
        yield row("rail_junction", rail_junction, (1, 0, 2))
        no_first = tuple(d for d in b if d.name != "F1")
        no_feeds = tuple(d for d in b if d.name not in {"F1", "F2"})
        yield row("missing_feed", no_first, (2, 0, 4))
        yield row("no_feeds", no_feeds, (2, 0, 4))
        yield row("boundary_feeds", no_feeds, pins=("s1", "s2"))
        yield row("wrong_rail_feed", change(b, "F1", pin="s", net=supply), (2, 0, 4))
        yield row("ambiguous_rail_feed", b, (2, 0, 4), rails={"vdd_nets": ["hi", "lo"], "vss_nets": ["lo", "hi"]})
        yield row("unqualified_return", change(b, "F1", pin="s", net="unknown_return"))
        yield row("core_feed_reuse", change(no_first, "U1", pin="d", net="s1"), (2, 0, 3))
        shared_current = replace(resistor("I", "s1", "s2"), type="isource")
        yield row("cross_feed_reuse", no_feeds + (shared_current,), (2, 0, 4))
        current1 = replace(resistor("I1", "s1", ground), type="isource")
        current2 = replace(resistor("I2", ground, "s2"), type="isource")
        yield row("independent_ideal_feeds", no_feeds + (current1, current2))
        yield row("opaque_ideal_feed", no_feeds + (replace(current1, black_box=BlackBox("isource_cell", "named")), current2), (2, 0, 4))
        yield row("feed_alternatives", b + (transistor("F1B", kind, "s1", "other_bias", ground),), (2, 2, 4))
        yield row("series_feed", change(b, "F1", pin="s", net="mid") + (transistor("FB", kind, "mid", "lower_bias", ground),), (2, 2, 4))
        yield row("unrelated_resistor", b + (resistor("RU", supply, "unused"),))
        yield row("parallel_source_resistor", b + (resistor("RD2", "s2", "s1"),), (4, 2, 8))


def analyze(circuit, rails):
    graph, blocks = CircuitGraph(circuit, **rails), BlockIndex()
    for step in COMPOSITION_PASSES:
        step.run(graph, blocks, DEFAULT_RULES)
    resolve_current_transfer_relations(graph, blocks)
    before = blocks.as_tuple()
    resolve_current_transfer_relations(graph, blocks)
    return before, before == blocks.as_tuple()


def serialized(tag):
    return {**asdict(tag), "members": sorted(tag.members)}


def branch_projection(tags):
    return sorted((t.devices_for("input_device")[0], t.net_for("input"), t.net_for("source"),
                   t.net_for("junction"), tuple(sorted((name, t.net_for(f"control_{i}"), t.net_for(f"out_{i}"))
                                                       for i, name in enumerate(t.devices_for("upper_devices"), 1))))
                  for t in tags if t.kind == "current_transfer_branch")


def run():
    checks, rows = [], []
    def check(name, condition, detail=None):
        checks.append({"name": name, "passed": bool(condition), **({"detail": detail} if detail is not None else {})})
    for case in cases():
        name, rails = case["name"], case.get("rails", RAILS)
        circuit = Circuit(name, case.get("pins", ()), case["devices"])
        tags, idempotent = analyze(circuit, rails)
        selected = tuple(t for t in tags if t.kind in KINDS)
        counts = tuple(sum(t.kind == kind for t in tags) for kind in KINDS)
        check(name + "/counts", counts == case["counts"], {"observed": counts, "expected": case["counts"]})
        check(name + "/idempotent", idempotent)
        check(name + "/default_pipeline", tags == decompose(circuit, **rails))
        check(name + "/level_3", all(t.level == 3 for t in selected))
        check(name + "/neutral", all(dict(t.properties)["operation"] == "unresolved" for t in selected))
        by_id = {t.id: t for t in tags}
        check(name + "/references", all(v in by_id for t in selected for k, v in t.properties if k.endswith("_tag")))
        check(name + "/no_new_measurement", not any(set(option.evidence) & {t.id for t in selected}
                                                    for option in measurement_candidates(tags)))
        for t in selected:
            if t.kind != "resistor_coupled_current_transfer":
                continue
            core = set(t.devices_for("input_1") + t.devices_for("input_2") + t.devices_for("upper_1") + t.devices_for("upper_2"))
            f1, f2 = set(t.devices_for("feeding_1")), set(t.devices_for("feeding_2"))
            check(name + f"/{t.id}/disjoint", len(core) == 6 and not (f1 & f2 or core & (f1 | f2)))
        # Independently rename every represented device/net, preserving empty
        # bindings as missing evidence. The result must preserve all tag facts.
        dm = {d.name: f"D{i}" for i, d in enumerate(circuit.devices)}
        names = dict.fromkeys([c.net for d in circuit.devices for c in d.connections] + list(circuit.pins)
                              + [n for group in rails.values() for n in group])
        nm = {n: f"N{i}" if n else "" for i, n in enumerate(names)}
        renamed = replace(circuit, pins=tuple(nm[p] for p in circuit.pins), devices=tuple(
            replace(d, name=dm[d.name], connections=tuple(replace(c, net=nm[c.net]) for c in d.connections)) for d in circuit.devices))
        renamed_tags, _ = analyze(renamed, {k: [nm[n] for n in group] for k, group in rails.items()})
        check(name + "/renamed", signature(tags) == signature(renamed_tags, {v: k for k, v in dm.items()}, {v: k for k, v in nm.items()}))
        if case.get("permutation"):
            normal, _ = analyze(Circuit("normal", (), base(case["name"].split("/")[0])), rails)
            check(name + "/permutation_correspondence", branch_projection(tags) == branch_projection(normal))
        rows.append({"name": name, "circuit": asdict(circuit), "rails": rails, "tags": [serialized(t) for t in selected]})

    expected_path = UNIT / "evaluation/runs/2026-10-05-iterations/current-transfer/expectations.json"
    expected = json.loads(expected_path.read_text())
    source = UNIT / expected["source"]
    check("source/frozen_hash", hashlib.sha256(source.read_bytes()).hexdigest() == expected["source_sha256"])
    case = next(c for c in json.loads((UNIT / "evaluation/parallel-cases.json").read_text())["cases"] if c["id"] == expected["case_id"])
    circuit, preparation = prepare(source, case)
    rails = {key: case[key] for key in ("vdd_nets", "vss_nets")}
    tags, idempotent = analyze(circuit, rails)
    selected = tuple(t for t in tags if t.kind in KINDS)
    check("source/preparation", not preparation["truncated"] and not preparation["boundaries"])
    check("source/counts", {kind: sum(t.kind == kind for t in selected) for kind in KINDS} == expected["counts"])
    check("source/idempotent", idempotent)
    check("source/default_pipeline", tags == decompose(circuit, **rails))
    for branch in expected["branches"]:
        matches = [t for t in selected if t.kind == "current_transfer_branch" and t.devices_for("input_device") == (branch["input"],)]
        check(f"source/{branch['input']}/one_branch", len(matches) == 1)
        if not matches:
            continue
        t = matches[0]
        check(f"source/{branch['input']}/terminals", (t.net_for("input"), t.net_for("source"), t.net_for("junction")) == (branch["input_gate"], branch["source"], branch["junction"]))
        observed = {name: (t.net_for(f"control_{i}"), t.net_for(f"out_{i}")) for i, name in enumerate(t.devices_for("upper_devices"), 1)}
        check(f"source/{branch['input']}/upper_correspondence", observed == {name: (branch["controls"][name], branch["outputs"][name]) for name in branch["upper"]})
    complete = [t for t in selected if t.kind == "resistor_coupled_current_transfer"]
    for t in complete:
        check("source/coupling_resistor", t.devices_for("coupling_resistor") == (expected["coupling_resistor"],))
        for i in (1, 2):
            branch = next(b for b in expected["branches"] if t.devices_for(f"input_{i}") == (b["input"],))
            check(f"source/feed_{i}", t.devices_for(f"feeding_{i}") == tuple(branch["feed"])
                  and t.net_for(f"feed_{i}_source") == branch["source"]
                  and t.net_for(f"feed_{i}_return") == branch["feed_return"]
                  and t.net_for(f"feed_{i}_control_1") == branch["feed_control"])
    attachments = [t for t in selected if t.kind == "current_transfer_resistor_attachment"]
    check("source/load_correspondence", all(t.devices_for("resistor") == (expected["rail_resistors"][t.net_for("output")],)
          and t.net_for("rail") == "vdd" for t in attachments))
    old = next(c for c in json.loads((UNIT / "evaluation/runs/2026-10-04-parallel/after.json").read_text())["cases"] if c["id"] == expected["case_id"])
    current = json.loads(json.dumps([serialized(t) for t in tags]))
    check("source/old_tags_preserved", all(t in current for t in old["tags"]))
    options = json.loads(json.dumps([option.to_dict() for option in measurement_candidates(tags)]))
    check("source/measurements_preserved", options == old["measurement_candidates"])
    files = [Path(__file__), expected_path, source, UNIT / "evaluation/parallel-cases.json",
             UNIT / "scripts/recognition_corpus.py", *sorted((UNIT / "src/netlist_decomposition").glob("*.py"))]
    canonical_files = sorted((UNIT.parent / "spice-canonical/src/spice_canonical").glob("*.py"))
    return {"scope": "Authored controls and frozen source connectivity, not simulation or independent accuracy",
            "python": sys.version, "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
            "canonical_sha256": {str(p.relative_to(UNIT.parent)): hashlib.sha256(p.read_bytes()).hexdigest() for p in canonical_files},
            "cases": rows, "source_case": {"id": expected["case_id"], "preparation": preparation,
                "circuit": asdict(circuit), "tags": [serialized(t) for t in selected]},
            "checks": checks, "passed": sum(c["passed"] for c in checks), "total": len(checks)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, default=str) + "\n")
    print(f"{result['passed']}/{result['total']} current-transfer checks pass; {args.output}")
    for check in result["checks"]:
        if not check["passed"]:
            print("FAILED", check["name"], check.get("detail", ""))
    return int(result["passed"] != result["total"])


if __name__ == "__main__":
    raise SystemExit(main())
