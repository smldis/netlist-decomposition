"""Standalone exact TOML-interface controls and real opaque-passive observations."""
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
from spice_canonical.canonical_netlist import BlackBox, Circuit, Connection, Device, Parameter, from_file
from netlist_decomposition import decompose
from netlist_decomposition.analysis import _restore, analyze_circuit, load_analysis, save_analysis
from netlist_decomposition.device_capabilities import VoltageLimit, device_capabilities
from netlist_decomposition.mos_interfaces import resolve_mos_terminals
from netlist_decomposition.technology import DeviceContract, TechnologyRegistry, TechnologyResolution, load_technology, resolve_technology
from recognition_corpus import cases, prepare


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    checks, observations = [], []
    def check(name, value):
        checks.append({"name": name, "passed": bool(value)})
    def raises(name, call):
        try:
            call()
        except ValueError:
            check(name, True)
        else:
            check(name, False)

    def wrapped(contract, positional=False, name="X"):
        return Device(name, contract.identity,
            tuple(Connection(f"@{i+1}" if positional else p, r + "_net") for i, (p, r) in enumerate(zip(contract.pins, contract.roles))),
            (), BlackBox(contract.identity, "positional" if positional else "named"))

    # Every supported wrapped family accepts every subset of these independent
    # ancillary regions. The functional core never uses them as channel ends.
    families = (
        ("mos", ("D", "G", "S"), ("drain", "gate", "source"), "n", "cmos"),
        ("bjt", ("C", "B", "E"), ("collector", "base", "emitter"), "npn", ""),
        ("resistor", ("P", "N"), ("positive", "negative"), "", ""),
        ("capacitor", ("P", "N"), ("positive", "negative"), "", ""),
        ("inductor", ("P", "N"), ("positive", "negative"), "", ""),
        ("diode", ("A", "K"), ("anode", "cathode"), "", ""),
    )
    for kind, core_pins, core_roles, polarity, family in families:
        for bits in itertools.product((False, True), repeat=3):
            extra = tuple((p, r) for p, r, selected in zip(("PW", "NW", "SUB"), ("pwell", "nwell", "substrate"), bits) if selected)
            contract = DeviceContract("wrapped_" + kind, "case", kind, core_pins + tuple(p for p, r in extra),
                core_roles + tuple(r for p, r in extra), "Authored exact-role control", polarity, family)
            registry = TechnologyRegistry("authored", (contract,))
            for positional in (False, True):
                original = Circuit("opaque", (), (wrapped(contract, positional),))
                result = resolve_technology(original, registry)
                label = f"{kind}:{bits}:{positional}"
                check(label + ":bound", not result.issues and len(result.bindings) == 1)
                check(label + ":literal", result.literal_circuit == original and len(result.bindings[0].terminals) == len(contract.pins))
                check(label + ":core", all(p.net not in {"pwell_net", "nwell_net", "substrate_net"}
                      for p in result.functional_circuit.devices[0].connections if p.pin not in {"pw", "nw"}))
                check(label + ":ancillary", tuple(x.role for x in result.bindings[0].ancillary) == tuple(r for p, r in extra))
                check(label + ":roundtrip", _restore(TechnologyResolution, json.loads(json.dumps(result.to_dict()))) == result)
                if kind == "mos":
                    cap = device_capabilities(result.functional_circuit, profiles=result.capability_profiles)[0]
                    check(label + ":body_default", cap.net("body") == "source_net" and cap.body_basis == "implicit_source_tie")
                    check(label + ":well_presence", resolve_mos_terminals(result.functional_circuit.devices[0]).pwell == ("pwell_net" if bits[0] else None))

    registry = load_technology(UNIT / "examples/technology/authored-mixed.toml")
    original = Circuit("mixed", (), tuple(wrapped(c, True, "X" + str(i)) for i, c in enumerate(registry.contracts)))
    result = resolve_technology(original, registry)
    check("TOML:all_variants", len(result.bindings) == len(registry.contracts) and not result.issues)
    full = next(b for b in result.bindings if b.variant == "independent_body_wells")
    check("TOML:independent_B_PW_NW", full.effective_body == "body_net"
          and {t.role: t.net for t in full.terminals}["pwell"] == "pwell_net"
          and {t.role: t.net for t in full.terminals}["nwell"] == "nwell_net")
    caps = device_capabilities(result.functional_circuit, profiles=result.capability_profiles)
    power = next(c for c in caps if c.canonical_type == "vdmos")
    check("TOML:DMOS_preserved", power.polarity == "n" and power.family == "dmos" and power.channel_behavior == "oriented"
          and power.net("body") == "source_net" and power.net("thermal_case") == "thermal_case_net")
    bound_power = next(b for b in result.bindings if b.functional_type == "vdmos")
    check("TOML:voltage_limits", len(bound_power.voltage_limits) == 2 and len(power.voltage_limits) == 1
          and bound_power.voltage_limits[1].negative_role == "substrate" and power.voltage_limits[0].maximum == "20")
    check("TOML:ancillary_marker", any(p.name == "technology_ancillary_roles" and p.value == "substrate"
          for d in result.functional_circuit.devices for p in d.parameters))
    raises("external_signatures:variant_required", lambda: registry.external_subcircuits())
    check("external_signatures:explicit_variant", registry.external_subcircuits({"core_n": "three_terminal"})["core_n"] == ("D", "G", "S"))
    observations.append({"case": "authored_mixed", "resolution": result.to_dict()})

    base = registry.contracts[0]
    single = TechnologyRegistry("single", (base,))
    d = wrapped(base)
    for label, malformed in (
        ("missing_pin", replace(d, connections=d.connections[:-1])),
        ("unknown_extra", replace(d, connections=(*d.connections, Connection("SECRET", "other")))),
        ("duplicate_pin", replace(d, connections=(*d.connections, d.connections[0]))),
        ("empty_pin", replace(d, connections=(Connection("D", ""), *d.connections[1:]))),
        ("identity_conflict", replace(d, parameters=(Parameter("model", "different"),))),
        ("identity_duplicate", replace(d, parameters=(Parameter("model", base.identity), Parameter("model", base.identity)))),
        ("wrong_native_polarity", replace(d, type="pmos")),
        ("VDMOS_cannot_be_CMOS", replace(d, type="vdmos")),
        ("BJT_cannot_be_MOS", replace(d, type="bjt")),
        ("metadata_collision", replace(d, parameters=(Parameter("technology_contract", "forged"),))),
    ):
        circuit = Circuit("bad", (), (malformed,))
        bad = resolve_technology(circuit, single)
        check(label, bool(bad.issues) and not bad.bindings and bad.functional_circuit == circuit)
    with_body = replace(base, variant="body", pins=(*base.pins, "B"), roles=(*base.roles, "body"))
    missing_body = wrapped(with_body)
    missing_body = replace(missing_body, connections=(*missing_body.connections[:-1], Connection("B", "")))
    check("malformed_explicit_B_never_defaults", not resolve_technology(Circuit("bad_body", (), (missing_body,)), TechnologyRegistry("b", (with_body,))).bindings)
    raises("contract:duplicate_role", lambda: replace(base, roles=("drain", "gate", "drain")))
    raises("contract:missing_source", lambda: replace(base, roles=("drain", "gate", "substrate")))
    raises("contract:DMOS_ideal", lambda: replace(base, family="dmos", channel_behavior="ideal_bidirectional"))
    raises("registry:duplicate_identity_variant", lambda: TechnologyRegistry("bad", (base, base)))
    raises("registry:duplicate_named_signature", lambda: TechnologyRegistry("bad", (base, replace(base, variant="other"))))
    renamed_signature = replace(base, variant="alternate", pins=("DD", "GG", "SS"))
    ambiguous = TechnologyRegistry("ambiguous", (base, renamed_signature))
    positional = Circuit("positional", (), (wrapped(base, True),))
    check("positional:ambiguous_arity", resolve_technology(positional, ambiguous).issues[0].code == "ambiguous_interface")
    check("positional:explicit_variant", len(resolve_technology(positional, ambiguous, variants={"X": "alternate"}).bindings) == 1)
    raises("variant:unknown_occurrence", lambda: resolve_technology(positional, ambiguous, variants={"absent": "alternate"}))
    multi = replace(base, variant="many_regions", pins=(*base.pins, "PW1", "PW2", "SUB1", "SUB2", "ISO1", "ISO2"),
                    roles=(*base.roles, "pwell", "pwell", "substrate", "substrate", "isolation", "isolation"))
    multi_device = wrapped(multi)
    multi_device = replace(multi_device, connections=tuple(replace(c, net=c.pin + "_net") for c in multi_device.connections))
    multi_resolution = resolve_technology(Circuit("many_regions", (), (multi_device,)), TechnologyRegistry("regions", (multi,)))
    check("repeated_regions:physical_retained", len(multi_resolution.bindings[0].ancillary) == 6
          and len({x.net for x in multi_resolution.bindings[0].ancillary}) == 6)
    check("repeated_regions:core_remains_available", resolve_mos_terminals(multi_resolution.functional_circuit.devices[0]) is not None
          and tuple(c.pin for c in multi_resolution.functional_circuit.devices[0].connections) == ("d", "g", "s"))
    check("repeated_regions:qualification_marker", any(p.name == "technology_ancillary_roles" and p.value == "isolation,pwell,substrate"
          for p in multi_resolution.functional_circuit.devices[0].parameters))
    substrate_variant = replace(base, variant="with_substrate", pins=(*base.pins, "SUB"), roles=(*base.roles, "substrate"))
    same_core = TechnologyRegistry("same_core", (base, substrate_variant))
    same_core_resolution = resolve_technology(Circuit("same_core", (), (wrapped(base, name="X1"), wrapped(substrate_variant, name="X2"))), same_core)
    check("equivalent_projected_profiles:coalesced", len(same_core_resolution.capability_profiles) == 1
          and len(device_capabilities(same_core_resolution.functional_circuit, profiles=same_core_resolution.capability_profiles)) == 2)
    body_limit = replace(base, voltage_limits=(VoltageLimit("body", "source", "0", "0", "Authored effective-body convention"),))
    body_resolution = resolve_technology(Circuit("body_limit", (), (wrapped(body_limit),)), TechnologyRegistry("limit", (body_limit,)))
    body_capability = device_capabilities(body_resolution.functional_circuit, profiles=body_resolution.capability_profiles)[0]
    check("effective_body:voltage_limit", body_capability.net("body") == body_capability.net("source")
          and body_capability.voltage_limits == body_limit.voltage_limits and body_capability.body_basis == "implicit_source_tie")
    with tempfile.TemporaryDirectory(prefix="technology-schema-") as temporary:
        path = Path(temporary) / "bad.toml"
        for label, text in (
            ("unknown_field", 'schema_version=1\nname="bad"\ndevices=[]\nunrecognized=true\n'),
            ("wrong_version", 'schema_version=2\nname="bad"\ndevices=[]\n'),
            ("boolean_version", 'schema_version=true\nname="bad"\ndevices=[]\n'),
        ):
            path.write_text(text)
            raises("TOML:" + label, lambda: load_technology(path))
        api = analyze_circuit(Circuit("public_api", (), (wrapped(base),)), technology=single, include_logic=False)
        path = Path(temporary) / "analysis.json"
        save_analysis(api, path)
        restored = load_analysis(path)
        check("public_analysis:roundtrip", restored == api and restored.technology_resolution is not None)
        check("public_analysis:literal_functional_separate", restored.circuit.devices[0].type == "nmos"
              and restored.technology_resolution.literal_circuit.devices[0].type == base.identity)

    # Native canonical extraction remains the sole raw-syntax boundary. These
    # existing wrappers have no available body, and no expansion is requested.
    passive = load_technology(UNIT / "examples/technology/sky130-passives.toml")
    for case in cases(UNIT.parent, include_reserve=True):
        if case["id"] not in {"ldo/sky130_ldo_rl", "regulator/sky130-rl-parent-fixture"}:
            continue
        circuit, preparation = prepare(case["path"], case)
        resolution = resolve_technology(circuit, passive)
        expected_count = 2 if case["id"].startswith("ldo/") else 6
        check(case["id"] + ":wrapper_count", len(resolution.bindings) == expected_count)
        selected = {b.device: b for b in resolution.bindings}
        resistor = selected["XRfb" if expected_count == 2 else "x1/XRfb"]
        check(case["id"] + ":substrate_excluded", tuple(p.pin for p in resistor.functional_connections) == ("p", "n")
              and any(t.role == "substrate" for t in resistor.terminals))
        check(case["id"] + ":original_preserved", resolution.literal_circuit == circuit)
        untouched = {d.name: d for d in circuit.devices if d.name not in selected}
        check(case["id"] + ":other_devices_preserved", all(d == untouched[d.name] for d in resolution.functional_circuit.devices if d.name in untouched))
        tags = decompose(resolution.functional_circuit, vdd_nets=case["vdd_nets"], vss_nets=case["vss_nets"])
        check(case["id"] + ":resolved_wrappers_not_opaque", not any(t.kind == "unresolved_device_context" and t.members & selected.keys() for t in tags))
        expected_rc = {frozenset(("XCfb", "XRfb"))} if expected_count == 2 else {
            frozenset(("x1/XCfb", "x1/XRfb")), frozenset(("x2/XCfb", "x2/XRfb"))}
        check(case["id"] + ":series_RC_recovered", {t.members for t in tags if t.kind == "series_rc"} == expected_rc)
        if expected_count == 2:
            check(case["id"] + ":exact_RC_roles", dict((c.pin, c.net) for c in selected["XCfb"].functional_connections) == {"p": "net2", "n": "vreg"}
                  and dict((c.pin, c.net) for c in resistor.functional_connections) == {"p": "net2", "n": "net1"}
                  and resistor.ancillary[0].net == "vss")
        observations.append({"case": case["id"], "preparation": preparation, "resolution": resolution.to_dict(),
                             "tags": [asdict(t) | {"members": sorted(t.members)} for t in tags]})

    data = from_file(UNIT / "evaluation/fixtures/power-device-sources/vdmos-100W.sp", spice_format="ngspice")
    power = resolve_technology(data.top, UNIT / "examples/technology/ngspice-vdmos.toml")
    check("real_VDMOS:two_exact_bindings", len(power.bindings) == 2 and not power.issues)
    cap = device_capabilities(power.functional_circuit, profiles=power.capability_profiles)
    check("real_VDMOS:opposite_polarities", {(x.device, x.polarity, x.family) for x in cap if x.profile} == {("MQ1", "n", "dmos"), ("MQ2", "p", "dmos")})
    check("real_VDMOS:thermal_retained", all(x.net("thermal_junction") and x.net("thermal_case") for x in cap if x.profile))
    observations.append({"case": "ngspice_vdmos_100W", "resolution": power.to_dict(), "diagnostics": [asdict(x) for x in data.diagnostics]})

    files = (Path(__file__), UNIT / "src/netlist_decomposition/technology.py", UNIT / "src/netlist_decomposition/device_capabilities.py",
             *sorted((UNIT / "examples/technology").glob("*.toml")))
    output = {"date": "2026-10-05", "summary": {"passed": sum(x["passed"] for x in checks), "total": len(checks)},
              "scope": "Exact declared interface projections; source/body/region evidence retained; no electrical equivalence",
              "prospective_sha256": hashlib.sha256((UNIT / "evaluation/runs/2026-10-05-pipeline-expansion/interfaces/prospective.json").read_bytes()).hexdigest(),
              "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
              "checks": checks, "observations": observations}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, default=str) + "\n")
    print(json.dumps(output["summary"]))
    for row in checks:
        if not row["passed"]:
            print("FAIL", row["name"])
    return int(not all(x["passed"] for x in checks))


if __name__ == "__main__":
    raise SystemExit(main())
