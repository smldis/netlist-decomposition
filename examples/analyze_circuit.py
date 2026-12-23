"""Analyze a canonical artifact, or query a saved analysis without recognition.

Run from the unit: ../.venv/bin/python examples/analyze_circuit.py --help
Source extraction/expansion remains with spice-canonical and existing callers.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))
from spice_canonical.canonical_netlist import from_canonical_file
from netlist_decomposition.analysis import analyze_circuit, load_analysis, save_analysis
from netlist_decomposition.relation_queries import relations, relation_edges, switch_connectivity


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--canonical", type=Path, help="Canonical custom-text artifact; no raw SPICE parsing here")
    source.add_argument("--load-analysis", type=Path, help="Reuse an existing JSON snapshot without recognition")
    parser.add_argument("--circuit", help="Exact canonical subcircuit name; default top scope")
    parser.add_argument("--vdd", action="append", default=[], help="Declared high rail; repeat for distinct rail names")
    parser.add_argument("--vss", action="append", default=[], help="Declared return rail; repeat for distinct rail names")
    parser.add_argument("--hdl", action="store_true", help="Attempt partial combinational HDL during analysis")
    parser.add_argument("--save", type=Path, help="Write complete analysis JSON for later queries")
    parser.add_argument("--kind", action="append", default=[], help="Filter displayed tags by kind; repeat")
    parser.add_argument("--control", action="append", default=[], metavar="NET=0|1", help="Explicit ideal binary switch condition")
    args = parser.parse_args()
    if args.load_analysis:
        if args.circuit or args.vdd or args.vss or args.hdl:
            parser.error("Saved analysis already records its scope, rails and HDL; omit creation options")
        result = load_analysis(args.load_analysis)
    else:
        data = from_canonical_file(args.canonical)
        circuits = (data.top, *data.subcircuits)
        matches = [circuit for circuit in circuits if circuit.name == args.circuit] if args.circuit else [data.top]
        if len(matches) != 1:
            parser.error("--circuit must select exactly one canonical scope")
        result = analyze_circuit(matches[0], vdd_nets=args.vdd, vss_nets=args.vss, include_hdl=args.hdl,
            source_evidence={"canonical_artifact": str(args.canonical),
                             "canonical_sha256": hashlib.sha256(args.canonical.read_bytes()).hexdigest(),
                             "diagnostics": [asdict(item) for item in data.diagnostics]})
    controls = {}
    for assignment in args.control:
        name, separator, value = assignment.rpartition("=")
        if not separator or not name or value not in {"0", "1"} or name in controls:
            parser.error("Each --control must assign one distinct net to 0 or 1")
        controls[name] = int(value)
    if args.save:
        save_analysis(result, args.save)
    selected = relations(result, kinds=args.kind)
    summary = {
        "circuit": result.circuit.name, "circuit_sha256": result.circuit_sha256,
        "devices": len(result.circuit.devices), "tag_counts": dict(sorted(Counter(t.kind for t in selected).items())),
        "tags": [{"id": tag.id, "kind": tag.kind, "members": sorted(tag.members), "nets": tag.nets,
                  "roles": tag.roles, "properties": tag.properties} for tag in selected],
        "relation_edges": [asdict(edge) | {"members": sorted(edge.members)} for edge in relation_edges(result)],
        "switches": [asdict(state) | {"members": sorted(state.members)} for state in switch_connectivity(result, controls=controls)],
        "logic_views": [{"scope": view.scope, "gates": len(view.result.gates),
                         "hdl_complete": view.hdl.complete if view.hdl else None,
                         "hdl_error": view.hdl_error, "remainder": view.result.remainder} for view in result.logic_views],
        "measurement_options": len(result.measurements), "source_evidence": result.source_evidence,
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
