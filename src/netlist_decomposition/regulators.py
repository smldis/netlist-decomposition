"""Conditional output/feedback and compensation interpretations.

A stage-driven supply transistor is first a neutral connection. Only an
explicit feedback path to a differential root, with a newly validated amplifier
route, supports pass-device and regulator-loop candidates. This does not prove
negative feedback, regulation, dropout, stability, or exclusive application.
"""

from __future__ import annotations

from netlist_decomposition.engine import BlockCandidate, BlockIndex, BlockTag, CircuitGraph
from netlist_decomposition.signal_paths import stage_routes


_RULE = "Output and feedback composition"


def _put(blocks: BlockIndex, candidate: BlockCandidate) -> BlockTag:
    blocks.add(candidate, rule=_RULE)
    return next(tag for tag in blocks.of_kind(candidate.kind)
                if BlockIndex._key(tag) == BlockIndex._key(candidate))


def _stages(blocks: BlockIndex) -> tuple[BlockTag, ...]:
    return blocks.of_kind("amplification_stage") + blocks.of_kind("amplification_stage_candidate")


def _driven_mos(graph: CircuitGraph, blocks: BlockIndex) -> None:
    for transistor in blocks.of_kind("normal_transistor"):
        name = transistor.devices_for("device")[0]
        device = graph.devices[name]
        drain, gate, source = (graph.pin_net(device, pin) for pin in ("d", "g", "s"))
        if device.type == "pmos" and source in graph.vdd_nets:
            supply, output, configuration = source, drain, "pmos_common_source"
        elif device.type == "nmos" and drain in graph.vdd_nets:
            supply, output, configuration = drain, source, "nmos_source_follower"
        else:
            continue
        if not output or not gate or output in graph.supply_nets or gate in graph.supply_nets:
            continue
        for stage in _stages(blocks):
            if name in stage.members or gate not in {net for key, net in stage.nets if key.startswith("out_")}:
                continue
            _put(blocks, BlockCandidate(
                "driven_rail_mos", frozenset({name}),
                (("device", (name,)), ("driver", tuple(sorted(stage.members)))),
                (("supply", supply), ("output", output), ("control", gate)),
                (("driver_tag", stage.id), ("configuration", configuration),
                 ("operation", "unresolved")),
            ))


def _output_loads(graph: CircuitGraph, output: str, return_net: str):
    """Literal direct attachments only; opaque or series loads remain unbound."""
    roles = {"load_capacitors": [], "load_resistors": [], "load_current_sources": []}
    kinds = {"capacitor": "load_capacitors", "resistor": "load_resistors", "isource": "load_current_sources"}
    for device in graph.devices.values():
        if device.type not in kinds or device.black_box is not None or len(device.connections) != 2:
            continue
        if {c.pin for c in device.connections} != {"p", "n"}:
            continue
        if {c.net for c in device.connections} == {output, return_net}:
            roles[kinds[device.type]].append(device.name)
    return tuple((role, tuple(names)) for role, names in roles.items())


def _feedback_loops(graph: CircuitGraph, blocks: BlockIndex) -> None:
    stages = _stages(blocks)
    by_id = {tag.id: tag for tag in stages}
    for driven in blocks.of_kind("driven_rail_mos"):
        driver = by_id[dict(driven.properties)["driver_tag"]]
        supply, output, control = (driven.net_for(key) for key in ("supply", "output", "control"))
        for root in stages:
            inputs = tuple(dict.fromkeys(net for key, net in root.nets if key.startswith("in_")))
            if len(inputs) != 2 or root.members & driven.members:
                continue
            feedback_paths: list[tuple[str, str, BlockTag | None]] = []
            for sense in inputs:
                if sense == output:
                    feedback_paths.extend((sense, ground, None) for ground in sorted(graph.vss_nets))
                feedback_paths.extend((sense, divider.net_for("return") or "", divider)
                                      for divider in blocks.of_kind("resistive_divider_candidate")
                                      if divider.net_for("input") == output and divider.net_for("tap") == sense)
            for sense, ground, divider in feedback_paths:
                reference = next(net for net in inputs if net != sense)
                # Reference may share a declared rail, e.g. a ratiometric target.
                if (ground == supply or control in {reference, sense, ground}
                        or reference == output or sense in graph.supply_nets):
                    continue
                feedback_devices = divider.members if divider else frozenset()
                for path in stage_routes(graph, blocks, root, driver,
                                         excluded=driven.members | feedback_devices):
                    amplifier = frozenset(n for stage in path for n in stage.members)
                    if divider is None and not any(
                        pin.device in amplifier and pin.pin in {"d", "s"}
                        for pin in graph.incidents(ground)
                    ):
                        continue
                    feedback_kind = "resistive_divider" if divider else "direct"
                    shared_nets = (("supply", supply), ("output", output), ("control", control),
                                   ("feedback", sense), ("reference", reference), ("return", ground))
                    evidence = (("driven_mos_tag", driven.id), ("root_stage_tag", root.id),
                                ("driver_tag", driver.id), ("feedback_kind", feedback_kind),
                                ("return_basis", "divider_connection" if divider else "amplifier_rail_incidence"),
                                ("operation", "unresolved"))
                    if divider:
                        tap = dict(divider.properties)
                        evidence += (("feedback_network_tag", divider.id),
                                     ("feedback_tap_loading", tap["tap_loading"]),
                                     ("feedback_tap_scope", tap["tap_scope"]))
                    pass_tag = _put(blocks, BlockCandidate(
                        "pass_device_candidate", driven.members,
                        (("device", driven.devices_for("device")),), shared_nets, evidence,
                    ))
                    path_refs = tuple((f"stage_path_{i}_tag", stage.id) for i, stage in enumerate(path, 1))
                    # These attachments are context; they do not join the owned
                    # amplifier/pass/feedback member set or imply load intent.
                    loads = _output_loads(graph, output, ground)
                    _put(blocks, BlockCandidate(
                        "regulator_loop_candidate", amplifier | driven.members | feedback_devices,
                        (("pass_device", driven.devices_for("device")),
                         ("amplifier_devices", tuple(sorted(amplifier))),
                         ("feedback_resistors", tuple(sorted(feedback_devices))), *loads),
                        shared_nets,
                        ((*evidence, ("pass_tag", pass_tag.id), *path_refs,
                          ("feedback_sign", "unresolved"), ("reference_role", "comparison_input"))),
                    ))


def _compensation_context(graph: CircuitGraph, blocks: BlockIndex) -> None:
    stages = _stages(blocks)
    for branch in blocks.of_kind("series_rc"):
        first = [t for t in stages if branch.net_for("resistor_end") in
                 {net for key, net in t.nets if key.startswith("out_")}]
        second = [t for t in stages if branch.net_for("capacitor_end") in
                  {net for key, net in t.nets if key.startswith("out_")}]
        for left in first:
            for right in second:
                if left.members & right.members:
                    continue
                routes = (*stage_routes(graph, blocks, left, right, excluded=branch.members),
                          *stage_routes(graph, blocks, right, left, excluded=branch.members))
                for path in routes:
                    _put(blocks, BlockCandidate(
                        "compensation_network_candidate", branch.members, branch.roles, branch.nets,
                        (("series_rc_tag", branch.id), ("resistor_stage_tag", left.id),
                         ("capacitor_stage_tag", right.id),
                         *((f"stage_path_{i}_tag", t.id) for i, t in enumerate(path, 1)),
                         ("mechanism", "series_rc_between_stage_outputs"),
                         ("operation", "unresolved")),
                    ))


def resolve_output_relations(graph: CircuitGraph, blocks: BlockIndex) -> None:
    """Relate recognized stages to rail MOS devices, feedback and passive paths.

    Feedback is literal wire identity or a recognized primitive two-resistor
    path to a declared return. Sources, opaque wrappers and arbitrary passives
    are not treated as wires. A neutral rail-device match alone never becomes
    a regulator. Even a closed candidate loop leaves its sign, reference
    generation, application and electrical behavior unresolved.
    """
    _driven_mos(graph, blocks)
    _feedback_loops(graph, blocks)
    _compensation_context(graph, blocks)
