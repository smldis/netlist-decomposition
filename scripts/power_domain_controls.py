"""Standalone power-domain counterexamples; no electrical simulation or pytest."""
from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))
from spice_canonical.canonical_netlist import Circuit, Connection, Device
from netlist_decomposition.logic import (
    LogicCellContract, LogicOutput, LogicExportError, recognize_logic,
    export_combinational_verilog, evaluate_logic, verify_logic_cell, channel_supply_nets,
)


def mos(name, kind, drain, gate, source, body):
    return Device(name, kind, tuple(Connection(p, n) for p, n in
                  zip(("d", "g", "s", "b"), (drain, gate, source, body))))


def inverter(prefix, inp, out, high, low):
    return (mos(prefix + "P", "pmos", out, inp, high, high),
            mos(prefix + "N", "nmos", out, inp, low, low))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    checks = []

    def check(name, passed):
        checks.append({"name": name, "passed": bool(passed)})

    for prefix in ("", "renamed_"):
        n = lambda s: prefix + s
        high, low = (n("vl"), n("vh")), (n("gl"), n("gh"))
        for same_high, same_low in ((True, True), (False, True), (True, False), (False, False)):
            dst_hi = high[0] if same_high else high[1]
            dst_lo = low[0] if same_low else low[1]
            devs = (*inverter("L", n("a"), n("x"), high[0], low[0]),
                    *inverter("H", n("x"), n("y"), dst_hi, dst_lo))
            c = Circuit("two_domains", (n("a"), n("y"), *high, *low), devs)
            r = recognize_logic(c, vdd_nets=high, vss_nets=low)
            e = export_combinational_verilog(r)
            case = f"{prefix}{same_high=},{same_low=}"
            shared = same_high and same_low
            check(case + ":local_functions", len(r.gates) == 2)
            check(case + ":coverage", e.complete == shared)
            check(case + ":domain_issue", any(i.code == "unproved_power_domain_crossing" for i in r.unresolved) != shared)
            check(case + ":outputs", set(e.outputs) == ({n("x"), n("y")} if shared else {n("x")}))
            check(case + ":evaluation", (n("y") in evaluate_logic(r, {n("a"): 1})) == shared)
            try:
                export_combinational_verilog(r, require_complete=True)
                rejected = False
            except LogicExportError:
                rejected = True
            check(case + ":strict_export", rejected != shared)

    floating = Circuit("floating", ("a", "y", "boot", "switch"), inverter("F", "a", "y", "boot", "switch"))
    qualified = recognize_logic(floating, vdd_nets=("boot",), vss_nets=("switch",))
    undeclared = recognize_logic(floating, vdd_nets=("vcc",), vss_nets=("0",))
    check("floating_local_function", export_combinational_verilog(qualified).complete)
    check("floating_needs_local_supply_evidence", not undeclared.gates)

    foreign = replace(floating, devices=inverter("F", "foreign", "y", "boot", "switch"))
    r = recognize_logic(foreign, vdd_nets=("foreign", "boot"), vss_nets=("switch",))
    check("foreign_rail_preserves_local_table", len(r.gates) == 1)
    check("foreign_rail_flagged", any(i.code == "foreign_domain_rail_input" for i in r.unresolved))
    try:
        export_combinational_verilog(r)
        check("foreign_rail_not_exported", False)
    except LogicExportError:
        check("foreign_rail_not_exported", True)

    # Parallel PMOS rails with identical controls are a valid global 0/1
    # switch table, but do not prove that two physical high supplies are equal.
    parallel = Circuit("multi_high", ("a", "y"), (*inverter("F", "a", "y", "boot", "switch"),
                       mos("P2", "pmos", "y", "a", "other", "other")))
    r = recognize_logic(parallel, vdd_nets=("boot", "other"), vss_nets=("switch",))
    check("multiple_channel_rails_flagged", any(i.code == "multiple_channel_supply_nets" for i in r.unresolved))
    try:
        export_combinational_verilog(r)
        check("multiple_channel_rails_not_exported", False)
    except LogicExportError:
        check("multiple_channel_rails_not_exported", True)

    # Unknown technology and extra isolation terminals must not disappear.
    for kind, extra in (("ndmos", False), ("nmos", True)):
        devs = list(floating.devices)
        devs[1] = replace(devs[1], type=kind, connections=devs[1].connections + ((Connection("isolation", "substrate"),) if extra else ()))
        r = recognize_logic(replace(floating, devices=tuple(devs)), vdd_nets=("boot",), vss_nets=("switch",))
        check(f"{kind}:{extra}:not_boolean_cmos", not r.gates and "FN" in r.remainder)

    # Exact known-cell functions still need compatible power when composed.
    contract = LogicCellContract("INV", ("a", "y", "h", "l"), ("a",),
                                 (LogicOutput("y", (1, 0)),), ("h",), ("l",), "Authored domain control")
    cell = lambda name, a, y, h, l: Device(name, "INV", tuple(Connection(p, v) for p, v in zip(contract.pins, (a, y, h, l))))
    r = recognize_logic(Circuit("library_crossing", (), (cell("L", "a", "x", "vl", "g"), cell("H", "x", "y", "vh", "g"))),
                        vdd_nets=("vl", "vh"), vss_nets=("g",), library=(contract,))
    check("library_domain_crossing_partial", not export_combinational_verilog(r).complete)

    # A verified cell's body pins are not additional channel supplies. The
    # same transistor bodies must compose identically through hierarchy and
    # after flattening, without using subset/intersection rail guesses.
    separate = Circuit("INV_BODY", ("a", "y", "h", "pb", "l", "nb"), (
        mos("P", "pmos", "y", "a", "h", "pb"), mos("N", "nmos", "y", "a", "l", "nb")))
    verified = verify_logic_cell(separate, inputs=("a",), outputs=("y",),
                                 high_pins=("h", "pb"), low_pins=("l", "nb"), provenance="Authored separate-body inverter")
    check("verified_channel_roles", verified.channel_high_pins == ("h",) and verified.channel_low_pins == ("l",))
    def body_cell(name, a, y, h="h", pb="pb", l="l", nb="nb", kind="INV_BODY"):
        return Device(name, kind, tuple(Connection(p, v) for p, v in zip(separate.pins, (a, y, h, pb, l, nb))))
    def body_static(prefix, a, y, h="h", pb="pb", l="l", nb="nb"):
        return (mos(prefix + "P", "pmos", y, a, h, pb), mos(prefix + "N", "nmos", y, a, l, nb))
    body_rails = {"vdd_nets": ("h", "pb", "h2", "pb2"), "vss_nets": ("l", "nb", "l2", "nb2")}
    variants = (
        ("library_static", (body_cell("A", "a", "x"), *body_static("B", "x", "y"))),
        ("static_library", (*body_static("A", "a", "x"), body_cell("B", "x", "y"))),
        ("different_body_rails", (body_cell("A", "a", "x"), *body_static("B", "x", "y", pb="pb2", nb="nb2"))),
    )
    for label, devices in variants:
        r = recognize_logic(Circuit(label, (), devices), **body_rails, library=(verified,), definitions=(separate,))
        e = export_combinational_verilog(r)
        check(label + ":complete", e.complete)
        check(label + ":same_channel_pair", all(channel_supply_nets(g) == (frozenset({"h"}), frozenset({"l"})) for g in r.gates))
        check(label + ":truth", all(evaluate_logic(r, {"a": bit})["y"] == bit for bit in (0, 1)))
    for label, h, pb, l, nb in (("overlapping_high_body", "h2", "h", "l", "nb"),
                                ("overlapping_low_body", "h", "pb", "l2", "l")):
        r = recognize_logic(Circuit(label, (), (*body_static("A", "a", "x"), body_cell("B", "x", "y", h, pb, l, nb))),
                            **body_rails, library=(verified,), definitions=(separate,))
        check(label + ":blocked", not export_combinational_verilog(r).complete
              and any(i.code == "unproved_power_domain_crossing" for i in r.unresolved))
    forged = replace(verified, channel_high_pins=("pb",))
    r = recognize_logic(Circuit("forged_roles", (), (body_cell("X", "a", "y"),)), **body_rails,
                        library=(forged,), definitions=(separate,))
    check("forged_roles_rejected", not r.gates and any(i.code == "definition_channel_roles_mismatch" for i in r.unresolved))
    legacy = replace(verified, channel_high_pins=(), channel_low_pins=())
    r = recognize_logic(Circuit("legacy_roles", (), (body_cell("A", "a", "x"), *body_static("B", "x", "y"))),
                        **body_rails, library=(legacy,), definitions=(separate,))
    check("legacy_roles_rederived", export_combinational_verilog(r).complete)
    parent = Circuit("NESTED_BODY", separate.pins, (body_cell("X", "a", "y"),))
    nested = verify_logic_cell(parent, inputs=("a",), outputs=("y",), high_pins=("h", "pb"), low_pins=("l", "nb"),
                              provenance="Authored nested channel-role propagation", library=(verified,), definitions=(separate,))
    check("nested_roles_derived", nested.channel_high_pins == ("h",) and nested.channel_low_pins == ("l",))
    r = recognize_logic(Circuit("nested_chain", (), (body_cell("A", "a", "x", kind="NESTED_BODY"), *body_static("B", "x", "y"))),
                        **body_rails, library=(verified, nested), definitions=(separate, parent))
    check("nested_roles_compose", export_combinational_verilog(r).complete)
    unknown = replace(verified, definition_sha256="", channel_high_pins=(), channel_low_pins=())
    r = recognize_logic(Circuit("unknown_roles", (), (body_cell("A", "a", "x"), *body_static("B", "x", "y"))),
                        **body_rails, library=(unknown,))
    check("unknown_multirail_roles_blocked", not export_combinational_verilog(r).complete)
    multiple = replace(unknown, channel_high_pins=("h", "pb"), channel_low_pins=("l", "nb"))
    r = recognize_logic(Circuit("same_aggregate_unknown_ports", (), (body_cell("A", "a", "x"), body_cell("B", "x", "y"))),
                        **body_rails, library=(multiple,))
    check("same_multidomain_sets_not_transfer_proof", not export_combinational_verilog(r).complete)
    r = recognize_logic(Circuit("body_rail_constant", (), (body_cell("A", "pb", "y"),)), **body_rails,
                        library=(verified,), definitions=(separate,))
    check("body_rail_not_channel_constant", any(i.code == "foreign_domain_rail_input" for i in r.unresolved))
    result = {"scope": "Authored structural and binary-domain controls; no electrical equivalence", "checks": checks,
              "summary": {"passed": sum(c["passed"] for c in checks), "total": len(checks)},
              "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in (Path(__file__), UNIT / "src/netlist_decomposition/logic.py")}}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(result["summary"])
    return int(not all(c["passed"] for c in checks))


if __name__ == "__main__":
    raise SystemExit(main())
