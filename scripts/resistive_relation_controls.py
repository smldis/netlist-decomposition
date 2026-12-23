"""Authored positive and counterexample controls for resistor relations.

Checks represented connectivity and preservation, not electrical operation.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import sys

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))

from spice_canonical.canonical_netlist import BlackBox, Circuit, Connection, Device  # noqa: E402
from netlist_decomposition import decompose, measurement_candidates  # noqa: E402
from recognition_corpus import renamed_match  # noqa: E402

RAILS = {"vdd_nets": ["hi"], "vss_nets": ["lo"]}


def transistor(name, kind, drain, gate, source, body=None):
    return Device(name, kind, tuple(Connection(pin, net) for pin, net in
                                   zip(("d", "g", "s", "b"), (drain, gate, source, body or source))))


def resistor(name, first, second, reverse=False):
    ends = (second, first) if reverse else (first, second)
    return Device(name, "resistor", tuple(Connection(pin, net) for pin, net in zip(("p", "n"), ends)))


def pinchange(device, pin, net):
    return replace(device, connections=tuple(replace(connection, net=net) if connection.pin == pin else connection
                                             for connection in device.connections))


def stage(kind, reverse=False):
    supply, ground = ("hi", "lo") if kind == "nmos" else ("lo", "hi")
    return (transistor("M1", kind, "a", "ip", "tail", ground),
            transistor("M2", kind, "b", "im", "tail", "separate_body"),
            transistor("MT", kind, "tail", "bias", ground, ground),
            resistor("R1", "a", supply, reverse), resistor("R2", "b", supply, reverse))


def coupled(kind):
    ground = "lo" if kind == "nmos" else "hi"
    return (transistor("M1", kind, "a", "ip", "s1", ground),
            transistor("M2", kind, "b", "im", "s2", "separate_body"),
            transistor("MT1", kind, "s1", "bias1", ground),
            transistor("MT2", kind, "s2", "bias2", ground), resistor("RE", "s1", "s2"))


def cases():
    for kind in ("nmos", "pmos"):
        ground, supply, other = ("lo", "hi", "pmos") if kind == "nmos" else ("hi", "lo", "nmos")
        for reverse in (False, True):
            yield dict(name=f"{kind}_resistor_stage_reversed_{reverse}", devices=stage(kind, reverse), stages=1, rails=2)
        base = stage(kind)
        yield dict(name=f"{kind}_mixed_load", devices=base[:-1] + (transistor("ML", other, "b", "load_bias", supply),),
                   stages=1, rails=1, composition="mixed_mos_resistor")
        yield dict(name=f"{kind}_parallel_load", devices=base + (resistor("R3", "a", supply),), stages=1, rails=3)
        yield dict(name=f"{kind}_mos_plus_resistor", devices=base + (
            transistor("ML1", other, "a", "load_bias", supply), transistor("ML2", other, "b", "load_bias", supply)),
                   stages=1, rails=2, composition="mixed_mos_resistor", attachment_minimum=4)
        yield dict(name=f"{kind}_shared_resistor_loads", devices=base + (
            transistor("M3", kind, "a", "ip2", "tail2", ground),
            transistor("M4", kind, "b", "im2", "tail2", ground),
            transistor("MT2", kind, "tail2", "bias2", ground)), stages=2, rails=2)
        yield dict(name=f"{kind}_missing_load_branch", devices=base[:-1], stages=0, rails=1)
        yield dict(name=f"{kind}_wrong_rail", devices=base[:3] + (resistor("R1", "a", ground), resistor("R2", "b", ground)), stages=0, rails=2)
        yield dict(name=f"{kind}_one_wrong_rail", devices=base[:-1] + (resistor("R2", "b", ground),), stages=0, rails=2)
        yield dict(name=f"{kind}_tail_resistor", devices=base[:3] + (resistor("R1", "tail", supply), resistor("R2", "tail", supply)), stages=0, rails=2)
        yield dict(name=f"{kind}_gate_resistor", devices=base[:3] + (resistor("R1", "ip", supply), resistor("R2", "im", supply)), stages=0, rails=2)
        yield dict(name=f"{kind}_boundary_tail", devices=base[:2] + base[3:], pins=("tail",), stages=1, rails=2)
        yield dict(name=f"{kind}_missing_tail", devices=base[:2] + base[3:], stages=0, rails=2)
        yield dict(name=f"{kind}_malformed_tail", devices=base[:2] + (
            replace(base[2], connections=base[2].connections + (Connection("d", "tail"),)), *base[3:]), stages=0, rails=2)
        ideal_tail = replace(resistor("IT", "tail", ground), type="isource")
        yield dict(name=f"{kind}_ideal_tail", devices=base[:2] + (ideal_tail,) + base[3:], stages=1, rails=2)
        yield dict(name=f"{kind}_opaque_ideal_tail", devices=base[:2] + (
            replace(ideal_tail, black_box=BlackBox("current_cell", "named")),) + base[3:], stages=0, rails=2)
        yield dict(name=f"{kind}_no_declared_rails", devices=base, rail_sets={}, stages=0, rails=0)
        yield dict(name=f"{kind}_ambiguous_rail_class", devices=base,
                   rail_sets={"vdd_nets": ["hi", "lo"], "vss_nets": ["lo", "hi"]}, stages=0, rails=2)
        for label, invalid in (
            ("missing", (Connection("p", "a"),)),
            ("duplicate", (Connection("p", "a"), Connection("p", supply))),
            ("extra", (Connection("p", "a"), Connection("n", supply), Connection("b", "extra"))),
            ("empty", (Connection("p", ""), Connection("n", supply))),
            ("short", (Connection("p", supply), Connection("n", supply))),
        ):
            yield dict(name=f"{kind}_malformed_load_{label}", devices=base[:3] + (replace(base[3], connections=invalid), base[4]), stages=0, rails=1)
        yield dict(name=f"{kind}_opaque_load", devices=base[:3] + (
            replace(base[3], black_box=BlackBox("unknown_resistor", "named")), base[4]), stages=0, rails=1)

        source = coupled(kind)
        yield dict(name=f"{kind}_coupled_separate_feeds", devices=source, coupling=1, paths=2, stages=0, rails=0)
        yield dict(name=f"{kind}_coupled_reversed_resistor", devices=source[:-1] + (resistor("RE", "s2", "s1"),), coupling=1, paths=2, stages=0, rails=0)
        yield dict(name=f"{kind}_coupled_one_feed", devices=source[:3] + source[4:], coupling=1, paths=1, stages=0, rails=0)
        yield dict(name=f"{kind}_coupled_no_feed", devices=source[:2] + source[4:], coupling=1, paths=0, stages=0, rails=0)
        yield dict(name=f"{kind}_coupled_boundary_feeds", devices=source[:2] + source[4:], pins=("s1", "s2"), coupling=1, paths=2, stages=0, rails=0)
        current = replace(resistor("I", "s1", ground), type="isource")
        yield dict(name=f"{kind}_coupled_ideal_feed", devices=source[:2] + (current,) + source[4:], coupling=1, paths=1, stages=0, rails=0)
        yield dict(name=f"{kind}_coupled_parallel_resistors", devices=source + (resistor("RE2", "s2", "s1"),), coupling=2, paths=4, stages=0, rails=0)
        yield dict(name=f"{kind}_coupled_series_resistors", devices=source[:-1] + (resistor("RE1", "s1", "middle"), resistor("RE2", "middle", "s2")), coupling=0, paths=0, stages=0, rails=0)
        yield dict(name=f"{kind}_coupled_source_on_rail", devices=(pinchange(source[0], "s", ground), *source[1:-1], resistor("RE", ground, "s2")), coupling=0, paths=0, stages=0, rails=1)
        yield dict(name=f"{kind}_coupled_mixed_polarity", devices=(replace(source[0], type=other), *source[1:]), coupling=0, paths=0, stages=0, rails=0)
        yield dict(name=f"{kind}_coupled_unknown_polarity", devices=(replace(source[0], type="mosfet"), *source[1:]), coupling=0, paths=0, stages=0, rails=0)
        for label, pin, net in (("diode", "g", "a"), ("cross_gate", "g", "b"), ("cross_source", "g", "s2"),
                                ("same_drain", "d", "b"), ("same_gate", "g", "im"), ("empty", "s", "")):
            yield dict(name=f"{kind}_coupled_{label}", devices=(pinchange(source[0], pin, net), *source[1:]), coupling=0, paths=0, stages=0, rails=0)
        yield dict(name=f"{kind}_coupled_duplicate_source", devices=(replace(source[0], connections=source[0].connections + (Connection("s", "s1"),)), *source[1:]), coupling=0, paths=0, stages=0, rails=0)
        yield dict(name=f"{kind}_coupled_opaque_resistor", devices=source[:-1] + (replace(source[-1], black_box=BlackBox("unknown_resistor", "named")),), coupling=0, paths=0, stages=0, rails=0)
        yield dict(name=f"{kind}_coupled_malformed_feed", devices=source[:2] + (
            replace(source[2], connections=source[2].connections + (Connection("d", "s1"),)), source[3], source[4]), coupling=1, paths=1, stages=0, rails=0)
    yield dict(name="resistor_between_rails", devices=(resistor("R", "hi", "lo"),), stages=0, rails=2)


def run():
    checks, rows = [], []

    def check(name, condition, detail=None):
        checks.append({"name": name, "passed": bool(condition), **({"detail": detail} if detail is not None else {})})

    for case in cases():
        name = case["name"]
        rails = case.get("rail_sets", RAILS)
        circuit = Circuit(name, case.get("pins", ()), case["devices"])
        tags = decompose(circuit, **rails)
        by_id = {tag.id: tag for tag in tags}
        stages = [tag for tag in tags if dict(tag.properties).get("recognition") == "automatic_current_path_resistor_load"]
        coupling = [tag for tag in tags if tag.kind == "resistor_coupled_input"]
        paths = [tag for tag in tags if tag.kind == "resistor_coupled_input_path"]
        rail_tags = [tag for tag in tags if tag.kind == "rail_connected_resistor"]
        attachments = [tag for tag in tags if tag.kind == "stage_resistor_attachment"]
        selected = [*stages, *coupling, *paths, *rail_tags, *attachments]
        check(name + "/counts", (len(stages), len(coupling), len(paths), len(rail_tags)) == (
            case["stages"], case.get("coupling", 0), case.get("paths", 0), case["rails"]),
            {"stages": len(stages), "coupled_inputs": len(coupling), "source_paths": len(paths), "rail_resistors": len(rail_tags)})
        check(name + "/rename", renamed_match(circuit, tags, rails))
        check(name + "/unresolved_operation", all(dict(tag.properties).get("operation") == "unresolved" for tag in selected))
        check(name + "/valid_references", all(value in by_id for tag in selected for key, value in tag.properties if key.endswith("_tag")))
        check(name + "/no_shared_source_promotion", all(not ({"M1", "M2"} <= tag.members) for tag in tags
              if coupling and tag.kind in {"differential_pair", "differential_input"}))
        for tag in rail_tags:
            device = next(device for device in circuit.devices if device.name in tag.members)
            check(name + f"/{tag.id}/terminal_orientation", tag.net_for("positive") == dict((c.pin, c.net) for c in device.connections)["p"]
                  and tag.net_for("negative") == dict((c.pin, c.net) for c in device.connections)["n"])
        for tag in stages:
            check(name + f"/{tag.id}/complete_loads", all(tag.devices_for(f"load_{role}") for role, net in tag.nets if role.startswith("out_")))
            check(name + f"/{tag.id}/composition", dict(tag.properties)["load_composition"] == case.get("composition", "resistor"))
            check(name + f"/{tag.id}/ownership", not (set(tag.devices_for("feeding_devices")) & set(tag.devices_for("load"))))
            options = [option for option in measurement_candidates(tags) if tag.id in option.evidence]
            check(name + f"/{tag.id}/measurement_options", len(options) == 2)
        if stages:
            check(name + "/neutral_attachments", len(attachments) >= case.get("attachment_minimum", len(rail_tags)))
        for tag in paths:
            relation = by_id[dict(tag.properties)["input_tag"]]
            branch = dict(tag.properties)["branch"]
            check(name + f"/{tag.id}/separate_source", tag.net_for("source") == relation.net_for(f"source_{branch}")
                  and len(tag.devices_for("input_device")) == 1)
        rows.append({"name": name, "canonical_circuit": asdict(circuit), "rails": rails,
                     "interpretations": [{**asdict(tag), "members": sorted(tag.members)} for tag in selected]})
    sources = [Path(__file__), UNIT / "scripts/recognition_corpus.py", *sorted((UNIT / "src/netlist_decomposition").glob("*.py"))]
    return {"scope": "Authored resistor-source/load controls, no simulation or electrical qualification", "python": sys.version,
            "source_sha256": {str(path.relative_to(UNIT)): hashlib.sha256(path.read_bytes()).hexdigest() for path in sources},
            "circuits": rows, "checks": checks, "passed": sum(check["passed"] for check in checks), "total": len(checks)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(f"{result['passed']}/{result['total']} resistor-relation controls pass; {args.output}")
    for check in result["checks"]:
        if not check["passed"]:
            print("FAILED", check["name"], check.get("detail", ""))
    return int(result["passed"] != result["total"])


if __name__ == "__main__":
    raise SystemExit(main())
