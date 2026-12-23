"""Independent authored boundary probes; no heldout sources or simulator runs."""
from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))
from spice_canonical.canonical_netlist import Circuit, Connection, Device, Parameter, from_text
from netlist_decomposition.analysis import analyze_circuit, load_analysis, save_analysis
from netlist_decomposition.control_drivers import bind_control_logic
from netlist_decomposition.control_effects import explain_control_effects
from netlist_decomposition.device_capabilities import DeviceCapabilityProfile, TerminalRole, device_capabilities
from netlist_decomposition.engine import BlockIndex, CircuitGraph
from netlist_decomposition.level_transfer import explain_level_transfer
from netlist_decomposition.output_composition import resolve_output_compositions
from netlist_decomposition.power_domains import PowerInterface, PowerPortPair, discover_power_domains, validate_power_evidence


def mos(name, kind, d, g, s, b):
    return Device(name, kind, tuple(Connection(p, n) for p, n in zip(("d", "g", "s", "b"), (d, g, s, b))))


def change(circuit, name, pin, net):
    return replace(circuit, devices=tuple(replace(d, connections=tuple(replace(c, net=net) if c.pin == pin else c
        for c in d.connections)) if d.name == name else d for d in circuit.devices))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    checks = []

    def check(name, value):
        checks.append({"name": name, "passed": bool(value)})

    def rejects(name, call):
        try:
            call()
        except (TypeError, ValueError):
            check(name, True)
        else:
            check(name, False)

    # The actual defect found independently: an empty actual net must never
    # become an exact reviewed channel-power pair.
    interface = PowerInterface("CELL", ("h", "l", "well"), (PowerPortPair("h", "l"),), "Reviewer authored", ("well",))
    base_cell = Device("X", "CELL", tuple(Connection(p, n) for p, n in zip(interface.pins, ("high", "low", "body"))))
    for pin in interface.pins:
        for bad in ("", None, 7):
            changed = replace(base_cell, connections=tuple(replace(c, net=bad) if c.pin == pin else c for c in base_cell.connections))
            try:
                evidence = discover_power_domains(Circuit("fixture", (), (changed,)), interfaces=(interface,))
                passed = not evidence.pairs and not evidence.interfaces and any(i.code == "power_interface_mismatch" for i in evidence.issues)
            except (TypeError, ValueError):
                passed = True
            check(f"interface/{pin}/{bad!r}/reject_malformed", passed)
        repeated = replace(base_cell, connections=(*base_cell.connections, next(c for c in base_cell.connections if c.pin == pin)))
        check(f"interface/{pin}/reject_repeated", not discover_power_domains(Circuit("fixture", (), (repeated,)), interfaces=(interface,)).pairs)
    positive = discover_power_domains(Circuit("fixture", (), (base_cell,)), interfaces=(interface,))
    check("interface/preserve_exact_authority", len(positive.pairs) == 1 and positive.pairs[0].authority == "declared_interface")

    # Exact model/role matching is separate from bipolar channel operation.
    roles = tuple(TerminalRole(p, r) for p, r in (("d", "drain"), ("g", "gate"), ("s", "source"), ("tj", "thermal_junction"), ("tc", "thermal_case")))
    profile = DeviceCapabilityProfile("PWR", "PWR", "vdmos", "n", "dmos", roles, "Authored interface", "oriented")
    thermal = Device("M", "vdmos", tuple(Connection(r.pin, r.pin + "_net") for r in roles), (Parameter("model", "PWR"),))
    cap = device_capabilities(Circuit("thermal", (), (thermal,)), profiles=(profile,))[0]
    check("capability/implicit_body_separate_from_physical_pins", cap.net("body") == "s_net"
          and cap.body_basis == "implicit_source_tie" and not any(t.role == "body" for t in cap.terminals)
          and cap.net("thermal_junction") == "tj_net")
    rejects("capability/dmos_ideal_abstraction_rejected", lambda: replace(profile, channel_behavior="ideal_bidirectional"))
    for role in ("drain", "gate", "source", "body"):
        roles2 = (*roles, TerminalRole("extra", role))
        if role == "body":
            roles2 = (*roles2, TerminalRole("extra2", "body"))
        rejects("capability/repeated_role/" + role, lambda rs=roles2: replace(profile, terminals=rs))
    for i, terminal in enumerate(thermal.connections):
        changed = replace(thermal, connections=(*thermal.connections, terminal))
        value = device_capabilities(Circuit("thermal", (), (changed,)), profiles=(profile,))[0]
        check(f"capability/repeated_pin/{i}", value.basis == "unresolved_interface" and value.channel_behavior == "unproved")
    conflicting = replace(thermal, parameters=(*thermal.parameters, Parameter("source_type", "OTHER")))
    check("capability/conflicting_identity", device_capabilities(Circuit("thermal", (), (conflicting,)), profiles=(profile,))[0].basis == "unresolved_interface")

    # Independent source values never provide source intent or absolute ground.
    base = Circuit("floating", ("a", "high", "low"), (mos("P", "pmos", "o", "a", "high", "pb"), mos("N", "nmos", "o", "a", "low", "nb")))
    def voltage(name, p, n, value):
        return Device(name, "vsource", (Connection("p", p), Connection("n", n)), (Parameter("dc", value),))
    source = voltage("V", "high", "low", "5")
    floating = discover_power_domains(replace(base, devices=(*base.devices, source)))
    check("power/floating_relative_voltage", floating.pairs[0].voltage == "5" and floating.pairs[0].authority == "voltage_order")
    check("power/bodies_remain_distinct", {c.net("body") for c in floating.devices if c.polarity} == {"pb", "nb"})
    zero = discover_power_domains(replace(base, devices=(*base.devices, voltage("V", "high", "low", "0"))))
    check("power/zero_does_not_merge_rails", zero.pairs[0].authority == "contradicted_voltage_order" and zero.pairs[0].high != zero.pairs[0].low)
    inconsistent = replace(base, devices=(*base.devices, source, voltage("V2", "high", "x", "2"), voltage("V3", "x", "low", "4")))
    contradiction = discover_power_domains(inconsistent)
    check("power/inconsistent_component_abstains", all(p.voltage is None for p in contradiction.pairs) and any(i.code == "inconsistent_voltage_constraints" for i in contradiction.issues))
    for field, value in (("source", "PULSE(0 5 0 1n 1n 1u 2u)"), ("dc", "{VD}"), ("ac", "5"), ("dc", "NaN"), ("dc", "1e999999")):
        changed = replace(source, parameters=(Parameter(field, value),))
        result = discover_power_domains(replace(base, devices=(*base.devices, changed)))
        check("power/no_numeric_authority/" + value, not result.voltages and all(p.voltage is None for p in result.pairs))

    # Save/load is closed and exact-scope, but a same-digest caller-supplied
    # power snapshot remains trusted producer data by explicit public contract.
    analysis = analyze_circuit(base, include_logic=False)
    rejects("scope/foreign_power", lambda: analyze_circuit(replace(base, name="other"), power_evidence=analysis.power_evidence, include_logic=False))
    fake_pair = replace(analysis.power_evidence.pairs[0], authority="caller_supplied_claim")
    trusted = replace(analysis.power_evidence, pairs=(fake_pair,))
    validate_power_evidence(base, trusted)
    check("scope/trusted_producer_is_not_reproof", trusted.pairs[0].authority == "caller_supplied_claim")
    with TemporaryDirectory() as directory:
        path = Path(directory) / "analysis.json"
        save_analysis(analysis, path)
        check("snapshot/round_trip", load_analysis(path) == analysis)
        payload = json.loads(path.read_text())
        del payload["power_evidence"]
        path.write_text(json.dumps(payload))
        check("snapshot/older_schema_without_power", load_analysis(path).power_evidence is None)
        payload = analysis.to_dict()
        payload["power_evidence"]["circuit_sha256"] = "wrong"
        path.write_text(json.dumps(payload))
        rejects("snapshot/stale_power_digest", lambda: load_analysis(path))
        payload = analysis.to_dict()
        payload["power_evidence"]["unrecognized_class"] = "os.system"
        path.write_text(json.dumps(payload))
        rejects("snapshot/unknown_fields", lambda: load_analysis(path))

    # Neutral recurrence: independently authored topology, explicit physical
    # source and body differences, and adversarial repetitions/rewiring.
    recurrence = Circuit("recurrence", ("a", "b"), (mos("PA", "pmos", "x", "y", "h", "pb"), mos("PB", "pmos", "y", "x", "h", "pb"),
        mos("NA", "nmos", "x", "a", "l", "nb"), mos("NB", "nmos", "y", "b", "l", "nb")))
    explained = explain_level_transfer(recurrence)
    check("recurrence/exact_core_and_branch", len(explained.cores) == 1 and explained.cores[0].members == ("PA", "PB") and
          {p.members for b in explained.cores[0].branches for p in b.paths} == {("NA",), ("NB",)})
    check("recurrence/internal_source_not_rail", not explained.cores[0].source_declared_roles and not explained.cores[0].source_is_port)
    for name in ("PA", "PB"):
        original = next(d for d in recurrence.devices if d.name == name)
        for terminal in original.connections:
            bad = replace(original, connections=(*original.connections, terminal))
            circuit = replace(recurrence, devices=tuple(bad if d.name == name else d for d in recurrence.devices))
            check(f"recurrence/repeated/{name}/{terminal.pin}", not explain_level_transfer(circuit).cores)
        for pin in ("d", "g", "s"):
            check(f"recurrence/rewired/{name}/{pin}", not explain_level_transfer(change(recurrence, name, pin, "unrelated")).cores)
        check("recurrence/body_difference_allowed/" + name, bool(explain_level_transfer(change(recurrence, name, "b", "different_well")).cores))
    for name in ("NA", "NB"):
        for pin in ("d", "s"):
            result = explain_level_transfer(change(recurrence, name, pin, "unrelated"))
            check(f"recurrence/branch_rewired/{name}/{pin}", len(result.cores) == 1 and not result.cores[0].branches)
    shared = change(change(recurrence, "NA", "s", "tail"), "NB", "s", "tail")
    shared = replace(shared, devices=(*shared.devices, mos("T", "nmos", "tail", "bias", "l", "nb")))
    result = explain_level_transfer(shared)
    check("recurrence/shared_tail_not_disjoint_path", all(b.reference == "tail" and all("T" not in p.members for p in b.paths) for b in result.cores[0].branches))
    check("recurrence/path_bound_exposed", explain_level_transfer(shared, max_depth=1).cores[0].paths_truncated)
    rejects("recurrence/stale_power_rejected", lambda: explain_level_transfer(recurrence, power_evidence=floating))

    # The neutral dual-control pair needs distinct nonrail controls and one
    # complete known-polarity source-to-own-rail interface on each side.
    pair = Circuit("pair", (), (mos("N", "nmos", "o", "a", "l", "nb"), mos("P", "pmos", "o", "b", "h", "pb")))
    def pairs(circuit):
        blocks = BlockIndex()
        resolve_output_compositions(CircuitGraph(circuit, vdd_nets={"h"}, vss_nets={"l"}), blocks)
        return tuple(blocks.of_kind("dual_control_output_pair"))
    check("output/distinct_controls", len(pairs(pair)) == 1)
    for name, pin, net in (("N", "g", "b"), ("N", "d", "other"), ("N", "s", "h"), ("P", "s", "l"), ("N", "g", "l"), ("P", "g", "h"), ("N", "d", "l"), ("P", "g", "o")):
        check(f"output/reject/{name}/{pin}/{net}", not pairs(change(pair, name, pin, net)))
    for name in ("N", "P"):
        original = next(d for d in pair.devices if d.name == name)
        for terminal in original.connections:
            bad = replace(original, connections=(*original.connections, terminal))
            circuit = replace(pair, devices=tuple(bad if d.name == name else d for d in pair.devices))
            check(f"output/repeated/{name}/{terminal.pin}", not pairs(circuit))
    check("output/no_stage_from_pair_alone", all(t.kind == "dual_control_output_pair" for t in pairs(pair)))

    # An inverter-driven conditional clamp: independently known function !a.
    controlled = Circuit("clamp", ("a", "h", "l"), (mos("PI", "pmos", "drive", "a", "h", "h"), mos("NI", "nmos", "drive", "a", "l", "l"),
        mos("MC", "nmos", "bias", "drive", "l", "l"), mos("MR", "nmos", "bias", "bias", "l", "l"), mos("MO", "nmos", "out", "bias", "l", "l")))
    view = bind_control_logic(controlled, vdd_nets=("h",), vss_nets=("l",))
    a = analyze_circuit(controlled, vdd_nets=("h",), vss_nets=("l",), control_view=view)
    for bit in (0, 1):
        effects = explain_control_effects(a, controls={"a": bit})
        selected = tuple(e for e in effects.clamps if e.clamp.device == "MC")
        check(f"effects/inverter_oracle/{bit}", len(selected) == 1 and selected[0].state == ("conducting" if bit == 0 else "open"))
        check(f"effects/mirror_attachment/{bit}", any(s.kind in {"current_mirror_block", "current_mirror_block_candidate"} for s in selected[0].structures))
        rejects(f"effects/contradictory_internal/{bit}", lambda b=bit: explain_control_effects(a, controls={"a": b, "drive": b}))
    rejects("effects/rail_contradiction", lambda: explain_control_effects(a, controls={"h": 0}))
    rejects("effects/foreign_net", lambda: explain_control_effects(a, controls={"absent": 1}))
    rejects("effects/stale_bound_view", lambda: explain_control_effects(a, control_view=replace(view, result_sha256="wrong")))
    for invalid in (True, "1", 0.5, 2):
        rejects("effects/nonbinary/" + repr(invalid), lambda v=invalid: explain_control_effects(a, controls={"a": v}))

    # Parser regression found independently: the OFF flag of an undeclared
    # three-terminal VDMOS must not become an ordinary MOS model identity.
    for spelling in ("off", "OFF"):
        data = from_text("Authored review\nM1 d g s MISSING " + spelling + " w=1u\n", spice_format="ngspice")
        check("parser/unknown_three_terminal_with_" + spelling, data.top.devices[0].type == "unresolved" and not data.top.devices[0].connections and bool(data.diagnostics))
    ordinary = from_text("Authored review\n.model OFF NMOS\nM1 d g s body OFF\n", spice_format="ngspice")
    check("parser/declared_model_named_off", ordinary.top.devices[0].type == "nmos" and dict((c.pin, c.net) for c in ordinary.top.devices[0].connections)["b"] == "body")
    for body, flags, expected_pins in (("d g s", "", ("d", "g", "s")), ("d g s tj tc", "thermal", ("d", "g", "s", "tj", "tc"))):
        data = from_text("Authored review\n.model POW VDMOS\nM1 " + body + " POW " + flags + "\n", spice_format="ngspice")
        check("parser/vdmos/" + flags, data.top.devices[0].type == "vdmos" and tuple(c.pin for c in data.top.devices[0].connections) == expected_pins and not data.diagnostics)
    for line in ("M1 d g s body POW", "M1 d g s tj tc POW", "M1 d g s tj tc UNKNOWN thermal"):
        data = from_text("Authored review\n.model POW VDMOS\n" + line + "\n", spice_format="ngspice")
        check("parser/unsupported_interface/" + line, data.top.devices[0].type == "unresolved" and bool(data.diagnostics))

    files = [UNIT / "src/netlist_decomposition" / (name + ".py") for name in
             ("power_domains", "device_capabilities", "level_transfer", "control_effects", "output_composition", "analysis", "control_drivers")]
    files.extend((UNIT.parent / "spice-canonical/src/spice_canonical/canonical_netlist.py", Path(__file__)))
    record = {"review_date": "2026-10-05", "scope": "Independent authored soundness review; no heldout feature evaluation or electrical proof",
              "passed": sum(c["passed"] for c in checks), "total": len(checks), "checks": checks,
              "source_sha256": {str(f.relative_to(UNIT)) if f.is_relative_to(UNIT) else "../" + str(f.relative_to(UNIT.parent)):
                                hashlib.sha256(f.read_bytes()).hexdigest() for f in files},
              "gaps": ["Trusted same-digest snapshots are not semantically authenticated.", "No universal completeness or accuracy conclusion follows from these authored cases.", "No electrical simulation, pytest, OTA verifier or heldout source feature query ran."]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps({"passed": record["passed"], "total": record["total"], "failed": [c["name"] for c in checks if not c["passed"]]}))
    return 0 if record["passed"] == record["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
