"""Authored mirror-connectivity controls over explicit canonical circuits.

Checks branch geometry, qualified evidence, projection and name independence.
These static experiments do not establish bias state, matching or current gain.
Run with the containing ASS .venv/bin/python; no simulation or pytest.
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

from spice_canonical.canonical_netlist import Circuit, Connection, Device  # noqa: E402
from netlist_decomposition import BlockCandidate, BlockIndex, CircuitGraph, decompose  # noqa: E402
from netlist_decomposition.bias import resolve_mirror_candidates  # noqa: E402


def mos(name, polarity, drain, gate, source):
    return Device(name, polarity, tuple(Connection(pin, net) for pin, net in (
        ("d", drain), ("g", gate), ("s", source), ("b", "bulk"))))


def expected(voltage, current, polarity, *, source="source", bias="bias", output="out"):
    return {
        "members": sorted((*voltage, *current)),
        "roles": {"voltage_branch": list(voltage), "current_branch": list(current)},
        "nets": {"common_source": source, "bias": bias, "output": output},
        "properties": {"recognition": "connectivity_only", "operation": "unresolved",
                       "mos_type": polarity, "vb_length": str(len(voltage)),
                       "cb_length": str(len(current)),
                       "variant": "scm" if len(voltage) == len(current) == 1 else "unclassified"},
    }


def cases():
    for polarity in ("nmos", "pmos"):
        opposite = "pmos" if polarity == "nmos" else "nmos"
        ref = mos("MR", polarity, "bias", "bias", "source")
        out = mos("MO", polarity, "out", "bias", "source")
        fanout = mos("MF", polarity, "sink", "out", "return")
        pair = [ref, out]
        simple = expected(("MR",), ("MO",), polarity)

        def case(name, devices, wanted=(), stronger=()):
            return {"name": f"{polarity}_{name}", "circuit": Circuit(name, (), tuple(devices)),
                    "expected": list(wanted), "stronger": [sorted(names) for names in stronger]}

        yield case("strict_mirror_covers_candidate", pair, stronger=[("MR", "MO")])
        yield case("output_drives_same_polarity_gate", pair + [fanout], [simple])
        yield case("output_drives_opposite_polarity_gate", pair + [replace(fanout, type=opposite)],
                   stronger=[("MR", "MO")])
        yield case("gate_fanout_with_external_voltage_drive", pair + [fanout, Device(
            "Vdrive", "vsource", (Connection("p", "out"), Connection("n", "return")))], [simple])
        yield case("multiple_outputs", pair + [fanout, mos("MO2", polarity, "out2", "bias", "source"),
                   mos("MF2", polarity, "sink2", "out2", "return")],
                   [simple, expected(("MR",), ("MO2",), polarity, output="out2")])
        yield case("one_strong_one_candidate", pair + [fanout,
                   mos("MO2", polarity, "out2", "bias", "source")], [simple], [("MR", "MO2")])
        yield case("different_sources", [ref, mos("MO", polarity, "out", "bias", "other"), fanout])
        yield case("mismatched_gates", [ref, mos("MO", polarity, "out", "other", "source"), fanout])
        yield case("mixed_polarity", [ref, replace(out, type=opposite), fanout])
        yield case("unknown_polarity", [replace(ref, type="mosfet"), replace(out, type="mosfet"), fanout])
        yield case("same_device_cannot_fill_both_branches", [ref])
        yield case("overlapping_stack_is_not_two_branches", [ref,
                   mos("MR2", polarity, "upper", "upper", "bias"),
                   mos("MF", polarity, "sink", "upper", "return")])
        yield case("drain_source_short", [ref, mos("MO", polarity, "source", "bias", "source"), fanout])
        yield case("gate_source_short", [ref, mos("MO", polarity, "out", "source", "source"), fanout])
        for device_name in ("MR", "MO"):
            for pin in ("d", "g", "s"):
                incomplete = [replace(d, connections=tuple(c for c in d.connections if c.pin != pin))
                              if d.name == device_name else d for d in pair]
                yield case(f"missing_{device_name}_{pin}", incomplete + [fanout])

        cascode = [mos("RA", polarity, "a", "a", "source"),
                   mos("RB", polarity, "b", "b", "a"),
                   mos("CA", polarity, "middle", "a", "source"),
                   mos("CB", polarity, "out", "b", "middle")]
        full = expected(("RA", "RB"), ("CA", "CB"), polarity, bias="b")
        yield case("cascode_stronger_covers_subsets", cascode,
                   stronger=[("RA", "RB", "CA", "CB")])
        yield case("cascode_same_polarity_output_fanout", cascode + [fanout],
                   [full], [("RA", "CA")])
        yield case("cascode_device_order_permuted", list(reversed(cascode)) + [fanout],
                   [full], [("RA", "CA")])
        yield case("longer_output_branch", [ref, mos("CA", polarity, "middle", "bias", "source"),
                   mos("CB", polarity, "out", "bias", "middle"), fanout],
                   [expected(("MR",), ("CA", "CB"), polarity)], [("MR", "CA")])
        yield case("tail_plus_independent_input_is_not_mirror", [ref,
                   mos("MT", polarity, "tail", "bias", "source"),
                   mos("MI", polarity, "out", "signal", "tail"), fanout],
                   stronger=[("MR", "MT")])
        yield case("independent_upper_gate_is_not_covered", [ref,
                   mos("CA", polarity, "middle", "bias", "source"),
                   mos("CB", polarity, "out", "external_control", "middle"), fanout],
                   stronger=[("MR", "CA")])
        yield case("reference_drain_supplies_additional_gate", [
                   mos("MR", polarity, "upper_control", "bias", "source"),
                   mos("CA", polarity, "middle", "bias", "source"),
                   mos("CB", polarity, "out", "upper_control", "middle"), fanout],
                   [expected(("MR",), ("CA", "CB"), polarity, bias="upper_control")])


def record(tag):
    return {"members": sorted(tag.members), "roles": {r: list(ns) for r, ns in tag.roles},
            "nets": dict(tag.nets), "properties": dict(tag.properties)}


def sort_records(records):
    return sorted(records, key=lambda item: json.dumps(item, sort_keys=True))


def rename_check(circuit, tags):
    names = {d.name: f"D{len(circuit.devices) - i}" for i, d in enumerate(circuit.devices)}
    nets = {c.net: None for d in circuit.devices for c in d.connections}
    nets = {n: f"N{i}" for i, n in enumerate(nets)}
    renamed = replace(circuit, devices=tuple(replace(d, name=names[d.name], connections=tuple(
        replace(c, net=nets[c.net]) for c in d.connections)) for d in circuit.devices))
    reverse_names, reverse_nets = {v: k for k, v in names.items()}, {v: k for k, v in nets.items()}
    restored = [replace(t, members=frozenset(reverse_names[n] for n in t.members),
                        roles=tuple((r, tuple(reverse_names[n] for n in ns)) for r, ns in t.roles),
                        nets=tuple((r, reverse_nets[n]) for r, n in t.nets))
                for t in decompose(renamed, max_level=2) if t.kind == "current_mirror_block_candidate"]
    # Branch tuples retain source-to-drain order; sorting their contents would
    # miss orientation errors even when member-set invariance passes.
    return sort_records(map(record, restored)) == sort_records(map(record, tags))


def unchanged_strict_tags(circuit, tags):
    blocks = BlockIndex()
    for tag in tags:
        if tag.kind != "current_mirror_block_candidate":
            blocks.add(BlockCandidate(tag.kind, tag.members, tag.roles, tag.nets, tag.properties),
                       rule=tag.rule)
    before = blocks.as_tuple()
    resolve_mirror_candidates(CircuitGraph(circuit), blocks)
    after = tuple(t for t in blocks if t.kind != "current_mirror_block_candidate")
    once = blocks.as_tuple()
    resolve_mirror_candidates(CircuitGraph(circuit), blocks)
    return before == after and once == blocks.as_tuple()


def run():
    rows = []
    for case in cases():
        circuit = case["circuit"]
        tags = decompose(circuit, max_level=2)
        candidates = tuple(t for t in tags if t.kind == "current_mirror_block_candidate")
        observed = sort_records(map(record, candidates))
        stronger = sorted(sorted(t.members) for t in tags if t.kind == "current_mirror_block")
        correct = observed == sort_records(case["expected"]) and stronger == sorted(case["stronger"])
        rename_ok = rename_check(circuit, candidates)
        strict_unchanged = unchanged_strict_tags(circuit, tags)
        levels_ok = all(t.level == 2 for t in candidates)
        rows.append({"name": case["name"], "circuit": asdict(circuit), "expected": case["expected"],
                     "observed": observed, "expected_stronger": case["stronger"],
                     "observed_stronger": stronger, "rename_invariant": rename_ok,
                     "strict_tags_unchanged_and_idempotent": strict_unchanged,
                     "levels_correct": levels_ok,
                     "passed": correct and rename_ok and strict_unchanged and levels_ok})
    sources = [Path(__file__), *sorted((UNIT / "src/netlist_decomposition").glob("*.py"))]
    return {"scope": "Authored mirror geometry/projection controls; operation unresolved",
            "python": sys.version, "source_sha256": {
                str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
            "cases": rows, "passed": sum(row["passed"] for row in rows), "total": len(rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"{result['passed']}/{result['total']} mirror connectivity controls pass; {args.output}")
    return 0 if result["passed"] == result["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
