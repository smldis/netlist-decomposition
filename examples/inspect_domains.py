"""Inspect saved supply evidence and analog output interfaces through public APIs.

Creation consumes a canonical artifact; raw extraction remains canonical-owned.
Loading an analysis performs no extraction, decomposition or supply discovery.
Discovered source roots are shown with their authority, never used as rail labels.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path
import sys

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))
from spice_canonical.canonical_netlist import from_canonical_file
from netlist_decomposition import analyze_circuit, load_analysis, relations, save_analysis


OUTPUT_KINDS = (
    "source_output_feedback_feed", "dual_control_output_pair",
    "output_pair_stage_connection", "stage_driven_output_pair",
)


def summarize(analysis, *, net=None):
    """Return a small engineer-facing projection without invoking recognition."""
    nets = {pin.net for device in analysis.circuit.devices for pin in device.connections} | set(analysis.circuit.pins)
    if net is not None and net not in nets:
        raise ValueError("Requested net is absent from this saved circuit scope")
    power = analysis.power_evidence
    pairs = () if power is None else tuple(pair for pair in power.pairs if net is None or
        net in {pair.high, pair.low, *pair.junctions, *(p.junction for p in pair.channel_paths), *(p.root for p in pair.channel_paths)})
    devices = () if power is None else tuple(device for device in power.devices
        if net is None or any(binding.net == net for binding in device.terminals))
    selected = relations(analysis, kinds=OUTPUT_KINDS, nets=() if net is None else (net,))
    witnesses = {tag.id: tag for tag in analysis.tags}
    interfaces = []
    for tag in selected:
        producers = {}
        for role, identifier in tag.properties:
            if role.endswith("_tag") and identifier in witnesses:
                witness = witnesses[identifier]
                producers[role] = {"id": identifier, "kind": witness.kind,
                                   "members": sorted(witness.members), "bindings": dict(witness.nets)}
        interfaces.append({"id": tag.id, "kind": tag.kind, "members": sorted(tag.members),
            "roles": dict(tag.roles), "bindings": dict(tag.nets), "properties": dict(tag.properties),
            "witnesses": producers})
    return {
        "circuit": analysis.circuit.name, "circuit_sha256": analysis.circuit_sha256,
        "selected_net": net, "power_evidence_present": power is not None,
        "declared_recognition_rails": {"high": analysis.vdd_nets, "return": analysis.vss_nets},
        "source_root_facts": [asdict(pair) for pair in pairs],
        "device_body_and_model_facts": [{"device": device.device, "polarity": device.polarity,
            "identities": device.identities, "body_or_isolation": [asdict(binding) for binding in device.terminals
                if binding.role in {"body", "pwell", "nwell", "well", "isolation", "substrate"}],
            "effective_body": device.net("body"), "body_basis": device.body_basis,
            "physical_body_present": any(binding.role == "body" for binding in device.terminals),
            "channel_behavior": device.channel_behavior, "issues": device.issues} for device in devices],
        "power_issues": [] if power is None else [asdict(issue) for issue in power.issues],
        "output_interfaces": interfaces,
        "logic_gates_by_scope": {view.scope: len(view.result.gates) for view in analysis.logic_views},
        "measurement_kinds": dict(sorted(Counter(option.measurement for option in analysis.measurements).items())),
        "limits": [
            "Topology roots, declared power interfaces and numeric voltage constraints retain different authority.",
            "No automatic source-root fact is promoted into the decomposition rail declarations.",
            "Body/isolation facts and model names do not prove safe or powered device operation.",
            "An omitted B uses S as effective body; this convention does not add a physical terminal or replace PW/NW.",
            "Output relations prove represented feed/driver incidence, not gain, independent controls or stability.",
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--canonical", type=Path, help="Canonical custom-text artifact")
    source.add_argument("--load-analysis", type=Path, help="Reuse stored analysis without recognition")
    parser.add_argument("--circuit", help="Exact subcircuit; default canonical top")
    parser.add_argument("--vdd", action="append", default=[], help="Existing declared recognition high rail; never guessed")
    parser.add_argument("--vss", action="append", default=[], help="Existing declared recognition return rail; never guessed")
    parser.add_argument("--net", help="Inspect one exact scoped net's power and output interface facts")
    parser.add_argument("--save", type=Path, help="Save the complete analysis for repeated queries")
    args = parser.parse_args(argv)
    if args.load_analysis:
        if args.circuit or args.vdd or args.vss:
            parser.error("A saved analysis already records its circuit and recognition rail context")
        analysis = load_analysis(args.load_analysis)
    else:
        data = from_canonical_file(args.canonical)
        scopes = (data.top, *data.subcircuits)
        matches = [scope for scope in scopes if scope.name == args.circuit] if args.circuit else [data.top]
        if len(matches) != 1:
            parser.error("--circuit must select exactly one canonical scope")
        analysis = analyze_circuit(matches[0], vdd_nets=args.vdd, vss_nets=args.vss,
                                   source_evidence={"canonical_artifact": str(args.canonical)})
    try:
        result = summarize(analysis, net=args.net)
    except ValueError as error:
        parser.error(str(error))
    if args.save:
        save_analysis(analysis, args.save)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
