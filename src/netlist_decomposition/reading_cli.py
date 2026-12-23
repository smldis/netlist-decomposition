"""Thin file interface over the same saved-evidence reading operation."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from spice_canonical.canonical_netlist import from_canonical_file
from netlist_decomposition.analysis import load_analysis
from netlist_decomposition.reading import HumanGroup, ParameterBinding, render_reading
from netlist_decomposition.canonical_reading import render_canonical_reading, validate_canonical_reading


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Export saved findings and readable SPICE for inspection")
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--analysis", type=Path, help="saved CircuitAnalysis JSON")
    inputs.add_argument("--canonical", type=Path, help="canonical tables, optionally annotated")
    parser.add_argument("--out", type=Path, required=True, help="output directory")
    parser.add_argument("--detail", choices=("full", "compact"), default="full")
    parser.add_argument("--options", type=Path, help="explicit aliases, bindings and human groups JSON")
    parser.add_argument("--format", choices=("spice", "canonical"), default="spice")
    parser.add_argument("--source-canonical", type=Path, help="original hierarchical canonical artifact for saved analysis")
    parser.add_argument("--selected-scope", help="DUT definition in source canonical")
    parser.add_argument("--layout", choices=("inline", "separate", "core"), default="inline")
    parser.add_argument("--parameter-filter", type=Path, help="optional exact-cell numeric-field omission policy JSON")
    parser.add_argument("--relations", action="store_true", help="add mode-specific typed attachments and bias boundaries")
    parser.add_argument("--deductions", action="store_true", help="add conditional literal-value unloaded divider ratios")
    args = parser.parse_args(argv)
    try:
        if args.format == "canonical":
            if not args.analysis or args.options:
                raise ValueError("Canonical projection requires --analysis; --options belongs to the SPICE reading view")
            source = load_analysis(args.analysis)
            original = from_canonical_file(args.source_canonical) if args.source_canonical else None
            policy = json.loads(args.parameter_filter.read_text(encoding="utf-8")) if args.parameter_filter else None
            view = render_canonical_reading(source, artifact=original, selected_scope=args.selected_scope,
                layout=args.layout, parameter_filter=policy, include_relations=args.relations,
                include_deductions=args.deductions)
            if args.layout != "core":
                validate_canonical_reading(view.artifact)
            texts = {"canonical.txt": view.artifact.render(), "manifest.json": view.manifest_json + "\n",
                     "source.canonical.txt": (original.render() if original is not None
                                               else render_canonical_reading(source, layout="core").artifact.render())}
            inputs = {p.resolve() for p in (args.analysis, args.source_canonical, args.parameter_filter) if p}
            outputs = [args.out / name for name in texts]
            if any(p.resolve() in inputs or p.exists() for p in outputs):
                raise ValueError("Canonical outputs must be new files and cannot overwrite inputs")
            args.out.mkdir(parents=True, exist_ok=True)
            for name, text in texts.items():
                (args.out / name).write_text(text, encoding="utf-8", newline="\n")
            print(f"Wrote {view.manifest['tag_count']} decomposition tags; {args.layout} canonical reading: {args.out}")
            return 0
        if args.source_canonical or args.parameter_filter or args.relations or args.deductions or args.selected_scope:
            raise ValueError("Canonical projection options require --format canonical")
        options = json.loads(args.options.read_text(encoding="utf-8")) if args.options else {}
        if not isinstance(options, dict) or set(options) - {"net_aliases", "device_aliases", "bindings", "groups"}:
            raise ValueError("Options must be an object with net_aliases, device_aliases, bindings or groups")
        options["bindings"] = tuple(ParameterBinding(**row) for row in options.get("bindings", ()))
        options["groups"] = tuple(HumanGroup(**{**row, "members": tuple(row["members"])})
                                  for row in options.get("groups", ()))
        source = load_analysis(args.analysis) if args.analysis else from_canonical_file(args.canonical)
        view = render_reading(source, detail=args.detail, **options)
        outputs = (args.out / "canonical.txt", args.out / "readable.spice", args.out / "manifest.json")
        inputs = tuple(p.resolve() for p in (args.analysis, args.canonical, args.options) if p is not None)
        if any(path.resolve() in inputs for path in outputs):
            raise ValueError("Output files must not overwrite an input")
        args.out.mkdir(parents=True, exist_ok=True)
        for path, text in zip(outputs, (view.artifact.render(), view.spice,
                              json.dumps(view.manifest, indent=2, sort_keys=True) + "\n"), strict=True):
            path.write_text(text, encoding="utf-8", newline="\n")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.error(str(exc))
    unsupported = sum(bool(row["serialization_issue"]) for row in view.manifest["occurrences"])
    print(f"Wrote {len(view.manifest['occurrences'])} occurrences; {unsupported} explicitly unserialized. "
          f"Inspection artifacts: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
