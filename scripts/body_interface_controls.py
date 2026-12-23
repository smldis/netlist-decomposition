"""Standalone body/well interface controls; no parser or simulator invocation."""
from __future__ import annotations

import argparse
from dataclasses import asdict, replace
import hashlib
import itertools
import json
from pathlib import Path
import sys
import tempfile

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))
from spice_canonical.canonical_netlist import BlackBox, Circuit, Connection, Device, Parameter
from netlist_decomposition.analysis import analyze_circuit, load_analysis, save_analysis
from netlist_decomposition.device_capabilities import (
    DeviceCapabilityProfile, TerminalRole, device_capabilities,
)
from netlist_decomposition.mos_interfaces import resolve_mos_terminals
from netlist_decomposition.power_domains import discover_power_domains


def device(name="M", kind="nmos", **pins):
    return Device(name, kind, tuple(Connection(p, n) for p, n in pins.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    checks, examples = [], []

    def check(name, result):
        checks.append({"name": name, "passed": bool(result)})

    def raises(name, call):
        try:
            call()
        except ValueError:
            check(name, True)
        else:
            check(name, False)

    # Every subset includes the six-terminal B+PW+NW case. Wells deliberately
    # differ from B and S so accidental role substitution is observable.
    for kind, body, pw, nw in itertools.product(("nmos", "pmos", "mosfet"), (False, True), (False, True), (False, True)):
        pins = {"d": "drain", "g": "gate", "s": "source"}
        pins.update({p: net for p, net, included in (("b", "body", body), ("pw", "pwell", pw), ("nw", "nwell", nw)) if included})
        d = device(kind=kind, **pins)
        original = asdict(d)
        resolved = resolve_mos_terminals(d)
        cap = device_capabilities(Circuit("interface", (), (d,)))[0]
        label = f"{kind}:B{int(body)}:PW{int(pw)}:NW{int(nw)}"
        check(label + ":roles", resolved is not None and resolved.body == ("body" if body else "source")
              and resolved.pwell == ("pwell" if pw else None) and resolved.nwell == ("nwell" if nw else None))
        check(label + ":basis", resolved.body_basis == ("explicit_terminal" if body else "implicit_source_tie"))
        check(label + ":capability", cap.net("body") == resolved.body and cap.effective_body == resolved.body
              and cap.body_basis == resolved.body_basis and cap.net("pwell") == resolved.pwell and cap.net("nwell") == resolved.nwell)
        check(label + ":literal_pins", asdict(d) == original and len(cap.terminals) == len(d.connections)
              and any(t.role == "body" for t in cap.terminals) == body)
        check(label + ":no_channel_authority", cap.channel_behavior == "unproved")
        upper = replace(d, connections=tuple(replace(c, pin=c.pin.upper()) for c in d.connections))
        check(label + ":case", resolve_mos_terminals(upper) == resolved)
        shuffled = replace(d, connections=tuple(reversed(d.connections)))
        check(label + ":pin_order", resolve_mos_terminals(shuffled) == resolved)
        if kind == "nmos":
            examples.append({"literal": original, "resolved": asdict(resolved), "capability": cap.to_dict()})

    base = device(d="d", g="g", s="s")
    for label, invalid in (
        ("missing_d", device(g="g", s="s")),
        ("missing_g", device(d="d", s="s")),
        ("missing_s", device(d="d", g="g")),
        ("empty_B", device(d="d", g="g", s="s", b="")),
        ("nonstring_B", device(d="d", g="g", s="s", b=7)),
        ("empty_PW", device(d="d", g="g", s="s", pw="")),
        ("empty_NW", device(d="d", g="g", s="s", nw="")),
        ("duplicate_B", replace(base, connections=(*base.connections, Connection("b", "b1"), Connection("b", "b2")))),
        ("duplicate_case_B", replace(base, connections=(*base.connections, Connection("b", "b1"), Connection("B", "b2")))),
        ("duplicate_D", replace(base, connections=(*base.connections, Connection("d", "d2")))),
        ("duplicate_PW", replace(base, connections=(*base.connections, Connection("pw", "w1"), Connection("pw", "w2")))),
        ("extra_unknown", replace(base, connections=(*base.connections, Connection("iso", "substrate")))),
        ("positional", replace(base, black_box=BlackBox("wrapped_n", "positional"))),
        ("untyped_wrapper", replace(base, type="wrapped_n")),
        ("vdmos_unprofiled", replace(base, type="vdmos")),
    ):
        check(label + ":not_resolved", resolve_mos_terminals(invalid) is None)
        cap = device_capabilities(Circuit("bad", (), (invalid,)))[0]
        check(label + ":no_body_default", cap.effective_body is None and cap.body_basis is None
              and cap.polarity == "" and len(cap.terminals) == len(invalid.connections))

    named = replace(base, black_box=BlackBox("wrapped_n", "named"), parameters=(Parameter("source_type", "wrapped_n"),))
    check("named_opaque:no_internals", resolve_mos_terminals(named).body == "s")
    explicit = device(d="d", g="g", s="s", b="body", pw="wellp", nw="welln")
    check("explicit_B_wins", resolve_mos_terminals(explicit).as_pins() ==
          {"d": "d", "g": "g", "s": "s", "b": "body", "pw": "wellp", "nw": "welln"})
    # Profiles may use entirely different external pin names, without needing
    # device internals or pretending thermal/isolation nodes are body contacts.
    for body, wells in itertools.product((False, True), (False, True)):
        roles = [("DRAIN", "drain"), ("GATE", "gate"), ("SOURCE", "source")]
        if body:
            roles.append(("BULK", "body"))
        if wells:
            roles.extend((("P_REGION", "pwell"), ("N_REGION", "nwell")))
        roles.extend((("TEMP", "thermal_junction"), ("ISOLATION", "isolation")))
        profile = DeviceCapabilityProfile("power", "wrapped_dm", "power_device", "n", "dmos",
            tuple(TerminalRole(*r) for r in roles), "Authored independent interface contract", "oriented")
        dm = Device("X", "power_device", tuple(Connection(p, r + "_net") for p, r in roles),
                    (Parameter("source_type", "wrapped_dm"),), BlackBox("wrapped_dm", "named"))
        cap = device_capabilities(Circuit("profile", (), (dm,)), profiles=(profile,))[0]
        label = f"DMOS:B{int(body)}:wells{int(wells)}"
        check(label + ":body", cap.net("body") == ("body_net" if body else "source_net")
              and cap.body_basis == ("explicit_terminal" if body else "implicit_source_tie"))
        check(label + ":independent_wells", cap.net("pwell") == ("pwell_net" if wells else None)
              and cap.net("nwell") == ("nwell_net" if wells else None))
        check(label + ":literal_roles", cap.terminals == tuple(type(cap.terminals[0])(p, r, r + "_net") for p, r in roles))
        check(label + ":no_cmos_promotion", cap.channel_behavior == "oriented" and cap.family == "dmos"
              and resolve_mos_terminals(dm) is None)
        raises(label + ":bidirectional_denied", lambda: replace(profile, channel_behavior="ideal_bidirectional"))
        mismatched = replace(dm, connections=dm.connections[:-1])
        check(label + ":profile_exact", device_capabilities(Circuit("bad_profile", (), (mismatched,)), profiles=(profile,))[0].effective_body is None)
        for role in ("body", "pwell", "nwell"):
            present = [t for t in profile.terminals if t.role == role]
            if present:
                raises(label + ":duplicate_" + role,
                       lambda role=role: replace(profile, terminals=(*profile.terminals, TerminalRole("duplicate", role))))

    # The missing body convention changes the endpoint's evidence basis, never
    # the authority of the power observation or the canonical incidence.
    p = device("P", "pmos", d="out", g="in", s="hi", b="hi")
    n = device("N", "nmos", d="out", g="in", s="tail", b="bulk")
    tail = device("T", "nmos", d="tail", g="bias", s="lo", pw="pw", nw="nw")
    c = Circuit("paths", (), (p, n, tail))
    power = discover_power_domains(c)
    extended = [x for x in power.pairs if x.basis == "opposite_polarity_oriented_channel_paths"]
    check("power:implicit_endpoint", len(extended) == 1 and
          any(path.devices == ("N", "T") and path.endpoint_basis == "implicit_source_body_tie" for path in extended[0].channel_paths))
    explicit_power = discover_power_domains(replace(c, devices=(p, n, replace(tail, connections=(*tail.connections, Connection("b", "lo"))))))
    check("power:explicit_endpoint", any(path.devices == ("N", "T") and path.endpoint_basis == "source_body_tie"
          for pair in explicit_power.pairs for path in pair.channel_paths))
    check("power:no_circular_authority", all(pair.authority == "topology_only" for pair in (*power.pairs, *explicit_power.pairs)))
    check("power:no_well_substitution", all(pair.high not in {"pw", "nw"} and pair.low not in {"pw", "nw"} for pair in power.pairs))

    analysis = analyze_circuit(c, tags=(), include_logic=False)
    with tempfile.TemporaryDirectory(prefix="body-interface-") as temporary:
        snapshot = Path(temporary) / "analysis.json"
        save_analysis(analysis, snapshot)
        restored = load_analysis(snapshot)
        check("analysis:roundtrip", restored == analysis)
        saved_tail = next(d for d in restored.power_evidence.devices if d.device == "T")
        check("analysis:body_well_semantics", saved_tail.effective_body == "lo"
              and saved_tail.body_basis == "implicit_source_tie" and saved_tail.net("pwell") == "pw"
              and saved_tail.net("nwell") == "nw")
        check("analysis:no_synthetic_incidence", restored.circuit == c
              and not any(x.pin == "b" for x in restored.circuit.devices[2].connections))
        # Existing snapshots lacking appended fields still decode, retaining
        # their prior evidence rather than silently inventing saved claims.
        old = analysis.to_dict()
        for cap in old["power_evidence"]["devices"]:
            del cap["effective_body"]
            del cap["body_basis"]
        snapshot.write_text(json.dumps(old))
        legacy = load_analysis(snapshot)
        check("analysis:legacy_decode", all(d.effective_body is None and d.body_basis is None for d in legacy.power_evidence.devices)
              and legacy.power_evidence.devices[0].net("body") == "bulk")

    files = (Path(__file__), UNIT / "src/netlist_decomposition/mos_interfaces.py",
             UNIT / "src/netlist_decomposition/device_capabilities.py", UNIT / "src/netlist_decomposition/power_domains.py")
    result = {"date": "2026-10-05", "scope": "User-adopted omitted B=S convention, separate optional PW/NW and literal-incidence preservation",
              "summary": {"passed": sum(x["passed"] for x in checks), "total": len(checks)},
              "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
              "checks": checks, "examples": examples, "power_example": power.to_dict()}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result["summary"]))
    for row in checks:
        if not row["passed"]:
            print("FAIL", row["name"])
    return int(not all(x["passed"] for x in checks))


if __name__ == "__main__":
    raise SystemExit(main())
