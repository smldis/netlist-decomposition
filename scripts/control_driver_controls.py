"""Standalone lane C profile/driver/clamp controls and real boundary inventory.

No pytest or electrical simulation. Expected authored tables were frozen in
fixtures/control-drivers/expectations.json before this feature's recognition.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, replace
import hashlib
from itertools import product
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))

from spice_canonical.canonical_netlist import BlackBox, Circuit, Connection, Device, Parameter, from_text
from netlist_decomposition.library_profiles import build_sky130_profile, load_library_profile
from netlist_decomposition.control_drivers import (
    ChannelModel, bind_control_logic, conditional_rail_clamps, explain_control_driver,
    logic_prerequisite_audit,
)
from netlist_decomposition.logic import LogicCellContract, LogicOutput, export_combinational_verilog
from recognition_corpus import prepare


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")


def change(circuit, name, **pins):
    return replace(circuit, devices=tuple(replace(device, connections=tuple(
        replace(pin, net=pins.get(pin.pin, pin.net)) for pin in device.connections))
        if device.name == name else device for device in circuit.devices))


def run(output):
    output.mkdir(parents=True, exist_ok=True)
    fixture = UNIT / "evaluation/fixtures/control-drivers/mirror_clamp.spice"
    expected_path = fixture.with_name("expectations.json")
    expected = json.loads(expected_path.read_text())
    if digest(fixture) != expected["fixture_sha256"]:
        raise ValueError("Authored source changed after expectations were frozen")
    checks = []

    def check(name, passed):
        checks.append({"name": name, "passed": bool(passed)})

    def rejects(name, action):
        try:
            action()
        except (ValueError, TypeError, KeyError):
            check(name, True)
        else:
            check(name, False)

    profile = build_sky130_profile(UNIT / "evaluation/fixtures/logic-library")
    profile.save(output / "sky130-profile.json")
    loaded = load_library_profile(output / "sky130-profile.json")
    check("profile/portable_verified_roundtrip", loaded == profile)
    for contract in profile.contracts:
        check("profile/frozen_table/" + contract.cell,
              list(contract.outputs[0].table) == expected["skywater_expected"][contract.cell])
        check("profile/definition_bound/" + contract.cell, bool(contract.definition_sha256))
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "bad.json"
        data = profile.to_dict()
        data["contracts"][0]["outputs"][0]["table"] = [0, 1]
        save(path, data)
        rejects("profile/modified_table_rejected", lambda: load_library_profile(path))
        data = profile.to_dict()
        data["definitions"][0]["devices"][0]["connections"][1]["net"] = "OTHER"
        save(path, data)
        rejects("profile/modified_definition_rejected", lambda: load_library_profile(path))
        data = profile.to_dict()
        data["contracts"][0]["channel_high_pins"] = ["VPB"]
        save(path, data)
        rejects("profile/modified_channel_roles_rejected", lambda: load_library_profile(path))

    models = {"authored_nmos": "nmos", "authored_pmos": "pmos"}
    authority = tuple(ChannelModel(name, kind, "Authored ideal CMOS fixture; no physical model qualification")
                      for name, kind in models.items())
    parsed = from_text(fixture.read_text(), spice_format="eldo")
    circuit = parsed.subcircuits[0]
    # Canonical's device_type_map maps cell identities; primitive M model
    # authority is separately explicit, as in the existing corpus adapter.
    circuit = replace(circuit, devices=tuple(replace(device, type=models[next(
        parameter.value for parameter in device.parameters if parameter.name == "model")])
        if device.type == "mosfet" else device for device in circuit.devices))

    def bind(c, **kwargs):
        return bind_control_logic(c, library=loaded.contracts, definitions=loaded.definitions,
                                  vdd_nets=("VPWR", "VPB"), vss_nets=("VGND", "VNB"), **kwargs)

    view = bind(circuit)
    driver = explain_control_driver(view, "drive")
    result = conditional_rail_clamps(view, channel_models=authority)
    save(output / "authored-circuit.json", asdict(circuit))
    save(output / "authored-recognition.json", view.result.to_dict())
    save(output / "authored-driver.json", driver.to_dict())
    save(output / "authored-clamps.json", result.to_dict())
    check("fixture/complete_driver", driver.status == "proved_from_binary_ports")
    check("fixture/exact_inputs", driver.inputs == tuple(expected["expected_driver"]["inputs"]))
    check("fixture/exact_table", list(driver.table) == expected["expected_driver"]["table"])
    check("fixture/transitive_members", {name for gate in driver.gates for name in gate.members}
          == set(expected["expected_driver"]["members"]))
    check("fixture/verified_cell_provenance", all(gate.basis == "verified_definition" and gate.provenance and
          any(item.startswith("definition_sha256=") for item in gate.evidence) for gate in driver.gates))
    check("fixture/exact_clamp_count", len(result.clamps) == 1)
    clamp = result.clamps[0]
    check("fixture/clamp_endpoints", (clamp.device, clamp.node, clamp.rail, clamp.gate)
          == ("MC", "bias", "VGND", "drive"))
    check("fixture/preserve_all_attachments", [(item.device, item.terminal) for item in clamp.attachments]
          == [tuple(item) for item in expected["expected_clamp"]["attached_terminals"]])
    check("fixture/preserve_opposing_channel", clamp.opposing_rail_attachments == ("MPOS",))
    check("fixture/diode_and_gate_witnesses", clamp.diode_references == ("MREF",) and clamp.gate_loads == ("MREF", "MOUT"))
    check("fixture/no_shutdown_claim", clamp.claim == "conditional_channel_connection_only" and len(clamp.unresolved) == 2)
    for i, (a, b) in enumerate(product((0, 1), repeat=2)):
        # Independent two-gate function from upstream NAND and INV truth: not(not(a and b)).
        actual = 1 - (1 - (a & b))
        check(f"fixture/exhaustive/{a}{b}", driver.table[i] == clamp.active_table[i] == actual)
    check("fixture/partial_hdl", not export_combinational_verilog(view.result).complete)
    check("query/foreign_scope_not_joined", explain_control_driver(view, "other/drive").status == "unresolved")
    check("query/bound_is_explicit", explain_control_driver(view, "drive", max_inputs=1).status == "input_bound")
    rejects("query/stale_result", lambda: bind_control_logic(change(circuit, "MC", g="OTHER"), view.result,
        library=loaded.contracts, definitions=loaded.definitions))
    rejects("query/stale_bound_view", lambda: explain_control_driver(replace(view, circuit=change(circuit, "MC", g="OTHER")), "drive"))
    rejects("query/tampered_result", lambda: explain_control_driver(replace(view,
        result=replace(view.result, gates=view.result.gates[:1])), "drive"))
    check("query/rebind_matches", bind_control_logic(circuit, view.result, library=loaded.contracts,
        definitions=loaded.definitions) == view)
    with patch("netlist_decomposition.control_drivers.recognize_logic", side_effect=AssertionError("Query reran recognition")):
        check("query/no_recognition_rerun", explain_control_driver(view, "drive") == driver and
              conditional_rail_clamps(view, channel_models=authority) == result)
        logic_prerequisite_audit(view)
    check("clamp/model_authority_required", not conditional_rail_clamps(view).clamps)
    check("clamp/wrong_model_kind", not conditional_rail_clamps(view,
        channel_models=(ChannelModel("authored_nmos", "pmos", "Deliberate mismatch"),)).clamps)
    rejects("clamp/duplicate_authority", lambda: conditional_rail_clamps(view, channel_models=authority + authority))

    variants = {
        "wrong_body": change(circuit, "MC", b="VPB"),
        "unproved_body": change(circuit, "MC", b="floating_well"),
        "wrong_rail": change(circuit, "MC", s="VPWR"),
        "nonrail_source": change(circuit, "MC", s="analog_source"),
        "unknown_control": change(circuit, "MC", g="unknown_control"),
        "reversed_channel": change(circuit, "MC", d="VGND", s="bias"),
        "diode_clamp": change(circuit, "MC", g="bias"),
        "undeclared_boundary": replace(circuit, pins=tuple(pin for pin in circuit.pins if pin != "A")),
        "empty_body": change(circuit, "MC", b=""),
        "duplicate_terminal": replace(circuit, devices=tuple(replace(device, connections=device.connections +
            (Connection("b", "VNB"),)) if device.name == "MC" else device for device in circuit.devices)),
        "unknown_model": replace(circuit, devices=tuple(replace(device, parameters=(Parameter("model", "unapproved_dmos"),))
            if device.name == "MC" else device for device in circuit.devices)),
        "mapped_dmos_source_type": replace(circuit, devices=tuple(replace(device, parameters=(Parameter("source_type", "unapproved_dmos"),))
            if device.name == "MC" else device for device in circuit.devices)),
        "unknown_input_attachment": replace(circuit, devices=circuit.devices +
            (Device("opaque", "unknown", (Connection("unknown_pin", "A"),), black_box=BlackBox("opaque", "named")),)),
        "opposing_gate_driver": replace(circuit, devices=circuit.devices +
            (Device("Rextra", "resistor", (Connection("p", "drive"), Connection("n", "VPWR"))),)),
        "logic_cycle": change(circuit, "Xnand", **{"@1": "drive"}),
    }
    for name, changed in variants.items():
        outcome = conditional_rail_clamps(bind(changed), channel_models=authority)
        check("counterexample/" + name, not any(item.device == "MC" for item in outcome.clamps))
    bodyless = replace(circuit, devices=tuple(replace(device, connections=tuple(
        pin for pin in device.connections if pin.pin != "b")) if device.name == "MC" else device for device in circuit.devices))
    bodyless_clamps = conditional_rail_clamps(bind(bodyless), channel_models=authority)
    check("positive/missing_body_source_tie", len(bodyless_clamps.clamps) == 1
          and bodyless_clamps.clamps[0].body == "VGND"
          and any("implicit_source_tie" in item for item in bodyless_clamps.clamps[0].assumptions))
    # Other-domain clamp cannot borrow a valid low-domain gate's binary proof.
    other = change(circuit, "MC", s="OTHER_RETURN", b="OTHER_WELL")
    other_view = bind_control_logic(other, library=loaded.contracts, definitions=loaded.definitions,
        vdd_nets=("VPWR", "VPB", "OTHER_HIGH"), vss_nets=("VGND", "VNB", "OTHER_RETURN", "OTHER_WELL"))
    other_clamps = conditional_rail_clamps(other_view, channel_models=authority)
    check("counterexample/foreign_clamp_domain", not other_clamps.clamps and
          any(issue.code == "clamp_domain_or_body_mismatch" for issue in other_clamps.issues))
    # A positive PMOS clamp has the complementary condition and matching well.
    positive_p = change(circuit, "MC", s="VPWR", b="VPB")
    positive_p = replace(positive_p, devices=tuple(replace(device, type="pmos", parameters=(Parameter("model", "authored_pmos"),))
        if device.name == "MC" else device for device in positive_p.devices))
    p_result = conditional_rail_clamps(bind(positive_p), channel_models=authority)
    check("positive/pmos_clamp", len(p_result.clamps) == 1 and p_result.clamps[0].active_table == (1, 1, 1, 0))

    # Rename all represented nets/devices while keeping library identities and
    # positional formal identities. No function/role may derive from names.
    net_map = {name: f"net_{index}" for index, name in enumerate(dict.fromkeys(
        (*circuit.pins, *(pin.net for device in circuit.devices for pin in device.connections))))}
    names = {device.name: f"occ_{i}" for i, device in enumerate(circuit.devices)}
    renamed = replace(circuit, pins=tuple(net_map[pin] for pin in circuit.pins), devices=tuple(
        replace(device, name=names[device.name], connections=tuple(replace(pin, net=net_map[pin.net])
            for pin in device.connections)) for device in circuit.devices))
    renamed_view = bind_control_logic(renamed, library=loaded.contracts, definitions=loaded.definitions,
        vdd_nets=tuple(net_map[n] for n in ("VPWR", "VPB")), vss_nets=tuple(net_map[n] for n in ("VGND", "VNB")))
    renamed_driver = explain_control_driver(renamed_view, net_map["drive"])
    renamed_clamps = conditional_rail_clamps(renamed_view, channel_models=authority)
    check("invariance/driver_table", renamed_driver.table == driver.table)
    check("invariance/clamp_endpoints", len(renamed_clamps.clamps) == 1 and renamed_clamps.clamps[0].device == names["MC"]
          and renamed_clamps.clamps[0].node == net_map["bias"] and renamed_clamps.clamps[0].rail == net_map["VGND"])

    # Mix verified hierarchy and explicit static CMOS with separate well pins.
    primitive_inv = tuple(Device(name, kind, tuple(Connection(pin, net) for pin, net in zip(
        ("d", "g", "s", "b"), ("drive", "q", source, body))), (Parameter("model", model),))
        for name, kind, source, body, model in (
            ("PINV", "pmos", "VPWR", "VPB", "authored_pmos"),
            ("NINV", "nmos", "VGND", "VNB", "authored_nmos")))
    mixed = replace(circuit, devices=tuple(device for device in circuit.devices if device.name != "Xinv") + primitive_inv)
    mixed_view = bind(mixed)
    mixed_clamps = conditional_rail_clamps(mixed_view, channel_models=authority)
    check("positive/library_to_static_same_channel_domain", len(mixed_clamps.clamps) == 1 and
          mixed_clamps.clamps[0].active_table == (0, 0, 0, 1))
    unknown_driver = replace(mixed, devices=tuple(replace(device,
        parameters=(Parameter("source_type", "unapproved_dmos"),)) if device.name == "NINV" else device
        for device in mixed.devices))
    unknown_driver_clamps = conditional_rail_clamps(bind(unknown_driver), channel_models=authority)
    check("counterexample/unapproved_static_driver_model", not unknown_driver_clamps.clamps and
          any(issue.code == "unapproved_driver_channel_model" for issue in unknown_driver_clamps.issues))

    # Binary prerequisites remain even when truth support disappears. These
    # contracts are explicit authored Boolean authority, not source name guesses.
    def cancelled(table, first="cut", second="cut", pins=()):
        contract = LogicCellContract("binary_cell", ("A", "B", "Y", "H", "L"), ("A", "B"),
            (LogicOutput("Y", table),), ("H",), ("L",), "Authored binary-only contract")
        cell = Device("XC", "binary_cell", tuple(Connection(pin, net) for pin, net in zip(
            contract.pins, (first, second, "enable", "hi", "lo"))), black_box=BlackBox("binary_cell", "named"))
        switch = Device("NC", "nmos", tuple(Connection(pin, net) for pin, net in zip(
            ("d", "g", "s", "b"), ("node", "enable", "lo", "lo"))))
        test = Circuit("binary_prerequisites", tuple(pins), (cell, switch))
        bound = bind_control_logic(test, library=(contract,), vdd_nets=("hi",), vss_nets=("lo",))
        return explain_control_driver(bound, "enable"), conditional_rail_clamps(bound)

    for name, table, first, second, pins in (
        ("xor_cut_cancels", (0, 1, 1, 0), "cut", "cut", ()),
        ("xnor_cut_cancels", (1, 0, 0, 1), "cut", "cut", ()),
        ("inessential_physical_input", (0, 0, 1, 1), "A", "cut", ("A",)),
        ("constant_feedback", (1, 1, 1, 0), "enable", "lo", ()),
    ):
        driver_case, clamps_case = cancelled(table, first, second, pins)
        check("binary_prerequisite/" + name, driver_case.status == "boundary_function" and bool(driver_case.boundaries)
              and not clamps_case.clamps)
    driver_case, clamps_case = cancelled((1, 0, 0, 1), pins=("cut",))
    check("binary_prerequisite/proved_port_constant", driver_case.status == "proved_from_binary_ports"
          and driver_case.inputs == () and driver_case.table == (1,) and len(clamps_case.clamps) == 1)

    # A declared well pin is not thereby an actual channel supply terminal.
    well_source = conditional_rail_clamps(bind(change(circuit, "MC", s="VNB")), channel_models=authority)
    check("counterexample/body_pin_as_channel_supply", not well_source.clamps)

    # Existing four-cell authored chain was already independently compared to
    # upstream HDL. Here its saved source tests reusable profile composition.
    chain_path = UNIT / "evaluation/runs/2026-10-04-parallel/logic-library/composed-library-chain/input.spice"
    chain = from_text(chain_path.read_text(), spice_format="eldo").subcircuits[0]
    chain_view = bind(chain)
    chain_driver = explain_control_driver(chain_view, "Y")
    check("existing_chain/four_cell_provenance", len(chain_driver.gates) == 4 and
          all(gate.basis == "verified_definition" for gate in chain_driver.gates))
    check("existing_chain/binary_ports", chain_driver.status == "proved_from_binary_ports" and
          chain_driver.inputs == ("A", "B", "C"))
    for index, (a, b, c) in enumerate(product((0, 1), repeat=3)):
        check(f"existing_chain/vector_{index}", chain_driver.table[index] == int(not ((a and b) or c)))
    save(output / "existing-chain-driver.json", chain_driver.to_dict())

    # Real existing sources are boundary evidence, with no new well aliases.
    records = []
    cases = json.loads((UNIT / "evaluation/additional-cases.json").read_text())["cases"]
    cases += json.loads((UNIT / "evaluation/parallel-cases.json").read_text())["cases"]
    for case in cases:
        if not (case["id"].startswith("additional/infineon-") or case["id"] == "parallel/current_starved_ring_vco"):
            continue
        prepared, evidence = prepare(UNIT / case["path"], case)
        current = bind_control_logic(prepared, vdd_nets=case["vdd_nets"], vss_nets=case["vss_nets"])
        audit = logic_prerequisite_audit(current)
        record = {"id": case["id"], "circuit_sha256": current.circuit_sha256,
                  "source_sha256": evidence["input_sha256"], "logic_gates": len(current.result.gates),
                  "audit": [asdict(issue) for issue in audit], "remainder": list(current.result.remainder)}
        if "infineon" in case["id"]:
            check(case["id"] + "/retain_zero_logic", not current.result.gates)
            check(case["id"] + "/retain_body_abstentions", any(issue.code == "unproved_body_supply" for issue in audit))
            check(case["id"] + "/retain_opaque_interface", any(issue.code == "opaque_or_missing_interface" for issue in audit))
            check(case["id"] + "/no_clamp_proof", not conditional_rail_clamps(current).clamps)
        else:
            check(case["id"] + "/two_local_buffers", len(current.result.gates) == 2)
            exported = export_combinational_verilog(current.result)
            check(case["id"] + "/ring_excluded", not exported.complete and bool(exported.remainder))
            drivers = [explain_control_driver(current, out.pin) for gate in current.result.gates for out in gate.outputs]
            check(case["id"] + "/cut_boundary_function", all(driver.status == "boundary_function" for driver in drivers))
            record["drivers"] = [driver.to_dict() for driver in drivers]
            record["export"] = exported.to_dict()
        records.append(record)
    save(output / "real-boundaries.json", records)
    sources = [Path(__file__), expected_path, fixture, chain_path, UNIT / "src/netlist_decomposition/control_drivers.py",
               UNIT / "src/netlist_decomposition/library_profiles.py", UNIT / "src/netlist_decomposition/logic.py"]
    final = {"scope": "Frozen authored Boolean/control outcomes and real source boundary inventory; no electrical simulation",
             "checks": checks, "passed": sum(row["passed"] for row in checks), "total": len(checks),
             "source_sha256": {str(path.relative_to(UNIT)): digest(path) for path in sources}}
    save(output / "evidence.json", final)
    return final


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    evidence = run(args.output)
    print(f"{evidence['passed']}/{evidence['total']} checks pass")
    for check in evidence["checks"]:
        if not check["passed"]:
            print("FAIL", check["name"])
    raise SystemExit(evidence["passed"] != evidence["total"])
