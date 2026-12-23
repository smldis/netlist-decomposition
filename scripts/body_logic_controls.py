"""Standalone controls for optional B/PW/NW in Boolean and clamp consumers.

Expected inverter table is authored as (1, 0), before running recognition.
Distinct wells retain local channel tables but cannot authorize powered HDL,
driver propagation or conditional clamps without well/model authority.
No pytest or analog simulation is used.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))

from spice_canonical.canonical_netlist import BlackBox, Circuit, Connection, Device, Parameter
from netlist_decomposition.analysis import analyze_circuit, load_analysis, save_analysis
from netlist_decomposition.control_drivers import (
    ChannelModel, bind_control_logic, conditional_rail_clamps, explain_control_driver,
    logic_prerequisite_audit,
)
from netlist_decomposition.logic import evaluate_logic, export_combinational_verilog, recognize_logic
from netlist_decomposition.mos_interfaces import resolve_mos_terminals


def transistor(name, kind, drain, gate, source, *, body=None, wells=False, named=False):
    pins = [("d", drain), ("g", gate), ("s", source)]
    if body is not None:
        pins.append(("b", body))
    if wells:
        pins.extend((("pw", "pwell_region"), ("nw", "nwell_region")))
    identity = "opaque_" + kind
    return Device(name, kind, tuple(Connection(*pin) for pin in pins),
                  parameters=(Parameter("source_type", identity),) if named else (),
                  black_box=BlackBox(identity, "named") if named else None)


def inverter(*, bodyless=True, named=False, wells=False, clamp=False):
    devices = [transistor("MP", "pmos", "q", "a", "vdd", body=None if bodyless else "vdd", wells=wells, named=named),
               transistor("MN", "nmos", "q", "a", "vss", body=None if bodyless else "vss", wells=wells, named=named)]
    if clamp:
        devices.append(transistor("MC", "nmos", "bias", "q", "vss", body=None if bodyless else "vss", named=named))
    return Circuit("body_convention", ("a", "q", "bias", "vdd", "vss"), tuple(devices))


def alter(circuit, name, change):
    return replace(circuit, devices=tuple(change(device) if device.name == name else device for device in circuit.devices))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    checks, examples = [], {}

    def check(name, value):
        checks.append({"name": name, "passed": bool(value)})

    def rejects(name, action):
        try:
            action()
        except (ValueError, TypeError):
            check(name, True)
        else:
            check(name, False)

    def bind(circuit):
        return bind_control_logic(circuit, vdd_nets=("vdd",), vss_nets=("vss",))

    models = tuple(ChannelModel("opaque_" + kind, kind, "Authored CMOS interface authority") for kind in ("nmos", "pmos"))

    for named in (False, True):
        for bodyless in (False, True):
            key = ("named" if named else "native") + ("_implicit" if bodyless else "_explicit")
            circuit = inverter(bodyless=bodyless, named=named, clamp=True)
            original = circuit
            view = bind(circuit)
            check(key + "/local_inverter", len(view.result.gates) == 1 and view.result.gates[0].outputs[0].table == (1, 0))
            for bit in (0, 1):
                check(key + f"/evaluate_{bit}", evaluate_logic(view.result, {"a": bit}) == {"q": 1 - bit})
            driver = explain_control_driver(view, "q")
            check(key + "/driver", driver.status == "proved_from_binary_ports" and driver.table == (1, 0))
            check(key + "/gate_body_provenance", any("implicit_source_tie" in item for item in view.result.gates[0].evidence) == bodyless)
            clamps = conditional_rail_clamps(view, channel_models=models if named else ())
            check(key + "/clamp", len(clamps.clamps) == 1 and (clamps.clamps[0].body, clamps.clamps[0].rail) == ("vss", "vss"))
            check(key + "/clamp_body_provenance", bool(clamps.clamps[0].assumptions) == bodyless)
            check(key + "/serialization_only_new_assumptions", ("assumptions" in clamps.clamps[0].to_dict()) == bodyless)
            check(key + "/literal_incidence_preserved", circuit == original and all(
                len(device.connections) == (3 if bodyless else 4) for device in circuit.devices))
            if named:
                unapproved = conditional_rail_clamps(view)
                check(key + "/no_model_promotion", not unapproved.clamps and any(
                    issue.code == "unapproved_driver_channel_model" for issue in unapproved.issues))
            analysis = analyze_circuit(circuit, vdd_nets=("vdd",), vss_nets=("vss",), control_view=view, include_hdl=True)
            path = args.output / (key + "-analysis.json")
            save_analysis(analysis, path)
            loaded = load_analysis(path)
            check(key + "/saved_roundtrip", loaded == analysis)
            loaded_clamps = conditional_rail_clamps(loaded.logic_views[0].control_view, channel_models=models if named else ())
            check(key + "/loaded_clamp_convention", loaded_clamps == clamps)
            examples[key] = {"logic": view.result.to_dict(), "clamps": clamps.to_dict()}

    explicit = bind(inverter(bodyless=False))
    check("preservation/explicit_assumptions_unchanged", len(explicit.result.assumptions) == 4)
    check("preservation/explicit_evidence_unchanged", explicit.result.gates[0].evidence == (
        "exhaustive_binary_valuations=2", "one conducting rail network at every valuation",
        "private internal diffusion nodes; explicit matching body rails"))

    for bodyless in (False, True):
        key = "wells_" + ("implicit" if bodyless else "explicit")
        circuit = inverter(bodyless=bodyless, wells=True, clamp=True)
        view = bind(circuit)
        terminals = resolve_mos_terminals(circuit.devices[1])
        check(key + "/independent_roles", (terminals.body, terminals.pwell, terminals.nwell) == ("vss", "pwell_region", "nwell_region"))
        check(key + "/local_table", len(view.result.gates) == 1 and view.result.gates[0].outputs[0].table == (1, 0))
        check(key + "/explicit_condition", any(issue.code == "unproved_well_domain" for issue in view.result.unresolved))
        check(key + "/wells_not_channel_rails", view.result.gates[0].high_nets == ("vdd",) and view.result.gates[0].low_nets == ("vss",))
        rejects(key + "/no_hdl", lambda: export_combinational_verilog(view.result))
        rejects(key + "/no_evaluation", lambda: evaluate_logic(view.result, {"a": 0}))
        check(key + "/no_driver", explain_control_driver(view, "q").status == "unresolved")
        check(key + "/no_clamp", not conditional_rail_clamps(view).clamps)
        audit = logic_prerequisite_audit(view)
        check(key + "/not_malformed", any(issue.code == "unproved_well_domain" for issue in audit)
              and not any(issue.code == "incomplete_mos_interface" for issue in audit))
        analysis = analyze_circuit(circuit, vdd_nets=("vdd",), vss_nets=("vss",), control_view=view, include_hdl=True)
        path = args.output / (key + "-analysis.json")
        save_analysis(analysis, path)
        check(key + "/saved_unqualified_roundtrip", load_analysis(path) == analysis and analysis.logic_views[0].hdl is None)
        examples[key] = view.result.to_dict()

    for bodyless in (False, True):
        circuit = inverter(bodyless=bodyless, clamp=True)
        circuit = alter(circuit, "MC", lambda d: replace(d, connections=d.connections + (
            Connection("pw", "pwell_region"), Connection("nw", "nwell_region"))))
        result = conditional_rail_clamps(bind(circuit))
        check(f"clamp_wells/{bodyless}", not result.clamps and any(issue.code == "unproved_clamp_well_domain" for issue in result.issues))

    circuit = inverter(clamp=True)
    for name, connections in (
        ("explicit_override", (Connection("b", "wrong_body"),)),
        ("empty_body", (Connection("b", ""),)),
        ("duplicate_body", (Connection("b", "vss"), Connection("b", "vss"))),
        ("case_duplicate_body", (Connection("B", "vss"), Connection("b", "vss"))),
        ("unknown_isolation", (Connection("iso", "region"),)),
    ):
        changed = alter(circuit, "MC", lambda d: replace(d, connections=d.connections + connections))
        check("negative_clamp/" + name, not conditional_rail_clamps(bind(changed)).clamps)
        changed = alter(inverter(), "MN", lambda d: replace(d, connections=d.connections + connections))
        rejects("negative_logic/" + name, lambda: export_combinational_verilog(bind(changed).result))

    uppercase = replace(circuit, devices=tuple(replace(device, connections=tuple(
        replace(pin, pin=pin.pin.upper()) for pin in device.connections)) for device in circuit.devices))
    upper_view = bind(uppercase)
    check("roles/case_insensitive_driver", explain_control_driver(upper_view, "q").status == "proved_from_binary_ports")
    check("roles/case_insensitive_clamp", len(conditional_rail_clamps(upper_view).clamps) == 1)
    check("roles/literal_case_preserved", all(pin.pin.isupper() for device in uppercase.devices for pin in device.connections))

    # Explicit/implicit source ties share the existing body-rail prerequisite.
    # The upper series source of this NAND is internal, so neither form is
    # silently promoted under the current static CMOS body-domain predicate.
    for bodyless in (False, True):
        devices = (transistor("PA", "pmos", "q", "a", "vdd", body=None if bodyless else "vdd"),
                   transistor("PB", "pmos", "q", "b", "vdd", body=None if bodyless else "vdd"),
                   transistor("NA", "nmos", "q", "a", "internal", body=None if bodyless else "internal"),
                   transistor("NB", "nmos", "internal", "b", "vss", body=None if bodyless else "vss"))
        nand = Circuit("source_tied_series", ("a", "b", "q", "vdd", "vss"), devices)
        result = recognize_logic(nand, vdd_nets=("vdd",), vss_nets=("vss",))
        rejects(f"internal_source_body/{bodyless}", lambda: export_combinational_verilog(result))
        check(f"internal_source_audit/{bodyless}", any(issue.code == "unproved_body_supply" and issue.members == ("NA",)
              for issue in logic_prerequisite_audit(bind(nand))))

    files = (Path(__file__).resolve(), *(UNIT / "src/netlist_decomposition" / name for name in (
        "logic.py", "control_drivers.py", "mos_interfaces.py")))
    evidence = {"scope": "Authored interface and conditional ideal-switch controls, not electrical validation",
                "source_sha256": {str(path.relative_to(UNIT)): hashlib.sha256(path.read_bytes()).hexdigest() for path in files},
                "checks": len(checks), "passed": sum(row["passed"] for row in checks),
                "results": checks, "examples": examples}
    (args.output / "body-logic-controls.json").write_text(json.dumps(evidence, indent=2) + "\n")
    print(json.dumps({key: evidence[key] for key in ("checks", "passed")}))
    for row in checks:
        if not row["passed"]:
            print("FAIL " + row["name"])
    return int(evidence["checks"] != evidence["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
