"""Pinned GF180 external LDMOS interface controls; no model-body expansion."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))
from spice_canonical.canonical_netlist import BlackBox, Circuit, Connection, Device, from_file
from netlist_decomposition.analysis import analyze_circuit, load_analysis, save_analysis
from netlist_decomposition.device_capabilities import device_capabilities
from netlist_decomposition.modes import mode_views
from netlist_decomposition.technology import load_technology, resolve_technology


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    checks, observations = [], []
    def check(name, value):
        checks.append({"name": name, "passed": bool(value)})
    def rejects(name, action):
        try:
            action()
        except ValueError:
            check(name, True)
        else:
            check(name, False)
    catalog = UNIT / "examples/technology/gf180-ldmos.toml"
    evidence = UNIT / "evaluation/runs/2026-10-05-pipeline-expansion/bcd-source-review.json"
    registry = load_technology(catalog)
    source = json.loads(evidence.read_text())
    check("pinned_model_headers", [(c.identity, list(c.pins)) for c in registry.contracts] ==
          [(row["identity"], row["pins"]) for row in source["exact_catalog_targets"]])
    check("no_invented_ratings", all(not c.voltage_limits for c in registry.contracts))
    with tempfile.TemporaryDirectory(prefix="gf180-external-review-") as folder:
        deck = Path(folder) / "external.sp"
        deck.write_text("* Authored external occurrences; model bodies deliberately unavailable\n"
            ".subckt ext nd ng ns nb pd pg ps pb\n"
            "XN nd ng ns nb nmos_10p0_asym\n"
            "XP pd pg ps pb pmos_10p0_asym\n.ends ext\n")
        extracted = from_file(deck, spice_format="ngspice", external_subcircuits=registry.external_subcircuits())
        circuit = next(c for c in extracted.subcircuits if c.name == "ext")
        check("only_authored_definition", tuple(c.name for c in extracted.subcircuits) == ("ext",))
        check("no_extraction_diagnostics", not extracted.diagnostics)
        check("opaque_occurrences", all(d.black_box and d.black_box.cell in {c.identity for c in registry.contracts} for d in circuit.devices))
        analysis = analyze_circuit(circuit, technology=registry, include_hdl=True)
        resolution = analysis.technology_resolution
        check("exact_two_bindings", len(resolution.bindings) == 2 and not resolution.issues)
        check("original_retained", resolution.literal_circuit == circuit and len(analysis.circuit.devices) == 2)
        check("functional_DMOS_kept", all(d.type == "vdmos" for d in analysis.circuit.devices))
        for binding in resolution.bindings:
            prefix = "n" if binding.device == "XN" else "p"
            check(binding.device + "/all_four_roles", {t.role: t.net for t in binding.terminals} ==
                  {role: prefix + short for role, short in (("drain", "d"), ("gate", "g"), ("source", "s"), ("body", "b"))})
            check(binding.device + "/body_independent", binding.effective_body == prefix + "b"
                  and binding.body_basis == "explicit_terminal" and binding.effective_body != prefix + "s")
            check(binding.device + "/identity_provenance", binding.identity in {"nmos_10p0_asym", "pmos_10p0_asym"}
                  and source["revision"] in binding.provenance)
        capabilities = device_capabilities(analysis.circuit, profiles=resolution.capability_profiles)
        check("N_P_oriented_capabilities", {(c.polarity, c.family, c.channel_behavior) for c in capabilities} ==
              {("n", "dmos", "oriented"), ("p", "dmos", "oriented")})
        check("not_boolean_cmos", not analysis.logic_views[0].result.gates)
        modes = mode_views(analysis, binary_inputs=("ng", "pg"))
        check("not_ideal_switch_channels", all(not m.channels and not m.connections for m in modes.modes)
              and {"unsupported_channel_interface:XN", "unsupported_channel_interface:XP"} <= set(modes.issues))
        positional = replace(circuit, devices=tuple(replace(d, connections=tuple(Connection(f"@{i}", c.net)
            for i, c in enumerate(d.connections, 1)), black_box=BlackBox(d.black_box.cell, "positional")) for d in circuit.devices))
        check("exact_positional_external_interface", len(resolve_technology(positional, registry).bindings) == 2)
        wrong = replace(positional, devices=(replace(positional.devices[0], connections=positional.devices[0].connections[:-1]),))
        bad = resolve_technology(wrong, registry)
        check("undeclared_three_pin_variant_unresolved", not bad.bindings and bool(bad.issues) and bad.functional_circuit == wrong)
        alias = Device("Xalias", "nfet_10v0_asym", tuple(Connection(k, n) for k, n in zip(("d", "g", "s", "b"), ("nd", "ng", "ns", "nb"))),
            (), BlackBox("nfet_10v0_asym", "named"))
        alias_circuit = Circuit("unproved_alias", (), (alias,))
        alias_result = resolve_technology(alias_circuit, registry)
        check("manual_name_not_guessed_alias", not alias_result.bindings and alias_result.functional_circuit == alias_circuit)
        rejects("DMOS_ideal_authority_rejected", lambda: replace(registry.contracts[0], channel_behavior="ideal_bidirectional"))
        saved = Path(folder) / "saved.json"
        save_analysis(analysis, saved)
        with ExitStack() as stack:
            for producer in ("netlist_decomposition.analysis.resolve_technology", "netlist_decomposition.analysis.decompose",
                             "spice_canonical.canonical_netlist.from_file"):
                stack.enter_context(patch(producer, side_effect=AssertionError("producer rerun")))
            restored = load_analysis(saved)
            check("saved_interface_without_sources", restored == analysis)
            check("saved_DMOS_mode_abstention", mode_views(restored, binary_inputs=("ng", "pg")) == modes)
        observations.append({"analysis": analysis.to_dict(), "modes": modes.to_dict()})
    output = {"date": "2026-10-05", "scope": "Real pinned model interfaces with authored opaque occurrences; no hidden-model interpretation or electrical simulation",
        "passed": sum(c["passed"] for c in checks), "total": len(checks), "checks": checks, "observations": observations,
        "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (Path(__file__), catalog, evidence, *sorted((UNIT / "src/netlist_decomposition").glob("*.py")))}}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, default=lambda x: sorted(x) if isinstance(x, frozenset) else str(x)) + "\n")
    print(f"{output['passed']}/{output['total']} pass")
    for c in checks:
        if not c["passed"]:
            print("FAIL", c["name"])
    return int(output["passed"] != output["total"])


if __name__ == "__main__":
    raise SystemExit(main())
