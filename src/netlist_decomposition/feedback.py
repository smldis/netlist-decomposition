"""Literal local feedback and passive signal attachments.

These extensions preserve connectivity without interpreting resistor values,
feedback sign, gain, operating state or intended application. Geometry runs in
the structure pass; relations to recognized stage interfaces run afterwards.
"""

from __future__ import annotations

from itertools import combinations

from netlist_decomposition import mos
from netlist_decomposition.context import _complete_mos_pins
from netlist_decomposition.engine import BlockCandidate, BlockIndex, BlockTag, CircuitGraph
from netlist_decomposition.passives import _primitives


_RULE = "Local feedback and passive signal relations"
_STAGES = {"amplification_stage", "amplification_stage_candidate"}


def _normal_pins(device):
    pins = _complete_mos_pins(device)
    return pins if pins is not None and len(set(pins.values())) == 3 else None


def resolve_feedback_geometry(graph: CircuitGraph, blocks: BlockIndex) -> None:
    """Retain two-resistor combining paths and two-MOS local feedback geometry.

    A combining path joins distinct nonrail endpoints at a nonrail junction.
    Additional junction branches are retained as context, not silently excluded
    or treated as an isolated averaging network. The two-MOS relation requires
    same known polarity, normal d/g/s terminals, a source output on one device,
    and its drain controlling another device whose drain is that output and
    source is the polarity-matching return rail. No stage or bias is inferred.
    """
    ports = frozenset(graph.circuit.pins)
    for left, right in combinations(_primitives(graph, "resistor"), 2):
        shared = set(left.ends) & set(right.ends)
        if len(shared) != 1:
            continue
        junction = next(iter(shared))
        first = next(net for net in left.ends if net != junction)
        second = next(net for net in right.ends if net != junction)
        if {junction, first, second} & graph.supply_nets:
            continue
        members = frozenset({left.name, right.name})
        other = tuple(pin for pin in graph.incidents(junction) if pin.device not in members)
        attached = tuple(dict.fromkeys(pin.device for pin in other))
        loading = "none" if not other else (
            "mos_gate_only" if all(pin.pin == "g" and mos.is_supported_mos(graph.devices[pin.device])
                                   for pin in other) else "other")
        blocks.add(BlockCandidate(
            "resistive_combining_network", members,
            (("branch_1", (left.name,)), ("branch_2", (right.name,)),
             ("junction_attached_devices", attached)),
            (("endpoint_1", first), ("endpoint_2", second), ("junction", junction)),
            (("scope", "two_branch_subnetwork"), ("junction_loading", loading),
             ("junction_scope", "port" if junction in ports else "undeclared"),
             ("weights", "unresolved"), ("operation", "unresolved")),
        ), rule=_RULE)

    normals = tuple((device, pins) for device in graph.devices.values()
                    if mos.mos_polarity(device) is not None
                    and (pins := _normal_pins(device)) is not None)
    for follower, first in normals:
        if {first["d"], first["s"]} & graph.supply_nets:
            continue
        for feedback, second in normals:
            if follower.name == feedback.name or not mos.same_polarity(follower, feedback):
                continue
            returns, opposite = ((graph.vss_nets, graph.vdd_nets) if follower.type == "nmos"
                                 else (graph.vdd_nets, graph.vss_nets))
            if (second["d"] != first["s"] or second["g"] != first["d"]
                    or second["s"] not in returns or second["s"] in opposite):
                continue
            blocks.add(BlockCandidate(
                "source_output_local_feedback", frozenset({follower.name, feedback.name}),
                (("source_output_device", (follower.name,)), ("feedback_device", (feedback.name,))),
                (("input", first["g"]), ("output", first["s"]),
                 ("feedback_node", first["d"]), ("return", second["s"])),
                (("mos_type", follower.type),
                 ("input_scope", "rail" if first["g"] in graph.supply_nets else
                  "port" if first["g"] in ports else "undeclared"), ("feed_state", "unresolved"),
                 ("operation", "unresolved")),
            ), rule=_RULE)


def _interfaces(graph: CircuitGraph, stage: BlockTag, prefix: str):
    """Only attach interfaces actually represented on the stage's MOS devices."""
    devices = tuple(graph.devices[name] for name in stage.members if name in graph.devices)
    if len(devices) != len(stage.members) or not devices:
        return ()
    result = []
    for name, net in stage.nets:
        if not name.startswith(prefix) or not net or net in graph.supply_nets:
            continue
        terminals = ("g",) if prefix == "in_" else ("d", "s")
        if any((pins := _complete_mos_pins(device)) is not None
               and any(pins[pin] == net for pin in terminals) for device in devices):
            result.append((name, net))
    return tuple(result)


def resolve_feedback_relations(graph: CircuitGraph, blocks: BlockIndex) -> None:
    """Attach combining paths and literal capacitors to supported stage ports.

    Capacitor connections remain separate from direct-wire stage routes. Each
    relation records the actual producer output and consumer input; neither DC
    continuity nor a transfer response is asserted. Stage ownership must be
    disjoint for this inter-stage interpretation, and the capacitor is external
    to both stages. A combining-network input attachment is not a closed loop.
    """
    stages = tuple(tag for tag in blocks if tag.kind in _STAGES)
    inputs = {stage.id: _interfaces(graph, stage, "in_") for stage in stages}
    outputs = {stage.id: _interfaces(graph, stage, "out_") for stage in stages}
    for network in blocks.of_kind("resistive_combining_network"):
        for stage in stages:
            if network.members & stage.members:
                continue
            for terminal, net in inputs[stage.id]:
                if net != network.net_for("junction"):
                    continue
                blocks.add(BlockCandidate(
                    "resistive_input_connection", network.members | stage.members,
                    (("resistors", tuple(network.devices_for("branch_1") + network.devices_for("branch_2"))),
                     ("stage", tuple(name for name in graph.devices if name in stage.members))),
                    network.nets + (("stage_input", net),),
                    (("network_tag", network.id), ("stage_tag", stage.id),
                     ("input_terminal", terminal), ("operation", "unresolved")),
                ), rule=_RULE)

    for capacitor in _primitives(graph, "capacitor"):
        for producer in stages:
            if capacitor.name in producer.members:
                continue
            for consumer in stages:
                if producer.members & consumer.members or capacitor.name in consumer.members:
                    continue
                for out_terminal, output in outputs[producer.id]:
                    for in_terminal, input_net in inputs[consumer.id]:
                        if output == input_net or set(capacitor.ends) != {output, input_net}:
                            continue
                        blocks.add(BlockCandidate(
                            "capacitor_signal_connection",
                            producer.members | consumer.members | {capacitor.name},
                            (("capacitor", (capacitor.name,)),
                             ("producer", tuple(name for name in graph.devices if name in producer.members)),
                             ("consumer", tuple(name for name in graph.devices if name in consumer.members))),
                            (("producer_output", output), ("consumer_input", input_net)),
                            (("producer_tag", producer.id), ("consumer_tag", consumer.id),
                             ("output_terminal", out_terminal), ("input_terminal", in_terminal),
                             ("connection", "capacitor"), ("operation", "unresolved")),
                        ), rule=_RULE)
