"""Reproduce structural recognition on public ASS research circuits, without simulation.

Uses canonical's parser and bounded occurrence expansion; never parses SPICE
connectivity independently. Source model/interface maps are explicit evaluation
assumptions. ACST XML is a comparison reference, not independently labelled truth.
Run with the containing ASS .venv/bin/python. See evaluation/README.md.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import sys
import time
from urllib.parse import quote
import xml.etree.ElementTree as ET

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))
from spice_canonical.canonical_netlist import Circuit, Connection  # noqa: E402
from spice_canonical.evidence import extract_with_evidence  # noqa: E402
from spice_canonical.inspect import definition, expand  # noqa: E402
from netlist_decomposition import decompose, measurement_candidates  # noqa: E402

# These are supplied model semantics, not deductions from device instance names.
MODEL_TYPES = {
    "n": "nmos", "p": "pmos", "nch_lvt": "nmos", "pch_lvt": "pmos",
    "nmos_rvt": "nmos", "pmos_rvt": "pmos",
    **{f"sky130_fd_pr__{pol}_{suffix}": kind
       for pol, kind in (("nfet", "nmos"), ("pfet", "pmos"))
       for suffix in ("01v8", "01v8_lvt", "g5v0d10v5")},
}
INTERFACES = {model: ["d", "g", "s", "b"] for model in MODEL_TYPES
              if model.startswith("sky130_")}
COMPARABLE = {
    "MosfetDifferentialPair": "differential_pair",
    "MosfetFoldedCascodeDifferentialPair": "cascode_differential_pair",
    "MosfetCascodedDifferentialPair": "cascode_differential_pair",
    "MosfetSimpleCurrentMirror": "current_mirror_block",
    "MosfetCascodeCurrentMirror": "current_mirror_block",
    "MosfetImprovedWilsonCurrentMirror": "current_mirror_block",
    "MosfetWilsonCurrentMirror": "current_mirror_block",
    "MosfetWideSwingCascodeCurrentMirror": "current_mirror_block",
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def identities(parts):
    return "/".join(quote(p, safe="") for p in parts)


def net_name(key):
    scope, name = key
    return identities((*scope, name))


def prepare(path, case):
    """Expand one selected DUT; preserve unknown leaves and explicit assumptions."""
    model_types = {**MODEL_TYPES, **{key.casefold(): value for key, value in case.get("model_types", {}).items()}}
    interfaces = {**INTERFACES, **case.get("external_subcircuits", {})}
    result = extract_with_evidence(
        path, spice_format=case.get("spice_format", "ngspice"), external_subcircuits=interfaces,
        device_type_map=model_types, stop_include=tuple(case.get("stop_include", ())),
    )
    data = result.netlist

    def typed(circuit):
        devices = []
        for device in circuit.devices:
            model = next((p.value.casefold() for p in device.parameters
                          if p.name.casefold() == "model"), "")
            if device.type == "mosfet" and model in model_types:
                device = replace(device, type=model_types[model])
            devices.append(device)
        return replace(circuit, devices=tuple(devices))

    data = replace(data, top=typed(data.top), subcircuits=tuple(map(typed, data.subcircuits)))
    root = definition(data, case["circuit"]) if case.get("circuit") else data.top
    view = expand(data, root, global_nets=case.get("global_nets", ()), max_objects=2000)
    leaves, boundaries, mapped, provenance = [], [], [], []
    for occurrence in view.occurrences:
        if occurrence.status == "expanded":
            continue
        device = occurrence.device
        name = identities(occurrence.path)
        provenance.append({"device": name, "path": list(occurrence.path),
                           "source_device": device.name, "status": occurrence.status})
        if device.type in {"nmos", "pmos"} and device.black_box is not None:
            mapped.append(name)
        elif occurrence.status != "primitive" or device.type == "unresolved":
            boundaries.append({"device": name, "status": occurrence.status,
                               "type": device.type})
        leaves.append(replace(device, name=name, connections=tuple(
            Connection(pin, net_name(key)) for pin, key in occurrence.connections)))
    names = [d.name.casefold() for d in leaves]
    if len(set(names)) != len(names):
        raise ValueError("duplicate device occurrence names; refusing ambiguous identity")
    circuit = Circuit(root.name, tuple(p.casefold() for p in root.pins), tuple(leaves))
    inputs = {str(path): digest(path)}
    for obj in result.evidence.objects:
        source = obj.location.source
        if source is not None and source.is_file():
            inputs[str(source)] = digest(source)
    return circuit, {
        "input_sha256": inputs,
        "diagnostics": [asdict(d) for d in data.diagnostics],
        "truncated": view.truncated, "boundaries": boundaries,
        "mapped_model_wrappers": mapped, "occurrences": provenance,
        "includes": [asdict(i) for i in result.evidence.includes],
        "source_locations": [asdict(o) for o in result.evidence.objects],
    }


def signature(tags, device_map=None, net_map=None):
    device_map, net_map = device_map or {}, net_map or {}
    by_id = {tag.id: tag for tag in tags}
    def role_members(role, names):
        names = tuple(device_map.get(n, n) for n in names)
        # Stack direction and paired-branch association carry semantics.
        ordered = {"ordered_devices", "voltage_branch", "current_branch", "voltage_bias", "current_mirror_branch",
                   "stack_pmos", "stack_nmos", "pair", "couple", "input_pair", "inputs", "cascode_devices", "devices",
                   "signal_stack", "mirror_reference", "mirror_output", "feeding_stack"}
        return names if role in ordered or role.startswith("feed_segment_") else tuple(sorted(names))
    def property_value(key, value):
        # This legacy property encodes ordered stack nets as a comma list.
        if key == "internal_nets":
            return ",".join(net_map.get(n, n) for n in value.split(","))
        if key.endswith("_tag"):
            return tag_key(by_id[value])
        return value
    def tag_key(t):
        return (t.kind, t.level, t.rule, tuple(sorted(device_map.get(n, n) for n in t.members)),
         tuple((role, role_members(role, names)) for role, names in t.roles),
         tuple((role, net_map.get(n, n)) for role, n in t.nets),
         tuple((k, property_value(k, v)) for k, v in t.properties))
    return {tag_key(t) for t in tags}


def renamed_match(circuit, tags, rails):
    """Check names, including semantic-looking LOADBench names, are not evidence."""
    devices = {d.name: f"D{i}" for i, d in enumerate(circuit.devices)}
    nets = {c.net: None for d in circuit.devices for c in d.connections}
    nets.update({p: None for p in circuit.pins})
    nets.update({n: None for group in rails.values() for n in group})
    # Empty bindings represent absent interface evidence, not a name to invent.
    nets = {n: f"N{i}" if n else "" for i, n in enumerate(nets)}
    renamed = replace(circuit, pins=tuple(nets[p] for p in circuit.pins), devices=tuple(
        replace(d, name=devices[d.name], connections=tuple(
            replace(c, net=nets[c.net]) for c in d.connections)) for d in circuit.devices))
    other = decompose(renamed, **{k: [nets[n] for n in group] for k, group in rails.items()})
    return signature(tags) == signature(other, {v: k for k, v in devices.items()},
                                       {v: k for k, v in nets.items()})


def reference_comparison(xml_path, circuit, tags):
    """Compare selected structural membership, collapsing named mirror variants.

    All substructures are enumerated, then same-kind strict subsets are removed
    from both sides to respect our Eq.19 mirror contract. No precision/accuracy
    claim follows from agreement with an algorithm-generated reference.
    """
    root = ET.parse(xml_path).getroot()
    lookup = {}
    for d in circuit.devices:
        key = ("m" + d.name[1:] if d.name.lower().startswith("x") else d.name).casefold()
        if key in lookup:
            raise ValueError("ambiguous ACST-to-deck device mapping")
        lookup[key] = d.name
    expected = defaultdict(set)
    unknown = set()
    reference_types = Counter()
    role_checks = []
    polarity_disagreements = set()
    devices_by_name = {d.name: d for d in circuit.devices}
    for device in root.iter("device"):
        name = lookup.get(device.attrib["name"].lstrip("/").casefold())
        expected_type = {"n": "nmos", "p": "pmos"}.get(device.attrib.get("techType"))
        if name and expected_type and devices_by_name[name].type != expected_type:
            polarity_disagreements.add(name)
    for block in root.iter("structure"):
        label = block.attrib["name"].split("[")[0]
        reference_types[label] += 1
        if label not in COMPARABLE:
            continue
        raw_members = {d.attrib["name"].lstrip("/").casefold() for d in block.iter("device")}
        unknown.update(raw_members - lookup.keys())
        if not raw_members <= lookup.keys():
            continue
        members = frozenset(lookup[n] for n in raw_members)
        kind = COMPARABLE[label]
        expected[kind].add(members)
        if kind == "differential_pair":
            pins = {p.attrib["name"]: p.attrib["net"].lstrip("/").casefold()
                    for p in block.findall("./pins/pin")}
            matches = [t for t in tags if t.kind == kind and t.members == members]
            role_checks.append({"members": sorted(members), "matched": any(
                {(t.net_for("input_1"), t.net_for("output_1")), (t.net_for("input_2"), t.net_for("output_2"))}
                == {(pins.get("Input1"), pins.get("Output1")), (pins.get("Input2"), pins.get("Output2"))}
                and t.net_for("common_source") == pins.get("Source") for t in matches)})
    def maximal(sets):
        return {s for s in sets if not any(s < other for other in sets)}
    comparisons = {}
    for kind in sorted(set(COMPARABLE.values())):
        wanted = maximal(expected[kind])
        observed = maximal({t.members for t in tags if t.kind == kind})
        comparisons[kind] = {
            "reference": len(wanted), "observed": len(observed), "matched": len(wanted & observed),
            "reference_only": [sorted(s) for s in sorted(wanted - observed, key=lambda s: sorted(s))],
            "recognizer_only": [sorted(s) for s in sorted(observed - wanted, key=lambda s: sorted(s))],
        }
    return {"basis": "ACST reference; maximal exact members; mirror variants collapsed",
            "sha256": digest(xml_path), "mapping_unresolved": sorted(unknown),
            "polarity_disagreements": sorted(polarity_disagreements),
            "classes": comparisons, "differential_pair_roles": role_checks,
            "reference_type_counts": dict(sorted(reference_types.items()))}


def cases(ass, *, include_reserve=False):
    corpus = ass / "testbench-research/circuit-corpus"
    loadbench = corpus / "loadbench"
    index = json.loads((corpus / "loadbench-circuits.json").read_text())["circuits"]
    for entry in sorted(index, key=lambda r: r["name"]):
        name = entry["name"]
        path = loadbench / "circuits" / (name + ".cir")
        yield {"id": "loadbench/" + name, "family": "opamp", "path": path,
               "circuit": entry["dut_subckt"], "expected_sha256": entry["sha256"],
               "packaging_group": entry["packaging_group"],
               "vdd_nets": ["sourcepmos"], "vss_nets": ["sourcenmos"],
               "stop_include": ["params.cir"],
               "reference": loadbench / "data" / name / "struct_recognition.xml",
               "source": "https://zenodo.org/records/21759759", "partition": "reference_survey"}
    for name in ("5t_ota", "2s_ota", "cascode_ota", "cm_ota", "lv_cas_ota"):
        yield {"id": "align/" + name, "family": "ota", "path": corpus / "evidence/open-designs/align-single-ended-ota" / (name + ".sp"),
               "circuit": "DUT", "vdd_nets": ["vdd"], "vss_nets": ["vss"], "partition": "external_survey"}
    for name, circuit, family, vdd, vss in (
        ("high_speed_comparator", "high_speed_comparator", "comparator", "vcc", "vss"),
        ("comparator1", "comparator1", "comparator", "vdd", "vss"),
        ("ring_oscillator", "ring_oscillator", "oscillator", "vccx", "vssx"),
        ("switched_capacitor_filter", "switched_capacitor_filter", "switched_capacitor_filter", "vdd", "vss"),
    ):
        yield {"id": "align/" + name, "family": family,
               "path": UNIT / "evaluation/fixtures/align" / (name + ".sp"), "circuit": circuit,
               "spice_format": "eldo", "dialect_note": "Title-free SPICE subcircuit library; preserve the first declaration",
               "vdd_nets": [vdd], "vss_nets": [vss], "partition": "external_survey"}
    ldo = corpus / "ldo/sources"
    yield {"id": "ldo/analog_pmic", "family": "ldo", "path": ldo / "analog-pmic-sky130/ldo/tb_ldo_dc.spice",
           "vdd_nets": ["vin"], "vss_nets": ["0"], "stop_include": ["sky130_18v_tt.spice"],
           "partition": "annotated_application", "scope": "Full authored fixture, including external bias; stimulus/load retained"}
    yield {"id": "ldo/sky130_ldo_rl", "family": "ldo", "path": ldo / "sky130-ldo-rl/xschem/simulations/ldo.spice",
           "vdd_nets": ["vdd"], "vss_nets": ["vss"], "partition": "external_survey",
           "scope": "Authored open LDO interface; Vfb and Vb are externally supplied; passive wrappers opaque"}
    for filename in ("additional-cases.json", "regulator-cases.json", "parallel-cases.json"):
        manifest = UNIT / "evaluation" / filename
        for case in json.loads(manifest.read_text())["cases"]:
            if case["partition"] == "additional_reserve" and not include_reserve:
                continue
            base = {"netlist-decomposition": UNIT, "analog-sim-studies": ass}[case["path_base"]]
            yield {**case, "path": base / case["path"], "manifest_sha256": digest(manifest)}


def run_case(case):
    started = time.perf_counter()
    row = {k: str(v) if isinstance(v, Path) else v for k, v in case.items()}
    try:
        if case.get("expected_sha256") and digest(case["path"]) != case["expected_sha256"]:
            raise ValueError("source differs from recorded corpus hash")
        circuit, evidence = prepare(case["path"], case)
        row.update(evidence)
        rails = {k: case[k] for k in ("vdd_nets", "vss_nets")}
        tags = decompose(circuit, **rails)
        row.update(status="analyzed", devices=len(circuit.devices),
                   device_types=dict(Counter(d.type for d in circuit.devices)),
                   tag_counts=dict(sorted(Counter(t.kind for t in tags).items())),
                   tags=[{**asdict(t), "members": sorted(t.members)} for t in tags],
                   measurement_candidates=[m.to_dict() for m in measurement_candidates(tags)],
                   rename_invariant=renamed_match(circuit, tags, rails),
                   connectivity=[{"name": d.name, "type": d.type,
                                  "pins": {c.pin: c.net for c in d.connections}} for d in circuit.devices])
        if case.get("reference"):
            row["reference_comparison"] = reference_comparison(case["reference"], circuit, tags)
    except Exception as error:
        row.update(status="error", error=f"{type(error).__name__}: {error}")
    row["seconds"] = round(time.perf_counter() - started, 6)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ass-root", type=Path, default=UNIT.parent)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", action="append", help="ID substring; repeat to include multiple subsets")
    parser.add_argument("--include-reserve", action="store_true", help="Explicitly release reserved examples for evaluation; record that they are spent before tuning")
    args = parser.parse_args()
    selected = [c for c in cases(args.ass_root, include_reserve=args.include_reserve) if not args.case or any(s in c["id"] for s in args.case)]
    if not selected:
        parser.error("no selected cases")
    rows = [run_case(c) for c in selected]
    sources = [Path(__file__), *sorted((UNIT / "src/netlist_decomposition").glob("*.py"))]
    canonical_sources = sorted((args.ass_root / "spice-canonical/src/spice_canonical").glob("*.py"))
    totals = defaultdict(Counter)
    for row in rows:
        for kind, counts in row.get("reference_comparison", {}).get("classes", {}).items():
            totals[kind].update({k: counts[k] for k in ("reference", "observed", "matched")})
    result = {"schema_version": 1, "scope": "Structural survey, not electrical validation or held-out accuracy",
              "source_sha256": {str(p.relative_to(UNIT)): digest(p) for p in sources},
              "canonical_sha256": {p.name: digest(p) for p in canonical_sources},
              "python": sys.version,
              "rename_signature": "kind, level, rule, members, roles, nets, all properties; group roles unordered; stack/paired branch order preserved; internal_nets remapped; stage references resolved structurally",
              "assumptions": {"model_types": MODEL_TYPES, "external_interfaces": INTERFACES,
                              "reference_names_map": "XML /mNAME to DUT XNAME; other names unchanged; fail on ambiguity"},
              "summary": {"total": len(rows), "analyzed": sum(r["status"] == "analyzed" for r in rows),
                          "rename_invariant": sum(r.get("rename_invariant", False) for r in rows),
                          "families": dict(Counter(r["family"] for r in rows)),
                          "reference_agreement": {k: dict(v) for k, v in totals.items()}}, "cases": rows}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps(result["summary"], indent=2))
    for row in rows:
        if row["status"] == "error":
            print(row["id"], row["error"])
    return int(any(r["status"] == "error" for r in rows))


if __name__ == "__main__":
    raise SystemExit(main())
