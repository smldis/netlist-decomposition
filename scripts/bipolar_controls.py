"""Standalone bipolar incidence controls and pinned mixed-power source study."""
from __future__ import annotations
import argparse
from dataclasses import asdict, replace
import hashlib
import itertools
import json
from pathlib import Path
import sys

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))
from spice_canonical.canonical_netlist import BlackBox, Circuit, Connection, Device, from_file
from netlist_decomposition import decompose
from netlist_decomposition.bipolar import bipolar_structures, resolve_bipolar_terminals
from netlist_decomposition.technology import load_technology, resolve_technology


def bjt(name, kind, c, b, e, regions=()):
    return Device(name, kind, tuple(Connection(p, n) for p, n in (("c", c), ("b", b), ("e", e), *regions)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    checks = []
    def check(name, value):
        checks.append({"name": name, "passed": bool(value)})
    for kind, region_flags in itertools.product(("npn", "pnp"), itertools.product((False, True), repeat=3)):
        regions = tuple((p, p + "_net") for p, include in zip(("s", "pw", "nw"), region_flags) if include)
        reference = bjt("QREF", kind, "ref", "ref", "return", regions)
        output = bjt("QOUT", kind, "out", "ref", "return", regions)
        left = bjt("QL", kind, "left_out", "left_in", "tail", regions)
        right = bjt("QR", kind, "right_out", "right_in", "tail", regions)
        circuit = Circuit("authored", (), (reference, output, left, right))
        relations = bipolar_structures(circuit, vss_nets=("return",))
        label = f"{kind}:{region_flags}"
        check(label + ":diode", [(r.members, dict(r.bindings)) for r in relations if r.kind == "bipolar_diode"] ==
              [(("QREF",), {"collector_base": "ref", "emitter": "return"})])
        check(label + ":mirror", [r.members for r in relations if r.kind == "bipolar_mirror_geometry"] == [("QREF", "QOUT")])
        check(label + ":pair", [r.members for r in relations if r.kind == "bipolar_shared_emitter_pair"] == [("QL", "QR")])
        check(label + ":regions", resolve_bipolar_terminals(left).regions == regions)
        bad_mirror = replace(circuit, devices=(reference, replace(output, connections=bjt("QOUT", kind, "out", "ref", "different", regions).connections)))
        check(label + ":different_emitter_no_mirror", not any(r.kind == "bipolar_mirror_geometry" for r in bipolar_structures(bad_mirror)))
        check(label + ":rail_pair_rejected", not any(r.kind == "bipolar_shared_emitter_pair" for r in bipolar_structures(circuit, vss_nets=("tail", "return"))))
        changed = replace(circuit, name="renamed", devices=tuple(replace(d, name="z" + d.name,
            connections=tuple(replace(p, net="z" + p.net) for p in d.connections)) for d in circuit.devices))
        expected = tuple(replace(r, members=tuple("z" + x for x in r.members),
            roles=tuple((role, tuple("z" + x for x in members)) for role, members in r.roles),
            bindings=tuple((role, "z" + net) for role, net in r.bindings)) for r in relations)
        check(label + ":rename", bipolar_structures(changed, vss_nets=("zreturn",)) == expected)
        tags = decompose(circuit, max_level=1)
        check(label + ":level1_registration", any(t.kind == "bipolar_diode" for t in tags)
              and not any(t.kind in {"bipolar_mirror_geometry", "bipolar_shared_emitter_pair"} for t in tags))
        check(label + ":level2_registration", {t.kind for t in decompose(circuit, max_level=2)} >=
              {"bipolar_diode", "bipolar_mirror_geometry", "bipolar_shared_emitter_pair"})

    first = bjt("QL", "npn", "left", "a", "tail")
    for label, second in (
        ("same_base", bjt("QR", "npn", "right", "a", "tail")),
        ("same_collector", bjt("QR", "npn", "left", "b", "tail")),
        ("cross_base_collector", bjt("QR", "npn", "a", "left", "tail")),
        ("one_sided_cross", bjt("QR", "npn", "right", "left", "tail")),
        ("wrong_polarity", bjt("QR", "pnp", "right", "b", "tail")),
        ("diode_input", bjt("QR", "npn", "b", "b", "tail")),
        ("different_emitter", bjt("QR", "npn", "right", "b", "elsewhere")),
    ):
        check(label, not any(r.kind == "bipolar_shared_emitter_pair" for r in bipolar_structures(Circuit("negative", (), (first, second)))))
    for label, malformed in (
        ("unknown_type", replace(first, type="npn_by_name_only")),
        ("opaque_uncontracted", replace(first, black_box=BlackBox("unknown", "named"))),
        ("missing_base", replace(first, connections=tuple(c for c in first.connections if c.pin != "b"))),
        ("empty_base", replace(first, connections=(Connection("c", "left"), Connection("b", ""), Connection("e", "tail")))),
        ("extra_unknown", replace(first, connections=(*first.connections, Connection("unknown", "x")))),
        ("duplicate_base", replace(first, connections=(*first.connections, Connection("B", "other")))),
    ):
        check(label, resolve_bipolar_terminals(malformed) is None and not bipolar_structures(Circuit("malformed", (), (malformed,))))

    registry = load_technology(UNIT / "examples/technology/authored-mixed.toml")
    contract = next(c for c in registry.contracts if c.kind == "bjt")
    wrapped = Device("XQ", contract.identity, tuple(Connection(p, "diode" if r in {"collector", "base"} else r)
        for p, r in zip(contract.pins, contract.roles)), (), BlackBox(contract.identity, "named"))
    projected = resolve_technology(Circuit("wrapped", (), (wrapped,)), registry)
    check("opaque_BJT:typed_projection", bipolar_structures(projected.functional_circuit)[0].kind == "bipolar_diode"
          and len(projected.bindings[0].ancillary) == 3 and len(projected.literal_circuit.devices[0].connections) == 6)

    path = UNIT / "evaluation/fixtures/power-device-sources/vdmos-100W.sp"
    source = from_file(path, spice_format="ngspice")
    relations = bipolar_structures(source.top, vdd_nets=("+v",), vss_nets=("-v", "0"))
    by_pair = {frozenset(r.members): r for r in relations if r.kind == "bipolar_shared_emitter_pair"}
    # Direct canonical extraction retains the original source net spelling.
    pair = by_pair.get(frozenset(("Q5", "Q6")))
    check("real:Q5_Q6", pair is not None and dict(pair.bindings) ==
          {"input_1": "N023", "input_2": "N021", "output_1": "N019", "output_2": "N022", "common_emitter": "N024"})
    check("real:Q7_Q8", frozenset(("Q7", "Q8")) in by_pair)
    check("real:Q4_diode", any(r.kind == "bipolar_diode" and r.members == ("Q4",) for r in relations))
    check("real:Q3_Q4_not_mirror", not any(r.kind == "bipolar_mirror_geometry" and set(r.members) == {"Q3", "Q4"} for r in relations))
    check("real:VDMOS_not_bipolar", all(not any(name.startswith("MQ") for name in r.members) for r in relations))
    native = {r.kind for r in relations}
    check("real:default_pipeline", {t.kind for t in decompose(source.top)} >= native)

    files = (Path(__file__), UNIT / "src/netlist_decomposition/bipolar.py", path)
    output = {"date": "2026-10-05", "scope": "Local C/B/E predicates; no current ratio, gain, operating state or reference-temperature claim",
              "summary": {"passed": sum(x["passed"] for x in checks), "total": len(checks)}, "checks": checks,
              "prospective_sha256": hashlib.sha256((UNIT / "evaluation/runs/2026-10-05-pipeline-expansion/interfaces/prospective.json").read_bytes()).hexdigest(),
              "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
              "real_source": {"path": str(path.relative_to(UNIT)), "diagnostics": [asdict(d) for d in source.diagnostics],
                              "relations": [r.to_dict() for r in relations]}}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, default=str) + "\n")
    print(json.dumps(output["summary"]))
    for row in checks:
        if not row["passed"]:
            print("FAIL", row["name"])
    return int(not all(x["passed"] for x in checks))


if __name__ == "__main__":
    raise SystemExit(main())
