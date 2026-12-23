"""Relative-voltage, device-limit and opaque-region controls; no simulation."""
from __future__ import annotations

import argparse
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import sys
import tempfile

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))
from spice_canonical.canonical_netlist import BlackBox, Circuit, Connection, Device, Parameter
from netlist_decomposition.analysis import analyze_circuit, load_analysis, save_analysis
from netlist_decomposition.device_capabilities import VoltageLimit
from netlist_decomposition.domain_qualification import qualify_device_domains, relative_voltage
from netlist_decomposition.technology import DeviceContract, TechnologyRegistry


def source(name, p, n, value):
    return Device(name, "vsource", (Connection("p", p), Connection("n", n)), (Parameter("dc", value),))


def fixture(offset="100", gate="3", *, body=False, missing_gate=False, conflict=False, region="30"):
    pins = ("D", "G", "S", "NW", "SUB") + (("B",) if body else ())
    roles = ("drain", "gate", "source", "nwell", "substrate") + (("body",) if body else ())
    nets = ("drain", "gate", "floating", "region", "substrate") + (("body",) if body else ())
    limits = (VoltageLimit("drain", "source", "0", "40", "authored 40V structural qualification control"),
              VoltageLimit("gate", "source", "-5", "5", "authored gate/source bound"),
              VoltageLimit("nwell", "body", "0", "40", "authored region/body bound"),
              VoltageLimit("substrate", "body", "0", "0", "authored substrate/body equality requirement"))
    contract = DeviceContract("wrapped_power_n", "with_body" if body else "source_body", "mos", pins, roles,
        "Authored mixed-device interface; values are not foundry ratings", "n", "dmos", "oriented", limits)
    registry = TechnologyRegistry("domain-controls", (contract,))
    d = Device("XPOWER", "wrapped_power_n", tuple(Connection(p, n) for p, n in zip(pins, nets)), (), BlackBox("wrapped_power_n", "named"))
    devices = (d, source("VFLOAT", "floating", "global", offset), source("VDRAIN", "drain", "floating", "20"),
               source("VREGION", "region", "floating", region), source("VSUB", "substrate", "floating", "0"))
    if not missing_gate: devices += (source("VGATE", "gate", "floating", gate),)
    if body: devices += (source("VBODY", "body", "floating", "0"),)
    if conflict: devices += (source("VCONFLICT", "gate", "floating", "4"),)
    c = Circuit("floating_power", ("global", "floating", "drain", "gate", "region", "substrate"), devices)
    return analyze_circuit(c, technology=registry, include_logic=False), registry


def run(output):
    checks, rows = [], []
    def check(name, condition): checks.append({"name": name, "passed": bool(condition)})
    for body in (False, True):
        for offset in ("0", "100", "-200", "1e30"):
            a, _ = fixture(offset, body=body)
            q = qualify_device_domains(a)
            power = next(d for d in q.devices if d.device == "XPOWER")
            label = f"B{int(body)}/{offset}"
            check(label + "/all_declared_limits", len(power.checks) == 4 and power.status == "established")
            check(label + "/reference_relative", [c.observed.value for c in power.checks] == ["20", "3", "30", "0"])
            check(label + "/dmos_oriented", power.family == "dmos" and power.channel_behavior == "oriented")
            check(label + "/does_not_establish_operation", "complete_operating_model" in power.unresolved)
            literal = a.technology_resolution.literal_circuit.devices[0]
            functional = a.circuit.devices[0]
            check(label + "/substrate_preserved_outside_conduction", any(p.pin == "SUB" for p in literal.connections)
                and not any(p.net == "substrate" for p in functional.connections)
                and any(c.positive_role == "substrate" and c.positive_net == "substrate" for c in power.checks))
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "analysis.json"
                save_analysis(a, path)
                check(label + "/saved_evidence", qualify_device_domains(load_analysis(path)) == q)
            rows.append({"case": label, "power": asdict(power)})
    a, _ = fixture(gate="6")
    q = next(d for d in qualify_device_domains(a).devices if d.device == "XPOWER")
    check("limits/gate_violation", q.status == "contradicted" and q.checks[1].reason == "outside_declared_static_bounds")
    a, _ = fixture(region="-2")
    q = next(d for d in qualify_device_domains(a).devices if d.device == "XPOWER")
    check("limits/region_violation", q.checks[2].status == "contradicted")
    a, _ = fixture(missing_gate=True)
    q = next(d for d in qualify_device_domains(a).devices if d.device == "XPOWER")
    check("unknown/gate_not_assumed", q.status == "unresolved" and q.checks[1].observed.value is None)
    check("unknown/unrelated_nets_not_zero", relative_voltage(a.power_evidence, "new_a", "new_b").status == "unresolved")
    a, _ = fixture(conflict=True)
    q = next(d for d in qualify_device_domains(a).devices if d.device == "XPOWER")
    check("conflict/whole_component_rejected", all(c.status == "contradicted" for c in q.checks))
    check("conflict/witness_retained", "VCONFLICT" in q.checks[1].observed.witnesses)
    a, registry = fixture()
    mapping = {c.net: "net_" + c.net for d in a.technology_resolution.literal_circuit.devices for c in d.connections}
    c = a.technology_resolution.literal_circuit
    renamed = replace(c, pins=tuple(mapping[n] for n in c.pins), devices=tuple(replace(d,
        connections=tuple(replace(p, net=mapping[p.net]) for p in d.connections)) for d in c.devices))
    q = next(d for d in qualify_device_domains(analyze_circuit(renamed, technology=registry, include_logic=False)).devices if d.device == "XPOWER")
    check("renaming/no_supply_name_heuristic", q.status == "established" and [v.observed.value for v in q.checks] == ["20", "3", "30", "0"])
    q = qualify_device_domains(analyze_circuit(Circuit("empty", (), ()), include_logic=False))
    check("empty/no_invented_domain", not q.devices)
    source_files = [Path(__file__), UNIT / "src/netlist_decomposition/domain_qualification.py"]
    data = {"scope": "Declared static relative-limit checks; authored ratings are not PDK/device qualification",
        "checks": checks, "passed": sum(c["passed"] for c in checks), "total": len(checks), "cases": rows,
        "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files}}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(data, indent=2) + "\n")
    print(f"{data['passed']}/{data['total']}")
    for c in checks:
        if not c["passed"]: print("FAIL", c["name"])
    return 0 if data["passed"] == data["total"] else 1


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    raise SystemExit(run(p.parse_args().output))
