"""Authored controls and two development-source checks for neutral context.

Synthetic stage witnesses isolate the context pass from stage recognition.
The real-source checks select only the already surveyed vcomp amplifier and
bandgap definitions, never reserved definitions. No electrical simulation.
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
from netlist_decomposition import decompose  # noqa: E402
from netlist_decomposition.context import resolve_control_context  # noqa: E402
from netlist_decomposition.engine import BlockCandidate, BlockIndex, CircuitGraph  # noqa: E402
from recognition_corpus import prepare, renamed_match, signature  # noqa: E402

KINDS = {"stage_control_context", "control_rail_connection", "unresolved_device_context"}
RAILS = {"vdd_nets": ["vdd"], "vss_nets": ["0"]}


def transistor(name, drain, gate, source, kind="nmos", bulk="0"):
    return Device(name, kind, tuple(Connection(pin, net) for pin, net in
                                   zip(("d", "g", "s", "b"), (drain, gate, source, bulk))))


def opaque(name="X", pins=(("1", "ctrl"),), kind="cell", cell="unavailable"):
    return Device(name, kind, tuple(Connection(*pin) for pin in pins),
                  black_box=BlackBox(cell, "positional"))


def fixture(name, *, load=None, extra=(), pins=(), rails=None, members=(), inputs=None,
            expected_links=(), unresolved=(), associated=(), neighbors=(), scope="undeclared",
            connection="gate_only", rail="none", diode=(), controlled=("ML",), stage=True):
    signal = transistor("MI", "out", "input", "0")
    load = load or transistor("ML", "out", "ctrl", "vdd", "pmos", "vdd")
    circuit = Circuit(name, pins, (signal, load, *extra))
    seed = BlockCandidate("amplification_stage_candidate", frozenset({"MI", "ML", *members}),
                          nets=tuple(inputs or (("in_1", "input"), ("out_1", "out"))),
                          properties=(("operation", "unresolved"),))
    return dict(name=name, circuit=circuit, stages=(seed,) if stage else (),
                rails=RAILS if rails is None else rails, links=expected_links,
                unresolved=unresolved, associated=associated, neighbors=neighbors,
                scope=scope, connection=connection, rail=rail, diode=diode, controlled=controlled)


def cases():
    yield fixture("undeclared_gate_only")
    yield fixture("declared_control", pins=("ctrl",), scope="port")
    yield fixture("shared_gate_group", extra=(transistor("ML2", "out2", "ctrl", "vdd", "pmos"),),
                  members=("ML2",), controlled=("ML", "ML2"))
    for kind in ("nmos", "pmos", "mosfet"):
        for terminal in ("d", "s"):
            for target, rail_kind in (("vdd", "high"), ("0", "return")):
                ends = ("ctrl", target) if terminal == "d" else (target, "ctrl")
                yield fixture(f"rail_{kind}_{terminal}_{rail_kind}",
                              extra=(transistor("MC", ends[0], "enable", ends[1], kind),),
                              connection="connected", expected_links=(("MC", "ctrl", target, "enable", terminal, rail_kind),))
    canonical_link = transistor("MC", "ctrl", "enable", "0")
    yield fixture("both_rail_declarations", extra=(canonical_link,), connection="connected",
                  rails={"vdd_nets": ["vdd", "0"], "vss_nets": ["0"]},
                  expected_links=(("MC", "ctrl", "0", "enable", "d", "both"),))
    for label, rails in (("no_rails", {}), ("wrong_rail", {"vss_nets": ["unrelated"]})):
        yield fixture(label, extra=(canonical_link,), connection="connected", rails=rails)
    for label, device in (
        ("output_only_rail_mos", transistor("MC", "out", "enable", "0")),
        ("gate_only_rail_contact", transistor("MC", "ctrl", "vdd", "remote")),
        ("bulk_only_rail_contact", transistor("MC", "ctrl", "enable", "remote")),
        ("shorted_channel", transistor("MC", "ctrl", "enable", "ctrl")),
    ):
        yield fixture(label, extra=(device,), connection="gate_only" if label.startswith("output") else "connected")
    for pin in ("d", "g", "s"):
        malformed = replace(canonical_link, connections=tuple(c for c in canonical_link.connections if c.pin != pin))
        yield fixture("missing_" + pin, extra=(malformed,), connection="gate_only" if pin == "d" else "connected")
        duplicate = replace(canonical_link, connections=canonical_link.connections + (Connection(pin, "another"),))
        yield fixture("duplicate_" + pin, extra=(duplicate,), connection="connected")
    yield fixture("empty_gate", extra=(replace(canonical_link, connections=tuple(
        replace(c, net="") if c.pin == "g" else c for c in canonical_link.connections)),), connection="connected")
    yield fixture("self_gated_rail_connection", extra=(transistor("MC", "ctrl", "ctrl", "0"),),
                  connection="connected", expected_links=(("MC", "ctrl", "0", "ctrl", "d", "return"),))
    diode = transistor("ML", "ctrl", "ctrl", "vdd", "pmos")
    yield fixture("diode_load", load=diode, connection="connected", diode=("ML",),
                  expected_links=(("ML", "ctrl", "vdd", "ctrl", "d", "high"),))
    yield fixture("ambiguous_diode_drain", load=replace(diode, connections=diode.connections + (Connection("d", "elsewhere"),)),
                  connection="connected")
    yield fixture("source_tied_gate", load=transistor("ML", "out", "ctrl", "ctrl", "pmos"), connection="connected")
    for label, rails, rail in (("high", {"vdd_nets": ["ctrl"]}, "high"),
                               ("return", {"vss_nets": ["ctrl"]}, "return"),
                               ("both", {"vdd_nets": ["ctrl"], "vss_nets": ["ctrl"]}, "both")):
        yield fixture("control_is_rail_" + label, rails=rails, rail=rail)
    yield fixture("opaque_control_neighbor", extra=(opaque(),), connection="connected",
                  unresolved=("X",), associated=("X",), neighbors=("X",))
    yield fixture("unresolved_control_neighbor", extra=(Device("Q", "unresolved", (Connection("g", "ctrl"),)),),
                  connection="connected", unresolved=("Q",), associated=("Q",), neighbors=("Q",))
    mapped = replace(canonical_link, black_box=BlackBox("mapped_mos", "named"))
    yield fixture("mapped_mos_is_supported", extra=(mapped,), connection="connected",
                  expected_links=(("MC", "ctrl", "0", "enable", "d", "return"),))
    yield fixture("opaque_output_neighbor", extra=(opaque(pins=(("output", "out"),)),),
                  unresolved=("X",), associated=("X",))
    yield fixture("opaque_signal_input_neighbor", extra=(opaque(pins=(("input", "input"),)),),
                  unresolved=("X",), associated=("X",))
    yield fixture("opaque_rail_only", extra=(opaque(pins=(("p", "vdd"), ("n", "0"))),), unresolved=("X",))
    yield fixture("opaque_unrelated", extra=(opaque(pins=(("1", "remote"),)),), unresolved=("X",))
    yield fixture("opaque_unlocated", extra=(opaque(pins=()),), unresolved=("X",))
    yield fixture("unresolved_unlocated", extra=(Device("Q", "unresolved", ()),), unresolved=("Q",))
    yield fixture("unresolved_empty_net", extra=(Device("Q", "unresolved", (Connection("unknown", ""),)),), unresolved=("Q",))
    yield fixture("opaque_primitive_wrapper", extra=(opaque(kind="resistor"),), connection="connected",
                  unresolved=("X",), associated=("X",), neighbors=("X",))
    yield fixture("signal_input_not_secondary", inputs=(("in_1", "input"), ("in_2", "ctrl"), ("out_1", "out")),
                  controlled=())
    yield fixture("no_stage_no_local_context", extra=(opaque(), canonical_link), stage=False,
                  unresolved=("X",), controlled=())
    both = fixture("separate_stage_witnesses", extra=(opaque(),), connection="connected",
                   unresolved=("X",), associated=("X",), neighbors=("X",))
    both["stages"] += (replace(both["stages"][0], kind="amplification_stage"),)
    yield both


def resolve(circuit, rails, stages):
    blocks = BlockIndex()
    for stage in stages:
        blocks.add(stage, rule="Authored stage witness")
    prior = blocks.as_tuple()
    graph = CircuitGraph(circuit, **rails)
    resolve_control_context(graph, blocks)
    return graph, blocks, prior


def renamed(case, tags):
    circuit, rails, stages = (case[key] for key in ("circuit", "rails", "stages"))
    devices = {d.name: f"D{i}" for i, d in enumerate(circuit.devices)}
    names = dict.fromkeys(c.net for d in circuit.devices for c in d.connections if c.net)
    names.update(dict.fromkeys(circuit.pins))
    names.update(dict.fromkeys(net for group in rails.values() for net in group))
    nets = {net: f"N{i}" for i, net in enumerate(names)}
    nets[""] = ""  # Preserve malformed missing-net evidence, rather than repairing it.
    other = replace(circuit, pins=tuple(nets[n] for n in circuit.pins), devices=tuple(
        replace(d, name=devices[d.name], connections=tuple(replace(c, net=nets[c.net]) for c in d.connections))
        for d in circuit.devices))
    seeds = tuple(replace(s, members=frozenset(devices[n] for n in s.members),
                          roles=tuple((r, tuple(devices[n] for n in ns)) for r, ns in s.roles),
                          nets=tuple((r, nets[n]) for r, n in s.nets)) for s in stages)
    _, result, _ = resolve(other, {k: [nets[n] for n in ns] for k, ns in rails.items()}, seeds)
    return signature(tags) == signature(result, {v: k for k, v in devices.items()}, {v: k for k, v in nets.items()})


def serial(tag):
    return {**asdict(tag), "members": sorted(tag.members)}


def run():
    checks, rows = [], []

    def check(name, passed, detail=None):
        checks.append({"name": name, "passed": bool(passed), **({"detail": detail} if detail is not None else {})})

    for case in cases():
        name, circuit, rails = (case[key] for key in ("name", "circuit", "rails"))
        graph, blocks, prior = resolve(circuit, rails, case["stages"])
        contexts = blocks.of_kind("stage_control_context")
        links = blocks.of_kind("control_rail_connection")
        boundaries = blocks.of_kind("unresolved_device_context")
        expected_count = len(case["stages"]) if case["controlled"] else 0
        check(name + "/grouped_controls", len(contexts) == expected_count and all(
            t.members == frozenset(case["controlled"]) and t.devices_for("controlled_devices") == case["controlled"]
            and t.devices_for("diode_connected_devices") == case["diode"] and t.nets == (("control", "ctrl"),)
            for t in contexts))
        check(name + "/scope_and_incidence", all(dict(t.properties) == {
            "stage_tag": prior[i].id, "scope": case["scope"], "connection": case["connection"],
            "rail": case["rail"], "operation": "unresolved"} for i, t in enumerate(contexts)))
        check(name + "/literal_neighbors", all(set(t.devices_for("attached_devices"))
            == {p.device for p in graph.incidents("ctrl")} and t.devices_for("unresolved_neighbors") == case["neighbors"]
            for t in contexts))
        observed_links = [(next(iter(t.members)), t.net_for("control"), t.net_for("rail"), t.net_for("gate"),
                           dict(t.properties)["control_terminal"], dict(t.properties)["rail_kind"]) for t in links]
        check(name + "/rail_witnesses", sorted(observed_links) == sorted(case["links"] * len(case["stages"])), observed_links)
        by_id = {t.id: t for t in blocks}
        check(name + "/actual_context_references", all(
            (context := by_id.get(dict(t.properties)["control_context_tag"])) in contexts
            and dict(context.properties)["stage_tag"] == dict(t.properties)["stage_tag"]
            and context.net_for("control") == t.net_for("control") and t.devices_for("device") == tuple(t.members)
            and dict(t.properties)["rail_terminal"] == ("s" if dict(t.properties)["control_terminal"] == "d" else "d")
            for t in links))
        check(name + "/boundary_members", {n for t in boundaries for n in t.members} == set(case["unresolved"]))
        for boundary in boundaries:
            device = graph.devices[next(iter(boundary.members))]
            props = dict(boundary.properties)
            refs = [value for key, value in boundary.properties if key.endswith("_tag")]
            expected_refs = [t.id for t in prior] if device.name in case["associated"] else []
            check(name + "/boundary_" + device.name, boundary.nets == tuple((p.pin, p.net) for p in device.connections)
                  and props["scope"] == "circuit" and props["device_type"] == device.type
                  and props["location"] == ("represented" if any(p.net for p in device.connections) else "unlocated")
                  and props.get("cell") == (device.black_box.cell if device.black_box else None)
                  and refs == expected_refs and props.get("association_basis")
                  == ("shared_nonrail_incidence" if expected_refs else None))
        check(name + "/prior_evidence_preserved", blocks.as_tuple()[:len(prior)] == prior)
        snapshot = blocks.as_tuple()
        resolve_control_context(graph, blocks)
        check(name + "/idempotent", blocks.as_tuple() == snapshot)
        check(name + "/rename", renamed(case, snapshot))
        check(name + "/neutral_level_four", all(t.level == 4 for t in snapshot[len(prior):]) and all(
            not {"shutdown", "digital", "fixed_bias", "enabled", "conducting"} & dict(t.properties).keys()
            for t in snapshot[len(prior):]))
        rows.append({"name": name, "canonical_circuit": asdict(circuit), "rails": rails,
                     "context": [serial(t) for t in snapshot[len(prior):]]})

    source_rows = []
    manifest = UNIT / "evaluation/additional-cases.json"
    selected = {"additional/infineon-vcomp-amplifier", "additional/infineon-bandgap"}
    for case in json.loads(manifest.read_text())["cases"]:
        if case["id"] not in selected:
            continue
        path = UNIT / case["path"]
        check(case["id"] + "/pinned_source", hashlib.sha256(path.read_bytes()).hexdigest() == case["expected_sha256"])
        circuit, evidence = prepare(path, case)
        rails = {key: case[key] for key in ("vdd_nets", "vss_nets")}
        tags = decompose(circuit, **rails)
        stages = [t for t in tags if t.kind == "amplification_stage_candidate"]
        contexts = [t for t in tags if t.kind == "stage_control_context"]
        boundaries = [t for t in tags if t.kind == "unresolved_device_context"]
        check(case["id"] + "/rename", renamed_match(circuit, tags, rails))
        check(case["id"] + "/not_truncated", not evidence["truncated"])
        if case["id"].endswith("vcomp-amplifier"):
            check(case["id"] + "/load_controls", len(stages) == 1 and
                  {t.net_for("control"): set(t.devices_for("controlled_devices")) for t in contexts} == {
                      "enable_n_mv": {"MN0", "MP11"}, "enable_p_mv": {"MP0"}, "vmirrp": {"MP9", "MP10"}})
            check(case["id"] + "/mirror_gate_rail_connection", any(
                t.kind == "control_rail_connection" and t.members == {"MP0"}
                and dict(t.nets) == {"control": "vmirrp", "rail": "inh_hsup", "gate": "enable_p_mv"} for t in tags))
            expected_boundaries = {"XD2/Q1"}
        else:
            root = next((t for t in stages if {"M85", "M58"} <= t.members), None)
            later = next((t for t in stages if t.members == {"M69", "M76", "M90"}), None)
            check(case["id"] + "/root_load_cascode_feed_controls", root is not None and
                  {t.net_for("control") for t in contexts if dict(t.properties)["stage_tag"] == root.id}
                  == {"net011", "net064", "net077", "net078"})
            check(case["id"] + "/later_controls_and_actual_output", later is not None and
                  later.net_for("out_1") == "net069" and
                  {t.net_for("control") for t in contexts if dict(t.properties)["stage_tag"] == later.id} == {"net011", "net064"})
            expected_boundaries = {"Q0", "Q1", "Q2", "Q3"}
        check(case["id"] + "/unlocated_boundaries_not_attached", {n for t in boundaries for n in t.members}
              == expected_boundaries and all(not t.nets and dict(t.properties)["location"] == "unlocated"
              and not any(key.endswith("_tag") for key, value in t.properties) for t in boundaries)
              and all(not t.devices_for("unresolved_neighbors") for t in contexts))
        source_rows.append({"id": case["id"], "source": case["source"], "input_sha256": evidence["input_sha256"],
                            "context": [serial(t) for t in tags if t.kind in KINDS]})
    check("exact_two_development_sources", {row["id"] for row in source_rows} == selected)
    sources = [Path(__file__), UNIT / "scripts/recognition_corpus.py", manifest,
               *sorted((UNIT / "src/netlist_decomposition").glob("*.py"))]
    return {"scope": "Synthetic context controls plus two already surveyed development sources; literal incidence only, no simulation or reserve evaluation",
            "python": sys.version, "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
            "circuits": rows, "source_cases": source_rows, "checks": checks,
            "passed": sum(c["passed"] for c in checks), "total": len(checks)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"{result['passed']}/{result['total']} context controls pass; {args.output}")
    for check in result["checks"]:
        if not check["passed"]:
            print("FAILED", check["name"], check.get("detail", ""))
    return 0 if result["passed"] == result["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
