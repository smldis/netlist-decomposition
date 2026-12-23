"""VDMOS terminal-boundary checks and corpus extraction preservation; no simulation."""
from __future__ import annotations
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
from recognition_corpus import UNIT, cases, prepare
from spice_canonical.canonical_netlist import from_file, from_text, from_canonical_text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    checks = []
    def check(name, passed):
        checks.append({"name": name, "passed": bool(passed)})
    for model in ("N", "P"):
        for prefix in ("", "renamed_"):
            for thermal in (False, True):
                pins = ("d", "g", "s", "tj", "tc") if thermal else ("d", "g", "s")
                nets = tuple(prefix + x for x in pins)
                text = f"Authored VDMOS\n.model {model} VDMOS {'nchan' if model == 'N' else 'pchan'}\n"
                text += "M1 " + " ".join(nets) + " " + model + (" thermal" if thermal else "") + " mu=2\n"
                data = from_text(text, spice_format="ngspice")
                device, = data.top.devices
                label = f"{model}:{prefix}:{thermal}"
                check(label + ":clean", not data.diagnostics)
                check(label + ":technology", device.type == "vdmos")
                check(label + ":interface", tuple((c.pin, c.net) for c in device.connections) == tuple(zip(pins, nets)))
                check(label + ":model", dict((p.name, p.value) for p in device.parameters).get("model") == model)
                check(label + ":roundtrip", from_canonical_text(data.render()) == data)
    for name, line, declaration in (
        ("missing_model", "M1 d g s b", ""),
        ("unknown_three_terminal", "M1 d g s UNKNOWN", ""),
        ("unknown_three_terminal_off", "M1 d g s UNKNOWN off", ""),
        ("four_terminal_vdmos", "M1 d g s b V", ".model V VDMOS"),
        ("missing_thermal_flag", "M1 d g s tj tc V", ".model V VDMOS"),
        ("opaque_thermal", "M1 d g s tj tc UNKNOWN thermal", ""),
        ("body_model_collision", "M1 d g s V N", ".model V VDMOS\n.model N NMOS"),
        ("extra_terminal", "M1 d g s V extra", ".model V VDMOS"),
    ):
        data = from_text("Authored boundary\n" + declaration + "\n" + line + "\n", spice_format="ngspice")
        device, = data.top.devices
        check(name + ":diagnostic", bool(data.diagnostics))
        check(name + ":no_invented_incidence", device.type == "unresolved" and not device.connections)
        check(name + ":raw", dict((p.name, p.value) for p in device.parameters).get("raw") == line[3:])
    for dialect in ("eldo", "ngspice"):
        for declared in (False, True):
            data = from_text("* Ordinary MOS\n" + (".model N NMOS\n" if declared else "") +
                             "M1 d g s b N off w=1u\n", spice_format=dialect)
            d, = data.top.devices
            check(f"ordinary:{dialect}:{declared}", not data.diagnostics and
                  tuple(c.pin for c in d.connections) == ("d", "g", "s", "b") and
                  d.type == ("nmos" if declared else "mosfet") and
                  dict((p.name, p.value) for p in d.parameters) == {"model": "N", "arguments": "off", "w": "1u"})
    data = from_text(".model V VDMOS\nM1 d g s V\n", spice_format="eldo")
    check("ngspice_only", bool(data.diagnostics) and data.top.devices[0].type == "unresolved")
    fixture = UNIT / "evaluation/fixtures/power-device-sources"
    manifest = json.loads((fixture / "sources.json").read_text())
    sources = {}
    for row in manifest["cases"]:
        path = fixture / row["path"]
        check(row["path"] + ":hash", hashlib.sha256(path.read_bytes()).hexdigest() == row["sha256"])
        data = from_file(path, spice_format="ngspice")
        sources[row["path"]] = asdict(data)
        check(row["path"] + ":clean", not data.diagnostics)
        for key, expected in manifest["expected_corrected"].items():
            if not key.startswith("dcdc" if "dcdc" in row["path"] else "100W"):
                continue
            d = next(d for d in data.top.devices if d.name == key.split("_", 1)[1])
            check(key + ":interface", {c.pin: c.net for c in d.connections} == expected["pins"])
            check(key + ":model", d.type == "vdmos" and dict((p.name, p.value) for p in d.parameters)["model"] == expected["model"])
    baseline = UNIT / "evaluation/runs/2026-10-05-iterations/after.json"
    old = {c["id"]: c for c in json.loads(baseline.read_text())["cases"]}
    for case in cases(UNIT.parent, include_reserve=True):
        circuit, evidence = prepare(case["path"], case)
        got = [{"name": d.name, "type": d.type, "pins": {c.pin: c.net for c in d.connections}} for d in circuit.devices]
        check(case["id"] + ":preserved", got == old[case["id"]]["connectivity"] and
              json.loads(json.dumps(evidence["diagnostics"], default=str)) == old[case["id"]]["diagnostics"]
              and not evidence["truncated"])
    paths = [Path(__file__), fixture / "sources.json", *(fixture / x["path"] for x in manifest["cases"]),
             UNIT.parent / "spice-canonical/src/spice_canonical/canonical_netlist.py"]
    record = {"scope": "VDMOS represented-terminal correction; previous corpus extraction preservation; not electrical qualification",
              "passed": sum(c["passed"] for c in checks), "total": len(checks), "checks": checks,
              "source_sha256": {str(p.relative_to(UNIT)) if p.is_relative_to(UNIT) else "../" + str(p.relative_to(UNIT.parent)):
                                hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
              "baseline_sha256": hashlib.sha256(baseline.read_bytes()).hexdigest(), "source_cases": sources}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(record, indent=2, default=str) + "\n")
    print(f"{record['passed']}/{record['total']} canonical power controls")
    for row in checks:
        if not row["passed"]: print("FAIL", row["name"])
    return int(record["passed"] != record["total"])


if __name__ == "__main__":
    raise SystemExit(main())
