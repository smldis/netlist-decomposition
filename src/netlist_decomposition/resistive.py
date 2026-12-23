"""Resistor-mediated input geometry with separately represented source feeds.

A one-resistor source connection is neither a literal shared source nor proof
of matched devices, resistor value, fixed bias, degeneration strength or gain.
Feed observations remain separate per source and retain their controls.
"""

from __future__ import annotations

from itertools import combinations

from netlist_decomposition import mos
from netlist_decomposition.bias import _stack_views
from netlist_decomposition.engine import BlockCandidate, BlockIndex, CircuitGraph
from netlist_decomposition.passives import _primitives


def complete_mos_terminals(device):
    """Return unambiguous d/g/s bindings without imposing body equality."""
    pins = {}
    for pin in ("d", "g", "s"):
        bindings = [connection.net for connection in device.connections if connection.pin == pin]
        if len(bindings) != 1 or not bindings[0]:
            return None
        pins[pin] = bindings[0]
    return pins


def resolve_resistor_coupled_inputs(graph: CircuitGraph, blocks: BlockIndex) -> None:
    """Expose source-coupled inputs and each automatic branch feed independently.

    All six drain/gate/source nets must be distinct, both polarities known and
    equal, and both sources outside declared rails. Exactly one *represented
    primitive* resistor is each witness; parallel resistors yield separate
    witnesses, without claiming the absence of other coupling paths.
    """
    resistors = _primitives(graph, "resistor")
    if not resistors:
        return
    normals = tuple(device for device in graph.mos_devices()
                    if mos.mos_polarity(device) is not None
                    and (pins := complete_mos_terminals(device)) is not None
                    and len(set(pins.values())) == 3)
    stacks = _stack_views(graph, blocks)
    ports = frozenset(graph.circuit.pins)
    for first, second in combinations(normals, 2):
        if not mos.same_polarity(first, second):
            continue
        left, right = complete_mos_terminals(first), complete_mos_terminals(second)
        assert left is not None and right is not None
        if (len(set(left.values()) | set(right.values())) != 6
                or {left["s"], right["s"]} & graph.supply_nets):
            continue
        for resistor in resistors:
            if set(resistor.ends) != {left["s"], right["s"]}:
                continue
            names = (first.name, second.name)
            members = frozenset((*names, resistor.name))
            props = (("recognition", "single_primitive_resistor_source_coupling"),
                     ("mos_type", first.type), ("operation", "unresolved"))
            candidate = BlockCandidate(
                "resistor_coupled_input", members,
                (("inputs", names), ("coupling_resistor", (resistor.name,))),
                tuple((f"{role}_{i}", pins[terminal]) for i, pins in enumerate((left, right), 1)
                      for role, terminal in (("in", "g"), ("out", "d"), ("source", "s"))), props)
            blocks.add(candidate, rule="Primitive resistor source coupling")
            relation = next(tag for tag in blocks.of_kind("resistor_coupled_input")
                            if tag.members == members and tag.roles == candidate.roles)

            for branch, (device, pins) in enumerate(((first, left), (second, right)), 1):
                source = pins["s"]

                def emit(mechanism, feeding=(), nets=(), properties=(), ordered=()):
                    roles = (("input_device", (device.name,)),
                             ("feeding_devices", tuple(feeding)))
                    if ordered:
                        roles += (("ordered_devices", tuple(ordered)),)
                    blocks.add(BlockCandidate(
                        "resistor_coupled_input_path", frozenset((device.name, *feeding)), roles,
                        (("source", source), *nets),
                        (("input_tag", relation.id), ("branch", str(branch)),
                         ("mechanism", mechanism), ("mos_type", device.type),
                         ("operation", "unresolved"), *properties)),
                        rule="Automatic resistor-coupled input feed")

                for stack in stacks:
                    if (stack.doping != mos.mos_polarity(device) or stack.drain != source
                            or stack.members & members
                            or any(complete_mos_terminals(graph.devices[name]) is None
                                   for name in stack.names)):
                        continue
                    nets = [("return", stack.source)]
                    properties = []
                    for i, gate in enumerate(stack.gates, 1):
                        key = f"control_{i}"
                        nets.append((key, gate))
                        gate_only = all(pin.pin == "g" and mos.is_supported_mos(graph.devices[pin.device])
                                        for pin in graph.incidents(gate))
                        properties += [(f"{key}_connection", "gate_only" if gate_only else "connected"),
                                       (f"{key}_scope", "port" if gate in ports else "undeclared")]
                    emit("mos_stack", stack.names, tuple(nets), tuple(properties), stack.names)
                for current in _primitives(graph, "isource"):
                    if source not in current.ends:
                        continue
                    terminals = {pin.pin: pin.net for pin in graph.devices[current.name].connections}
                    other = next(net for net in current.ends if net != source)
                    emit("ideal_current_source", (current.name,),
                         (("return", other), ("positive", terminals["p"]), ("negative", terminals["n"])))
                if source in ports:
                    emit("boundary_terminal")
