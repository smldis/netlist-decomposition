"""Inspect technology, bias, directed loops and switch modes from one analysis.

Canonical artifacts supply connectivity. Optional TOML and reviewed library
profiles supply reusable interface authority. Saved queries need no source files.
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
from netlist_decomposition import (
    analyze_circuit, load_analysis, save_analysis, load_library_profile,
    build_sky130_sequential_library, build_stage_graph, control_loop_candidates,
    common_mode_controls, explain_bias, mode_views, qualify_device_domains,
    export_sequential_verilog, build_sky130_transfer_contract, qualify_domain_transfers,
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--canonical", type=Path)
    source.add_argument("--load-analysis", type=Path)
    parser.add_argument("--circuit", help="Exact canonical scope; defaults to top")
    parser.add_argument("--technology", type=Path, help="Reviewed device-interface TOML")
    parser.add_argument("--library-profile", type=Path, help="Saved reviewed combinational profile")
    parser.add_argument("--sequential-sources", type=Path, help="Pinned SkyWater state-library source directory")
    parser.add_argument("--transfer-sources", type=Path, help="Query pinned SkyWater transfer interface and missing operating prerequisites")
    parser.add_argument("--vdd", action="append", default=[])
    parser.add_argument("--vss", action="append", default=[])
    parser.add_argument("--bias-net", help="Trace one exact net's reference and signal dependencies")
    parser.add_argument("--mode", choices=("dc", "ac"), default="dc")
    parser.add_argument("--max-passive-hops", type=int, default=8)
    parser.add_argument("--max-edges", type=int, default=10000)
    parser.add_argument("--max-stages", type=int, default=12)
    parser.add_argument("--max-cycles", type=int, default=256)
    parser.add_argument("--binary", action="append", default=[], help="Enumerate this explicit binary control")
    parser.add_argument("--control", action="append", default=[], metavar="NET=0|1")
    parser.add_argument("--state-hdl", type=Path, help="Export reviewed state islands, retaining partial coverage")
    parser.add_argument("--save", type=Path)
    args = parser.parse_args(argv)
    try:
        controls = {}
        for entry in args.control:
            net, value = entry.rsplit("=", 1)
            if value not in {"0", "1"} or not net or net in controls:
                raise ValueError("Each --control needs one distinct NET=0 or NET=1")
            controls[net] = int(value)
        if args.load_analysis:
            if args.circuit or args.technology or args.library_profile or args.sequential_sources or args.vdd or args.vss:
                raise ValueError("Saved analysis already contains its interface, library and rail context")
            analysis = load_analysis(args.load_analysis)
        else:
            data = from_canonical_file(args.canonical)
            matches = [c for c in (data.top, *data.subcircuits) if c.name == args.circuit] if args.circuit else [data.top]
            if len(matches) != 1:
                raise ValueError("--circuit must select one canonical scope")
            profile = load_library_profile(args.library_profile) if args.library_profile else None
            state = build_sky130_sequential_library(args.sequential_sources) if args.sequential_sources else ()
            analysis = analyze_circuit(matches[0], technology=args.technology,
                library=profile.contracts if profile else (), definitions=profile.definitions if profile else (),
                sequential_library=state, vdd_nets=args.vdd, vss_nets=args.vss,
                source_evidence={"canonical_artifact": str(args.canonical)})
        graph = build_stage_graph(analysis, analysis_mode=args.mode, controls=controls,
                                 max_passive_hops=args.max_passive_hops, max_edges=args.max_edges)
        loops = control_loop_candidates(graph, max_stages=args.max_stages, max_cycles=args.max_cycles)
        limits = tuple(name for name, hit in (("graph_search", graph.truncated),
                       ("cycle_count", loops.truncated), ("cycle_length", loops.depth_limited)) if hit)
        result = {"circuit": analysis.circuit.name, "circuit_sha256": analysis.circuit_sha256,
            "tags_by_kind": dict(sorted(Counter(t.kind for t in analysis.tags).items())),
            "technology_bindings": [] if analysis.technology_resolution is None else [asdict(b) for b in analysis.technology_resolution.bindings],
            "stage_graph": asdict(graph), "loop_query": asdict(loops),
            "query_status": {"enumeration": "partial" if limits else "complete_within_projected_interfaces",
                             "limits_reached": limits,
                             "interpretation": "Structural interface projection; not whole-circuit or electrical completeness."},
            "common_mode_controls": [asdict(c) for c in common_mode_controls(analysis, graph, loops)],
            "device_requirements": asdict(qualify_device_domains(analysis))}
        if args.bias_net:
            if analysis.bias_network is None:
                raise ValueError("Saved analysis has no bias network; recreate it with the current producer")
            result["bias"] = asdict(explain_bias(analysis.bias_network, args.bias_net))
        if args.binary or controls:
            result["modes"] = mode_views(analysis, binary_inputs=args.binary, fixed_controls=controls).to_dict()
        if args.transfer_sources:
            result["domain_transfers"] = qualify_domain_transfers(analysis,
                library=(build_sky130_transfer_contract(args.transfer_sources),)).to_dict()
        if args.state_hdl:
            if analysis.digital_front is None:
                raise ValueError("Sequential export requires saved reviewed digital-front evidence")
            hdl = export_sequential_verilog(analysis.digital_front.sequential)
            args.state_hdl.write_text(hdl.verilog)
            result["state_export"] = hdl.to_dict()
        if args.save:
            save_analysis(analysis, args.save)
        print(json.dumps(result, indent=2, default=lambda v: sorted(v) if isinstance(v, (set, frozenset)) else str(v)))
    except (ValueError, OSError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
