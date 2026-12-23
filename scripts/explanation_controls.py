"""Standalone controls for actual-predicate recognition explanations."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))
from spice_canonical.canonical_netlist import from_text
from netlist_decomposition import mos
from netlist_decomposition.explanations import explain_pair, explain_recognition
from recognition_controls import cases as pair_cases


def run():
    checks = []
    def check(name, value):
        checks.append({"name": name, "passed": bool(value)})
    models = "* authored explanation controls\n.model N NMOS\n.model P PMOS\n"
    pair = "M1 left in1 tail 0 N\nM2 right in2 tail body2 N\n"
    tail = "MT tail ctrl 0 0 N\n"
    rails = {"vdd_nets": ["vdd"], "vss_nets": ["0"]}
    for name, body, status in (
        ("geometry_only", pair, "current_feed_unresolved"),
        ("feed_without_load", pair + tail, "stage_unresolved"),
        ("resistor_stage", pair + tail + "R1 left vdd 10k\nR2 vdd right 10k\n", "stage_recognized"),
        ("invalid_rail", pair.replace("tail", "0"), "geometry_rejected"),
        ("invalid_diode", pair.replace("left in1", "left left"), "geometry_rejected"),
        ("coupled_sources", pair.replace("tail 0", "s1 0").replace("tail body2", "s2 body2") + "RDEG s1 s2 100\n", "resistor_coupled_input"),
    ):
        circuit = from_text(models + body).top
        row = explain_pair(circuit, "M1", "M2", **rails)
        check(name + ":status", row.status == status)
        check(name + ":actual_predicate", bool(row.geometry_issues) == (status in {"geometry_rejected", "resistor_coupled_input"}))
        if status != "geometry_rejected":
            check(name + ":listed", row in explain_recognition(circuit, **rails))
        payload = row.to_dict()
        payload["members"].clear()
        check(name + ":fresh_serialization", row.members == ("M1", "M2"))
    # Reuse the established authored input circuits to check that the reason
    # surface and the predicate consumed by runtime remain one definition.
    for case in pair_cases():
        if "terminal_mutation" in case:
            continue
        circuit = from_text(case["netlist"]).top
        devices = {d.name: d for d in circuit.devices}
        declared = case.get("rails", rails)
        supply = frozenset((*declared["vdd_nets"], *declared["vss_nets"]))
        issues = mos.differential_input_issues(devices["M1"], devices["M2"], supply_nets=supply)
        check(case["name"] + ":predicate_consistency",
              (not issues) == mos.is_differential_input_pair(devices["M1"], devices["M2"], supply_nets=supply))
    circuit = from_text(models + pair).top
    for first, second in (("M1", "M1"), ("missing", "M2")):
        try:
            explain_pair(circuit, first, second, **rails)
        except ValueError:
            check("invalid_query:" + first + ":" + second, True)
        else:
            check("invalid_query:" + first + ":" + second, False)
    # Compound CMFB alternatives share all four input members, but only their
    # consecutive ordered input units are supported stage constituent pairs.
    composite = ("M1 d1 g1 tail 0 N\nM2 d2 gc tail 0 N\n"
                 "M3 d3 g3 tail 0 N\nM4 d4 gc tail 0 N\n" + tail)
    resistors = "".join(f"R{i} d{i} vdd 10k\n" for i in range(1, 5))
    circuit = from_text(models + composite + resistors).top
    check("cmfb_subset_is_not_constituent",
          explain_pair(circuit, "M1", "M3", **rails).status == "stage_unresolved")
    for first, second in (("M1", "M2"), ("M3", "M4"), ("M1", "M4"), ("M3", "M2")):
        check(f"cmfb_constituent:{first}:{second}",
              explain_pair(circuit, first, second, **rails).status == "stage_recognized")
    # The paper stage carries its input units through the transconductance tag.
    formal = (composite + "MR ctrl ctrl 0 0 N\n"
              + "".join(f"MP{i} d{i} pb vdd vdd P\n" for i in range(1, 5))
              + "MPR pb pb vdd vdd P\n")
    circuit = from_text(models + formal).top
    check("formal_cmfb_subset_is_not_constituent",
          explain_pair(circuit, "M1", "M3", **rails).status == "stage_unresolved")
    check("formal_cmfb_constituent",
          explain_pair(circuit, "M1", "M2", **rails).status == "stage_recognized")
    sources = [Path(__file__), UNIT / "scripts/recognition_controls.py", *sorted((UNIT / "src/netlist_decomposition").glob("*.py"))]
    return {"scope": "Bounded input-promotion explanations; static controls, no simulation",
            "checks": checks, "passed": sum(c["passed"] for c in checks), "total": len(checks),
            "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(f"{result['passed']}/{result['total']} explanation controls pass")
    raise SystemExit(result["passed"] != result["total"])
