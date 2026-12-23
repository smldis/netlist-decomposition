"""Independent cross-consumer checks of the adopted body/well convention.

Uses authored literal circuits and the public APIs; no pytest or simulation.
The implementation lanes own their unit controls. This review compares their
claims where interfaces, topology, logic, saved analysis and presentation meet.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from dataclasses import asdict, replace
import hashlib
import itertools
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))
sys.path.insert(0, str(UNIT / "examples"))
from spice_canonical.canonical_netlist import BlackBox, Circuit, Connection, Device, Parameter
from netlist_decomposition import (
    DeviceCapabilityProfile, LogicExportError, TerminalRole, analyze_circuit,
    bind_control_logic, conditional_rail_clamps, decompose, device_capabilities,
    discover_power_domains, evaluate_logic, explain_level_transfer,
    export_combinational_verilog, load_analysis, recognize_logic, resolve_mos_terminals,
    save_analysis,
)
import inspect_domains


def mos(name, kind, d, g, s, *, body=None, pwell=None, nwell=None):
    terminals = [("d", d), ("g", g), ("s", s)]
    terminals.extend((pin, value) for pin, value in (("b", body), ("pw", pwell), ("nw", nwell)) if value is not None)
    return Device(name, kind, tuple(Connection(*pair) for pair in terminals))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    checks, rows = [], []

    def check(name, condition):
        checks.append({"name": name, "passed": bool(condition)})

    # Every terminal subset is evaluated through independently authored gate/
    # drain recurrence and analog dual-control output geometry. B intentionally
    # differs from PW/NW; an absent B must use S instead of either well.
    for body, pw, nw in itertools.product((False, True), repeat=3):
        label = f"B{int(body)}_PW{int(pw)}_NW{int(nw)}"
        def transistor(name, kind, drain, gate, source):
            return mos(name, kind, drain, gate, source, body=("bp" if kind == "pmos" else "bn") if body else None,
                       pwell="region_p" if pw else None, nwell="region_n" if nw else None)
        c = Circuit(label, ("a", "b", "q", "qb", "high", "return", "bp", "bn", "region_p", "region_n"), (
            transistor("P1", "pmos", "q", "qb", "high"), transistor("P2", "pmos", "qb", "q", "high"),
            transistor("N1", "nmos", "q", "a", "return"), transistor("N2", "nmos", "qb", "b", "return")))
        literal = asdict(c)
        power = discover_power_domains(c)
        by_name = {cap.device: cap for cap in power.devices}
        expected_bodies = {d.name: ("bp" if d.type == "pmos" else "bn") if body else
                           next(pin.net for pin in d.connections if pin.pin == "s") for d in c.devices}
        check(label + ":capability_body", all(cap.net("body") == expected_bodies[cap.device] for cap in power.devices))
        check(label + ":physical_terminals", all(len(cap.terminals) == 3 + body + pw + nw
              and sum(t.role == "body" for t in cap.terminals) == body for cap in power.devices))
        check(label + ":well_roles", all(cap.net("pwell") == ("region_p" if pw else None)
              and cap.net("nwell") == ("region_n" if nw else None) for cap in power.devices))
        check(label + ":source_authority", {(p.high, p.low, p.authority) for p in power.pairs} == {("high", "return", "topology_only")})
        transfer = explain_level_transfer(c, power_evidence=power)
        check(label + ":one_recurrence", len(transfer.cores) == 1 and set(transfer.cores[0].members) == {"P1", "P2"})
        channels = [*transfer.cores[0].channels, *(channel for branch in transfer.cores[0].branches for path in branch.paths for channel in path.channels)]
        check(label + ":recurrence_resolved_roles", {ch.device for ch in channels} == set(by_name)
              and all(ch.body == expected_bodies[ch.device] and ch.pwell == ("region_p" if pw else None)
                      and ch.nwell == ("region_n" if nw else None) for ch in channels))
        tags = decompose(c, vdd_nets=("high",), vss_nets=("return",))
        outputs = [tag for tag in tags if tag.kind == "dual_control_output_pair"]
        check(label + ":two_analog_output_pairs", len(outputs) == 2)
        check(label + ":output_body_witnesses", all(tag.net_for("n_body") == expected_bodies[tag.devices_for("n_device")[0]]
              and tag.net_for("p_body") == expected_bodies[tag.devices_for("p_device")[0]] for tag in outputs))
        check(label + ":output_well_witnesses", all(tag.net_for("n_pwell") == ("region_p" if pw else None)
              and tag.net_for("p_nwell") == ("region_n" if nw else None) for tag in outputs))
        check(label + ":output_convention_basis", all(dict(tag.properties).get("n_body_basis") == (None if body else "implicit_source_tie") for tag in outputs))
        analysis = analyze_circuit(c, vdd_nets=("high",), vss_nets=("return",), tags=tags, include_logic=False, power_evidence=power)
        summary = inspect_domains.summarize(analysis)
        displayed = {entry["device"]: entry for entry in summary["device_body_and_model_facts"]}
        check(label + ":user_visible_body_basis", all(entry["effective_body"] == expected_bodies[name]
              and entry["body_basis"] == ("explicit_terminal" if body else "implicit_source_tie")
              and entry["physical_body_present"] == body for name, entry in displayed.items()))
        check(label + ":user_visible_wells", all({r["role"] for r in entry["body_or_isolation"]} ==
              ({"body"} if body else set()) | ({"pwell"} if pw else set()) | ({"nwell"} if nw else set()) for entry in displayed.values()))
        with tempfile.TemporaryDirectory(prefix="body-integration-") as folder:
            path = Path(folder) / "analysis.json"
            save_analysis(analysis, path)
            with ExitStack() as stack:
                for target in ("netlist_decomposition.analysis.decompose", "netlist_decomposition.analysis.recognize_logic",
                               "netlist_decomposition.analysis.discover_power_domains"):
                    stack.enter_context(patch(target, side_effect=AssertionError("saved evidence reran recognition")))
                loaded = load_analysis(path)
                check(label + ":saved_body_well_evidence", loaded == analysis and inspect_domains.summarize(loaded) == summary)
        check(label + ":literal_canonical_unchanged", asdict(c) == literal)
        rows.append({"case": label, "literal": literal, "presentation": summary, "level_transfer": transfer.to_dict()})

    # The source tie is a scoped interface convention. It does not fill an
    # invalid exposed B, manufacture positional pin names, or authorize wells.
    base = mos("N", "nmos", "out", "in", "low")
    p = mos("P", "pmos", "out", "in", "high")
    for name, bad in (
        ("empty_body", replace(base, connections=(*base.connections, Connection("b", "")))),
        ("nonstring_body", replace(base, connections=(*base.connections, Connection("b", 7)))),
        ("duplicate_body_case", replace(base, connections=(*base.connections, Connection("b", "low"), Connection("B", "other")))),
        ("unknown_region", replace(base, connections=(*base.connections, Connection("extra", "unknown")))),
        ("positional_interface", replace(base, black_box=BlackBox("unknown", "positional"))),
    ):
        c = Circuit(name, ("in", "out", "high", "low"), (p, bad))
        cap = next(x for x in device_capabilities(c) if x.device == "N")
        check(name + ":no_default_from_malformed", resolve_mos_terminals(bad) is None and cap.effective_body is None and cap.polarity == "")
        if name != "nonstring_body":  # Logic's canonical contract requires string net identities.
            logic = recognize_logic(c, vdd_nets=("high",), vss_nets=("low",))
            check(name + ":no_local_function", not logic.gates)

    inverter = Circuit("implicit_inverter", ("in", "out", "high", "low"), (p, base))
    for explicit in (False, True):
        c = replace(inverter, devices=tuple(replace(d, connections=(*d.connections, Connection("b", resolve_mos_terminals(d).source)))
                    if explicit else d for d in inverter.devices))
        logic = recognize_logic(c, vdd_nets=("high",), vss_nets=("low",))
        check(f"inverter:{explicit}:complete", export_combinational_verilog(logic).complete)
        check(f"inverter:{explicit}:truth", all(evaluate_logic(logic, {"in": value})["out"] == 1 - value for value in (0, 1)))
        check(f"inverter:{explicit}:convention_visible", any("source-tie interface convention" in a for a in logic.assumptions) != explicit)
    for region in ("pw", "nw"):
        c = replace(inverter, devices=(p, replace(base, connections=(*base.connections, Connection(region, "low")))))
        logic = recognize_logic(c, vdd_nets=("high",), vss_nets=("low",))
        check(region + ":local_table_retained", len(logic.gates) == 1 and logic.gates[0].outputs[0].table == (1, 0))
        check(region + ":well_not_power_authority", any(i.code == "unproved_well_domain" for i in logic.unresolved))
        try:
            export_combinational_verilog(logic)
        except LogicExportError:
            blocked = True
        else:
            blocked = False
        check(region + ":no_hdl_even_when_well_net_is_rail", blocked)

    clamp = mos("MC", "nmos", "bias", "out", "low")
    c = replace(inverter, devices=(*inverter.devices, clamp))
    logic = recognize_logic(c, vdd_nets=("high",), vss_nets=("low",))
    view = bind_control_logic(c, logic)
    query = conditional_rail_clamps(view)
    check("clamp:implicit_body_authorized_only_under_existing_model", len(query.clamps) == 1 and query.clamps[0].body == "low")
    check("clamp:assumption_visible", any("implicit_source_tie" in a for a in query.clamps[0].assumptions))
    for region in ("pw", "nw"):
        changed = replace(c, devices=(*inverter.devices, replace(clamp, connections=(*clamp.connections, Connection(region, "low")))))
        bounded = bind_control_logic(changed, recognize_logic(changed, vdd_nets=("high",), vss_nets=("low",)))
        result = conditional_rail_clamps(bounded)
        check("clamp:" + region + ":no_unproved_well_authority", not result.clamps and any(i.code == "unproved_clamp_well_domain" for i in result.issues))

    # A typed opaque profile can expose wells and use the same body convention
    # without inheriting any ideal CMOS behavior or rewriting its physical pins.
    roles = (TerminalRole("DRAIN", "drain"), TerminalRole("CTRL", "gate"), TerminalRole("SOURCE", "source"),
             TerminalRole("PWELL", "pwell"), TerminalRole("NWELL", "nwell"))
    profile = DeviceCapabilityProfile("authored_power", "authored_dm", "power_mos", "n", "dmos", roles,
                                      "Independent review fixture", "oriented")
    opaque = Device("X", "power_mos", tuple(Connection(r.pin, r.role + "_net") for r in roles),
                    (Parameter("source_type", "authored_dm"),), BlackBox("authored_dm", "named"))
    original = asdict(opaque)
    capability = device_capabilities(Circuit("profile", (), (opaque,)), profiles=(profile,))[0]
    check("opaque_profile:body_uses_source", capability.effective_body == "source_net" and capability.body_basis == "implicit_source_tie")
    check("opaque_profile:both_wells_preserved", capability.net("pwell") == "pwell_net" and capability.net("nwell") == "nwell_net")
    check("opaque_profile:no_ideal_cmos_authority", capability.channel_behavior == "oriented" and capability.family == "dmos")
    check("opaque_profile:literal_incidence", asdict(opaque) == original and len(capability.terminals) == 5)

    output = {"date": "2026-10-05", "scope": "Independent authored cross-consumer body/well convention checks; no electrical simulation",
        "summary": {"passed": sum(c["passed"] for c in checks), "total": len(checks), "terminal_subsets": len(rows)},
        "checks": checks, "cases": rows,
        "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in
            [Path(__file__), UNIT / "examples/inspect_domains.py", *sorted((UNIT / "src/netlist_decomposition").glob("*.py"))]}}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, default=str) + "\n")
    print(json.dumps(output["summary"]))
    for row in checks:
        if not row["passed"]:
            print("FAIL", row["name"])
    return int(not all(c["passed"] for c in checks))


if __name__ == "__main__":
    raise SystemExit(main())
