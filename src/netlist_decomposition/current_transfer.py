"""Neutral drain-to-source current-path composition for resistor-coupled inputs.

The terminal orientation is literal. A pair attached to each input drain is
not a multiplier, an amplifier or a fixed-current commutator. Feed witnesses
are selected separately, remain device-disjoint and retain their controls.
"""

from __future__ import annotations

from itertools import combinations, product

from netlist_decomposition import mos
from netlist_decomposition.engine import BlockCandidate, BlockIndex, BlockTag, CircuitGraph
from netlist_decomposition.passives import _primitives
from netlist_decomposition.resistive import complete_mos_terminals


_RULE = "Resistor-coupled current-transfer connectivity"


def _normal(graph: CircuitGraph, name: str):
    device = graph.devices.get(name)
    if device is None or mos.mos_polarity(device) is None:
        return None
    pins = complete_mos_terminals(device)
    return pins if pins is not None and len(set(pins.values())) == 3 else None


def _input_geometry(graph: CircuitGraph, tag: BlockTag, resistors):
    """Recheck represented input bindings before composing a stronger relation."""
    inputs, coupling = tag.devices_for("inputs"), tag.devices_for("coupling_resistor")
    if len(inputs) != 2 or len(set(inputs)) != 2 or len(coupling) != 1:
        return None
    first, second = (_normal(graph, name) for name in inputs)
    if (first is None or second is None
            or not mos.same_polarity(*(graph.devices[name] for name in inputs))
            or len(set(first.values()) | set(second.values())) != 6
            or {first["s"], second["s"]} & graph.supply_nets
            or resistors.get(coupling[0]) != frozenset((first["s"], second["s"]))
            or tag.members != frozenset((*inputs, *coupling))):
        return None
    for branch, pins in enumerate((first, second), 1):
        if any(tag.net_for(f"{role}_{branch}") != pins[pin]
               for role, pin in (("in", "g"), ("out", "d"), ("source", "s"))):
            return None
    return tuple(zip(inputs, (first, second)))


def _branch_candidates(graph: CircuitGraph, tag: BlockTag, geometry):
    for branch, (name, pins) in enumerate(geometry, 1):
        junction = pins["d"]
        if junction in graph.supply_nets:
            continue
        upper = tuple(device for device in graph.circuit.devices
                      if device.name not in tag.members
                      and mos.same_polarity(graph.devices[name], device)
                      and (binding := _normal(graph, device.name)) is not None
                      and binding["s"] == junction)
        for left, right in combinations(upper, 2):
            if not mos.is_differential_input_pair(left, right, supply_nets=graph.supply_nets):
                continue
            uppers = (left.name, right.name)
            upper_pins = tuple(complete_mos_terminals(device) for device in (left, right))
            yield BlockCandidate(
                "current_transfer_branch", frozenset((name, *uppers)),
                (("input_device", (name,)), ("upper_devices", uppers)),
                (("input", pins["g"]), ("source", pins["s"]), ("junction", junction),
                 *((f"control_{i}", binding["g"]) for i, binding in enumerate(upper_pins, 1)),
                 *((f"out_{i}", binding["d"]) for i, binding in enumerate(upper_pins, 1))),
                (("input_tag", tag.id), ("branch", str(branch)),
                 ("mos_type", graph.devices[name].type),
                 ("recognition", "oriented_drain_to_pair_source"),
                 ("scope", "represented_subnetwork"), ("operation", "unresolved")),
            )


def _valid_feed(graph: CircuitGraph, path: BlockTag, input_tag: BlockTag,
                branch: BlockTag, core: frozenset[str]) -> bool:
    props = dict(path.properties)
    input_device, = branch.devices_for("input_device")
    source = branch.net_for("source")
    feeding = path.devices_for("feeding_devices")
    if (props.get("input_tag") != input_tag.id
            or props.get("branch") != dict(branch.properties)["branch"]
            or path.devices_for("input_device") != (input_device,)
            or path.net_for("source") != source or len(feeding) != len(set(feeding))
            or path.members != frozenset((input_device, *feeding))
            or core.intersection(feeding)):
        return False
    mechanism = props.get("mechanism")
    if mechanism == "boundary_terminal":
        return not feeding and source in graph.circuit.pins
    if not feeding or any(name not in graph.devices for name in feeding):
        return False
    terminal = path.net_for("return")
    if not terminal:
        return False
    if mechanism == "ideal_current_source":
        primitives = {item.name: frozenset(item.ends) for item in _primitives(graph, "isource")}
        if len(feeding) != 1 or primitives.get(feeding[0]) != frozenset((source, terminal)):
            return False
        pins = {pin.pin: pin.net for pin in graph.devices[feeding[0]].connections}
        return path.net_for("positive") == pins["p"] and path.net_for("negative") == pins["n"]
    if mechanism != "mos_stack" or path.devices_for("ordered_devices") != feeding:
        return False
    bindings = []
    for name in feeding:
        device = graph.devices[name]
        pins = complete_mos_terminals(device)
        if (not mos.same_polarity(graph.devices[input_device], device) or pins is None
                or pins["d"] == pins["s"] or pins["g"] == pins["s"]):
            return False
        bindings.append(pins)
    if (bindings[0]["s"] != terminal or bindings[-1]["d"] != source
            or any(left["d"] != right["s"] for left, right in zip(bindings, bindings[1:]))
            or len({terminal, *(pins["d"] for pins in bindings)}) != len(bindings) + 1
            or any(path.net_for(f"control_{i}") != pins["g"]
                   for i, pins in enumerate(bindings, 1))):
        return False
    # A known contradictory supply is excluded. An undeclared return remains
    # a literal path, not a claim that a complete powered tail has been found.
    expected, opposite = ((graph.vss_nets, graph.vdd_nets)
                          if graph.devices[input_device].type == "nmos"
                          else (graph.vdd_nets, graph.vss_nets))
    return terminal not in graph.supply_nets or terminal in expected - opposite


def _emit_resistors(graph: CircuitGraph, blocks: BlockIndex, branch: BlockTag) -> None:
    for i, upper in enumerate(branch.devices_for("upper_devices"), 1):
        output = branch.net_for(f"out_{i}")
        for resistor in blocks.of_kind("rail_connected_resistor"):
            if resistor.net_for("terminal") != output:
                continue
            names = resistor.devices_for("resistor")
            if len(names) != 1 or names[0] not in graph.devices:
                continue
            primitive = next((item for item in _primitives(graph, "resistor") if item.name == names[0]), None)
            rail = resistor.net_for("rail")
            if primitive is None or rail not in graph.supply_nets or frozenset(primitive.ends) != frozenset((output, rail)):
                continue
            props = dict(resistor.properties)
            blocks.add(BlockCandidate(
                "current_transfer_resistor_attachment", frozenset((upper, *names)),
                (("upper_device", (upper,)), ("resistor", names)),
                (("output", output), ("rail", rail),
                 ("positive", resistor.net_for("positive")), ("negative", resistor.net_for("negative"))),
                (("branch_tag", branch.id), ("resistor_tag", resistor.id),
                 ("output_role", f"out_{i}"), ("rail_kind", props["rail_kind"]),
                 ("rail_terminal", props["rail_terminal"]),
                 ("signal_terminal", props["signal_terminal"]), ("operation", "unresolved")),
            ), rule=_RULE)


def resolve_current_transfer_relations(graph: CircuitGraph, blocks: BlockIndex) -> None:
    """Append local branches and complete, device-disjoint two-branch relations.

    Call after structure recognition; the default pipeline calls this at the
    end of its stage pass. No input, stage, bias or measurement is replaced.
    Extra loading is allowed: the relation describes a represented subnetwork,
    not an exclusive current route. Body equality and resistor values are not
    prerequisites for this geometry. MOS feed controls need not be independent.
    """
    if len(graph.devices) != len(graph.circuit.devices):
        return
    resistors = {item.name: frozenset(item.ends) for item in _primitives(graph, "resistor")}
    for input_tag in blocks.of_kind("resistor_coupled_input"):
        geometry = _input_geometry(graph, input_tag, resistors)
        if geometry is None:
            continue
        for candidate in _branch_candidates(graph, input_tag, geometry):
            blocks.add(candidate, rule=_RULE)
        branches = tuple(tag for tag in blocks.of_kind("current_transfer_branch")
                         if dict(tag.properties).get("input_tag") == input_tag.id)
        for branch in branches:
            _emit_resistors(graph, blocks, branch)
        first = tuple(tag for tag in branches if dict(tag.properties)["branch"] == "1")
        second = tuple(tag for tag in branches if dict(tag.properties)["branch"] == "2")
        for left, right in product(first, second):
            if left.members & right.members:
                continue
            core = input_tag.members | left.members | right.members
            feeds = tuple(tuple(path for path in blocks.of_kind("resistor_coupled_input_path")
                                if _valid_feed(graph, path, input_tag, branch, core))
                          for branch in (left, right))
            for left_feed, right_feed in product(*feeds):
                if set(left_feed.devices_for("feeding_devices")) & set(right_feed.devices_for("feeding_devices")):
                    continue
                roles = [("coupling_resistor", input_tag.devices_for("coupling_resistor"))]
                nets, props = [], [("input_tag", input_tag.id)]
                members = core | left_feed.members | right_feed.members
                for i, (branch, feed) in enumerate(((left, left_feed), (right, right_feed)), 1):
                    roles.extend(((f"input_{i}", branch.devices_for("input_device")),
                                  (f"upper_{i}", branch.devices_for("upper_devices")),
                                  (f"feeding_{i}", feed.devices_for("feeding_devices"))))
                    nets.extend((f"branch_{i}_{name}", net) for name, net in branch.nets)
                    nets.extend((f"feed_{i}_{name}", net) for name, net in feed.nets)
                    props.extend(((f"branch_{i}_tag", branch.id), (f"feed_{i}_tag", feed.id),
                                  (f"feed_{i}_mechanism", dict(feed.properties)["mechanism"])))
                blocks.add(BlockCandidate(
                    "resistor_coupled_current_transfer", members, tuple(roles), tuple(nets),
                    (*props, ("recognition", "two_drain_to_pair_source_branches"),
                     ("feed_relation", "device_disjoint_paths"), ("scope", "represented_subnetwork"),
                     ("operation", "unresolved")),
                ), rule=_RULE)
