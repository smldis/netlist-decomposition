"""Standalone prospective supply/device controls and real-source observations."""
from __future__ import annotations

import argparse
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import sys

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))
from spice_canonical.canonical_netlist import BlackBox, Circuit, Connection, Device, Parameter
from netlist_decomposition.device_capabilities import (
    DeviceCapabilityProfile, TerminalRole, VoltageLimit, device_capabilities,
)
from netlist_decomposition.power_domains import (
    PowerInterface, PowerPortPair, discover_power_domains, validate_power_evidence,
    power_interface_from_logic_contract,
)
from netlist_decomposition.library_profiles import build_sky130_profile
from recognition_corpus import prepare, cases


def mos(name, kind, d, g, s, b):
    return Device(name, kind, tuple(Connection(pin, net) for pin, net in zip(("d", "g", "s", "b"), (d, g, s, b))))


def source(name, p, n, value, parameter="dc"):
    return Device(name, "vsource", (Connection("p", p), Connection("n", n)), (Parameter(parameter, value),))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    fixture = UNIT / "evaluation/fixtures/power-evidence/prospective.json"
    expected = json.loads(fixture.read_text())
    checks, observations = [], []

    def check(name, result):
        checks.append({"name": name, "passed": bool(result)})

    def raises(name, call):
        try:
            call()
        except ValueError:
            check(name, True)
        else:
            check(name, False)

    base = Circuit("floating", ("in", "out", "boot", "switch", "pb", "nb"), (
        mos("P", "pmos", "out", "in", "boot", "pb"), mos("N", "nmos", "out", "in", "switch", "nb")))
    r = discover_power_domains(base)
    check("floating:no_manual_rails", [(p.high, p.low, p.authority) for p in r.pairs] == [("boot", "switch", "topology_only")])
    check("floating:bodies_separate", [(c.device, c.net("body")) for c in r.devices] == [("N", "nb"), ("P", "pb")])
    check("floating:no_boolean_authority", all(c.channel_behavior == "unproved" for c in r.devices))
    check("floating:exact_witnesses", r.pairs[0].witnesses == ("N", "P") and r.pairs[0].junctions == ("out",))
    for label, sources, value, authority in (
        ("direct", (source("Vboot", "boot", "switch", "5"),), "5", "voltage_order"),
        ("reversed_source", (source("Vboot", "switch", "boot", "-5"),), "5", "voltage_order"),
        ("source_field_suffix", (source("Vboot", "boot", "switch", "5000m", "source"),), "5", "voltage_order"),
        ("zero_source", (source("Vboot", "boot", "switch", "0"),), "0", "contradicted_voltage_order"),
        ("negative_source", (source("Vboot", "boot", "switch", "-5"),), "-5", "contradicted_voltage_order"),
        ("series", (source("V1", "boot", "mid", "3"), source("V2", "mid", "switch", "2")), "5", "voltage_order"),
        ("floating_on_large_common_mode", (source("V1", "boot", "0", "1e30"), source("V2", "switch", "0", "999999999999999999999999999999")), "1", "voltage_order"),
        ("decimal_exact", (source("V1", "boot", "mid", ".1"), source("V2", "mid", "switch", ".2"), source("V3", "boot", "switch", ".3")), "0.3", "voltage_order"),
        ("inconsistent", (source("V1", "boot", "switch", "5"), source("V2", "boot", "switch", "6")), None, "topology_only"),
        ("unknown_expression", (source("V1", "boot", "switch", "{VDD}"),), None, "topology_only"),
        ("pulse", (source("V1", "boot", "switch", "PULSE(0 5 0 1n 1n 1u 2u)", "waveform"),), None, "topology_only"),
        ("unknown_suffix", (source("V1", "boot", "switch", "5watts"),), None, "topology_only"),
        ("unbounded_number", (source("V1", "boot", "switch", "1e9999999"),), None, "topology_only"),
        ("ac_only", (source("V1", "boot", "switch", "5", "ac"),), None, "topology_only"),
    ):
        c = replace(base, devices=(*base.devices, *sources))
        result = discover_power_domains(c)
        pair = result.pairs[0]
        check(label + ":voltage", pair.voltage == value)
        check(label + ":authority", pair.authority == authority)
        check(label + ":source_witnesses", bool(pair.voltage_witnesses) == (value is not None))
        check(label + ":no_supply_merge", pair.high == "boot" and pair.low == "switch")
        observations.append({"case": label, "result": result.to_dict()})
    check("contradictory_component_flagged",
          any(x["code"] == "inconsistent_voltage_constraints" for x in observations[8]["result"]["issues"]))
    for label, changed in (
        ("source_model_mapping", replace(source("V", "boot", "switch", "5"), parameters=(Parameter("dc", "5"), Parameter("source_type", "unproved")))),
        ("source_wrapper", replace(source("V", "boot", "switch", "5"), black_box=BlackBox("opaque", "named"))),
        ("duplicate_dc", replace(source("V", "boot", "switch", "5"), parameters=(Parameter("dc", "5"), Parameter("dc", "6")))),
        ("duplicate_source_pin", replace(source("V", "boot", "switch", "5"), connections=(Connection("p", "boot"), Connection("p", "switch")))),
        ("empty_source_net", source("V", "", "switch", "5")),
        ("nonstring_source_net", source("V", 3, "switch", "5")),
    ):
        result = discover_power_domains(replace(base, devices=(*base.devices, changed)))
        check(label, not result.voltages and result.pairs[0].voltage is None)

    for label, changed in (
        ("equal_sources", replace(base.devices[1], connections=mos("N", "nmos", "out", "in", "boot", "nb").connections)),
        ("duplicate_terminal", replace(base.devices[1], connections=(*base.devices[1].connections, Connection("s", "other")))),
        ("extra_isolation_unprofiled", replace(base.devices[1], connections=(*base.devices[1].connections, Connection("iso", "sub")))),
        ("unknown_type", replace(base.devices[1], type="ndmos")),
        ("conflicting_identities", replace(base.devices[1], parameters=(Parameter("model", "a"), Parameter("source_type", "b")))),
        ("positional_wrapper", replace(base.devices[1], black_box=BlackBox("m", "positional"))),
    ):
        result = discover_power_domains(replace(base, devices=(base.devices[0], changed)))
        check(label + ":no_pair", not result.pairs)
        check(label + ":pins_retained", len(result.devices[0].terminals) == len(changed.connections))

    named = replace(base.devices[1], parameters=(Parameter("model", "oriented_dm"),))
    unknown = discover_power_domains(replace(base, devices=(base.devices[0], named)))
    check("mapped_dmos:polarity_fact_preserved", unknown.devices[0].polarity == "n" and bool(unknown.pairs))
    check("mapped_dmos:behavior_unknown", unknown.devices[0].channel_behavior == "unproved" and "unprofiled_model_behavior" in unknown.devices[0].issues)
    profile = DeviceCapabilityProfile("authored_isolated_dm", "oriented_dm", "nmos", "n", "dmos",
        tuple(TerminalRole(p, role) for p, role in (("d", "drain"), ("g", "gate"), ("s", "source"), ("b", "body"), ("iso", "isolation"))),
        "Authored interface/control; not a qualified foundry model", "oriented",
        (VoltageLimit("drain", "source", "0", "20", "Authored limit for preserving metadata only"),))
    isolated = replace(named, connections=(*named.connections, Connection("iso", "sub")))
    result = discover_power_domains(replace(base, devices=(base.devices[0], isolated)), device_profiles=(profile,))
    check("isolated:roles", result.devices[0].net("isolation") == "sub" and result.devices[0].net("body") == "nb")
    check("isolated:directionality", result.devices[0].family == "dmos" and result.devices[0].channel_behavior == "oriented")
    check("isolated:limit_preservation", result.devices[0].voltage_limits == profile.voltage_limits)
    check("isolated:topology_remains_conditional", result.pairs[0].authority == "topology_only")
    raises("dmos:bidirectional_rejected", lambda: replace(profile, channel_behavior="ideal_bidirectional"))
    raises("profile:polarity_conflict", lambda: replace(profile, polarity="p"))
    raises("profile:duplicate_identity", lambda: device_capabilities(base, profiles=(profile, replace(profile, name="second"))))
    raises("profile:duplicate_role", lambda: replace(profile, terminals=(*profile.terminals, TerminalRole("other", "drain"))))
    raises("profile:inverted_voltage_limits", lambda: VoltageLimit("drain", "source", "20", "0", "authored"))
    raises("profile:nonfinite_voltage_limits", lambda: VoltageLimit("drain", "source", "0", "NaN", "authored"))
    duplicate = replace(isolated, parameters=(Parameter("model", "oriented_dm"), Parameter("model", "oriented_dm")))
    check("profile:duplicate_model_parameter", device_capabilities(Circuit("duplicate", (), (duplicate,)), profiles=(profile,))[0].basis == "unresolved_interface")
    for label, profile2 in (("wrong_identity", replace(profile, identity="other")), ("wrong_type", replace(profile, canonical_type="ndmos"))):
        evidence = discover_power_domains(replace(base, devices=(base.devices[0], isolated)), device_profiles=(profile2,))
        check("profile:" + label, evidence.devices[0].basis == "unresolved_interface" and not evidence.pairs)

    # Device capability profiles can describe three-terminal VDMOS and thermal
    # nodes, preserving literal terminals and the omitted-body source-tie convention.
    thermal = Device("M", "vdmos", tuple(Connection(p, n) for p, n in zip(("d", "g", "s", "tj", "tc"), ("d", "g", "s", "tj", "tc"))),
                     (Parameter("model", "power_model"), Parameter("thermal", "true")))
    thermal_profile = DeviceCapabilityProfile("authored_thermal", "power_model", "vdmos", "n", "dmos",
        tuple(TerminalRole(p, r) for p, r in (("d", "drain"), ("g", "gate"), ("s", "source"), ("tj", "thermal_junction"), ("tc", "thermal_case"))),
        "Authored VDMOS interface", "oriented")
    caps = device_capabilities(Circuit("thermal", (), (thermal,)), profiles=(thermal_profile,))
    check("vdmos:implicit_body_preserves_terminals", caps[0].net("body") == "s"
          and caps[0].body_basis == "implicit_source_tie"
          and not any(t.role == "body" for t in caps[0].terminals)
          and caps[0].net("thermal_junction") == "tj")
    check("vdmos:unprofiled_unknown", device_capabilities(Circuit("thermal", (), (thermal,)))[0].polarity == "")

    interface = PowerInterface("CELL", ("a", "y", "h", "l", "pb", "nb", "iso"), (PowerPortPair("h", "l"),),
                               "Authored exact power interface", ("pb",), ("nb",), ("iso",))
    cell = Device("X", "CELL", tuple(Connection(p, n) for p, n in zip(interface.pins, ("in", "out", "boot", "switch", "wellp", "welln", "sub"))))
    c = Circuit("scope", (), (cell,))
    result = discover_power_domains(c, interfaces=(interface,))
    check("interface:exact_pair", [(p.high, p.low, p.authority) for p in result.pairs] == [("boot", "switch", "declared_interface")])
    check("interface:well_roles", result.interfaces[0].high_body_nets == ("wellp",) and result.interfaces[0].isolation_nets == ("sub",))
    check("interface:no_pair_from_bodies", not discover_power_domains(c, interfaces=(replace(interface, channel_pairs=()),)).pairs)
    check("interface:unknown_identity", not discover_power_domains(c, interfaces=(replace(interface, cell="Other"),)).pairs)
    check("interface:missing_pin", not discover_power_domains(replace(c, devices=(replace(cell, connections=cell.connections[:-1]),)), interfaces=(interface,)).pairs)
    check("interface:duplicate_pin", not discover_power_domains(replace(c, devices=(replace(cell, connections=(*cell.connections, cell.connections[-1])),)), interfaces=(interface,)).pairs)
    for label, net in (("empty_net", ""), ("nonstring_net", 3)):
        malformed = replace(cell, connections=tuple(replace(x, net=net) if x.pin == "h" else x for x in cell.connections))
        invalid = discover_power_domains(replace(c, devices=(malformed,)), interfaces=(interface,))
        check("interface:" + label, not invalid.pairs and not invalid.interfaces
              and any(i.code == "power_interface_mismatch" for i in invalid.issues))
    shorted = replace(cell, connections=tuple(replace(x, net="boot") if x.pin == "l" else x for x in cell.connections))
    check("interface:shorted", not discover_power_domains(replace(c, devices=(shorted,)), interfaces=(interface,)).pairs)
    root = Circuit(interface.cell, interface.pins, ())
    check("interface:root_definition", discover_power_domains(root, interfaces=(interface,)).pairs[0].witnesses == ("$scope",))
    check("interface:root_pin_order", not discover_power_domains(replace(root, pins=tuple(reversed(root.pins))), interfaces=(interface,)).pairs)
    raises("interface:duplicate_identity", lambda: discover_power_domains(c, interfaces=(interface, interface)))
    validate_power_evidence(base, r)
    check("scope:valid_digest", True)
    raises("scope:stale_same_name", lambda: validate_power_evidence(replace(base, devices=()), r))
    raises("scope:other_circuit_name", lambda: validate_power_evidence(replace(base, name="other"), r))

    tail = replace(base, pins=(*base.pins, "return"), devices=(base.devices[0],
        mos("N", "nmos", "out", "in", "tail", "nb"), mos("NT", "nmos", "tail", "bias", "return", "nb")))
    result = discover_power_domains(tail)
    extended = [p for p in result.pairs if p.basis == "opposite_polarity_oriented_channel_paths"]
    check("channel_path:tail_return", len(extended) == 1 and (extended[0].high, extended[0].low) == ("boot", "return"))
    check("channel_path:exact_members", {p.devices for p in extended[0].channel_paths} == {("P",), ("N", "NT")})
    check("channel_path:boundary_is_geometry", all(p.endpoint_basis == "declared_boundary" for p in extended[0].channel_paths)
          and extended[0].authority == "topology_only")
    limited = discover_power_domains(tail, max_depth=1)
    check("channel_path:depth_limit", not any(p.basis == "opposite_polarity_oriented_channel_paths" for p in limited.pairs)
          and any(i.code == "incomplete_channel_path_search" for i in limited.issues))
    wrong_tail = replace(tail, devices=(*tail.devices[:-1], replace(tail.devices[-1], type="pmos")))
    check("channel_path:polarity_mismatch", not any(p.basis == "opposite_polarity_oriented_channel_paths" for p in discover_power_domains(wrong_tail).pairs))
    cyclic = replace(tail, devices=(*tail.devices[:-1], mos("NT", "nmos", "tail", "bias", "out", "nb")))
    check("channel_path:no_cycle_as_reference", not any(p.basis == "opposite_polarity_oriented_channel_paths" for p in discover_power_domains(cyclic).pairs))
    parallel = replace(tail, pins=(*tail.pins, "other"), devices=(*tail.devices, mos("NT2", "nmos", "tail", "bias2", "other", "nb")))
    bounded = discover_power_domains(parallel, max_paths=1)
    check("channel_path:count_limit", any(i.code == "incomplete_channel_path_search" for i in bounded.issues))
    raises("channel_path:invalid_bound", lambda: discover_power_domains(tail, max_depth=0))

    # Real verified cells supply reusable pin authority, independently of any
    # recognized gate result in the consuming circuit.
    library = build_sky130_profile(UNIT / "evaluation/fixtures/logic-library")
    for contract in library.contracts:
        authority = power_interface_from_logic_contract(contract)
        check(contract.cell + ":channel_roles", authority.channel_pairs == (PowerPortPair("VPWR", "VGND"),))
        check(contract.cell + ":body_roles", authority.high_body_pins == ("VPB",) and authority.low_body_pins == ("VNB",))
    raises("library:ambiguous_channels", lambda: power_interface_from_logic_contract(replace(library.contracts[0], channel_high_pins=(), channel_low_pins=())))

    # Source-selected witnesses were frozen in prospective.json before first
    # feature execution. Existing corpus rail labels are never passed here.
    source_rows = []
    manifest = json.loads((UNIT / "evaluation/fixtures/bcd/sources.json").read_text())
    for case in manifest["cases"]:
        path = UNIT / case["path"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != case["sha256"]:
            raise ValueError("Pinned source bytes changed")
        circuit, preparation = prepare(path, {"circuit": case["cell"], "spice_format": "eldo"})
        result = discover_power_domains(circuit)
        witnesses = expected["source_witnesses"][case["cell"]]
        for witness in witnesses if isinstance(witnesses, list) else (witnesses,):
            found = [p for p in result.pairs if p.high == witness["high"] and p.low == witness["low"]
                     and p.basis == "opposite_polarity_common_drain_sources"]
            check(case["cell"] + ":source_selected_pair:" + witness["high"], len(found) == 1 and set(witness["common_drain_devices"]) <= set(found[0].witnesses))
        check(case["cell"] + ":no_circular_supply_authority", all(p.authority == "topology_only" for p in result.pairs))
        source_rows.append({"case": case["cell"], "source_sha256": case["sha256"], "preparation": preparation, "evidence": result.to_dict()})
    selected = {"additional/infineon-vcomp-amplifier", "additional/infineon-bandgap", "ldo/sky130_ldo_rl", "regulator/sky130-rl-parent-fixture"}
    for case in cases(UNIT.parent, include_reserve=True):
        if case["id"] not in selected:
            continue
        circuit, preparation = prepare(case["path"], case)
        result = discover_power_domains(circuit)
        check(case["id"] + ":all_terminal_evidence", sum(len(x.terminals) for x in result.devices) == sum(len(d.connections) for d in circuit.devices))
        check(case["id"] + ":literal_source_witnesses", all(set(p.witnesses) <= {d.name for d in circuit.devices} for p in result.pairs))
        if case["id"] == "ldo/sky130_ldo_rl":
            found = [p for p in result.pairs if (p.high, p.low) == ("vdd", "vss")]
            check("RL:full_tail_return_recovered", bool(found) and any(path.devices == ("x1/XM2", "x1/XM5") for p in found for path in p.channel_paths))
        source_rows.append({"case": case["id"], "preparation": preparation, "evidence": result.to_dict()})
        # Net names and occurrence names have no role authority. Compare every
        # structural pair after an arbitrary bijective rename.
        nets = sorted({*circuit.pins, *(x.net for d in circuit.devices for x in d.connections)})
        mapping = {n: "n" + str(i) for i, n in enumerate(nets)}
        renamed = replace(circuit, pins=tuple(mapping[n] for n in circuit.pins), devices=tuple(
            replace(d, name="device_" + d.name, connections=tuple(replace(x, net=mapping[x.net]) for x in d.connections)) for d in circuit.devices))
        rerun = discover_power_domains(renamed)
        signatures = {(mapping[p.high], mapping[p.low], p.basis, p.authority, p.voltage,
                       tuple(sorted("device_" + w for w in p.witnesses)), tuple(sorted(mapping[j] for j in p.junctions))) for p in result.pairs}
        check(case["id"] + ":rename", signatures == {(p.high, p.low, p.basis, p.authority, p.voltage, p.witnesses, p.junctions) for p in rerun.pairs})

    output = {"date": "2026-10-05", "scope": "Literal supply/device evidence; no analog simulation or powered Boolean proof",
              "prospective_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
              "path_prospective_sha256": hashlib.sha256(fixture.with_name("channel-path-prospective.json").read_bytes()).hexdigest(),
              "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in
                 (Path(__file__), UNIT / "src/netlist_decomposition/power_domains.py", UNIT / "src/netlist_decomposition/device_capabilities.py",
                  UNIT / "src/netlist_decomposition/mos_interfaces.py")},
              "summary": {"passed": sum(c["passed"] for c in checks), "total": len(checks), "real_scopes": len(source_rows)},
              "checks": checks, "authored": observations, "real_sources": source_rows}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, default=str) + "\n")
    print(json.dumps(output["summary"]))
    for c in checks:
        if not c["passed"]:
            print("FAIL", c["name"])
    return int(not all(c["passed"] for c in checks))


if __name__ == "__main__":
    raise SystemExit(main())
