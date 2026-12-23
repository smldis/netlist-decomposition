"""Neutral passive relations over represented primitive connectivity.

An isolated R-C junction establishes a series path, not compensation or
stability. A two-resistor path to a declared ground rail is a divider candidate,
with represented tap loading retained; no resistance ratio or operating state
is inferred. Opaque wrappers are not substituted for primitives.
"""

from __future__ import annotations

from dataclasses import dataclass

from netlist_decomposition import mos
from netlist_decomposition.engine import BlockCandidate, BlockIndex, CircuitGraph


_RULE = "Passive topology extension"


@dataclass(frozen=True)
class _TwoTerminal:
    name: str
    ends: tuple[str, str]


def _primitives(graph: CircuitGraph, kind: str) -> tuple[_TwoTerminal, ...]:
    result = []
    for device in graph.devices.values():
        if device.type != kind or device.black_box is not None:
            continue
        if len(device.connections) != 2 or {pin.pin for pin in device.connections} != {"p", "n"}:
            continue
        ends = tuple(pin.net for pin in device.connections)
        if not all(ends) or ends[0] == ends[1]:
            continue
        result.append(_TwoTerminal(device.name, ends))
    return tuple(result)


def resolve_passive_paths(graph: CircuitGraph, blocks: BlockIndex) -> None:
    """Emit series_rc and resistive_divider_candidate in the structure pass.

    An R-C junction has exactly the two primitive terminal incidences and is
    neither a declared port nor a declared rail. Endpoints may be ports, rails
    or loaded nodes. All three nets are distinct.

    A divider's return is a declared vss rail; input and tap are nonrail nets.
    An additional resistor-typed tap branch is outside this two-resistor slice.
    Other tap incidences remain eligible and are summarized by ``tap_loading``:
    ``none`` means no other represented device incident, ``mos_gate_only`` means
    only supported MOS gates, and ``other`` retains all other loading cases.
    ``tap_scope`` separately records a declared port, whose external load is
    unknown even when no further local incidence is represented.
    """
    resistors = _primitives(graph, "resistor")
    capacitors = _primitives(graph, "capacitor")
    ports = frozenset(graph.circuit.pins)

    # Literal resistor incidence survives regardless of whether any stage can
    # be composed. Keep both orientations for a resistor between two rails.
    for resistor in resistors:
        device = graph.devices[resistor.name]
        pins = {pin.pin: pin.net for pin in device.connections}
        for rail_pin, signal_pin in (("p", "n"), ("n", "p")):
            rail, terminal = pins[rail_pin], pins[signal_pin]
            if rail not in graph.supply_nets:
                continue
            rail_kind = ("both" if rail in graph.vdd_nets and rail in graph.vss_nets
                         else "high" if rail in graph.vdd_nets else "return")
            blocks.add(BlockCandidate(
                "rail_connected_resistor", frozenset({resistor.name}),
                (("resistor", (resistor.name,)),),
                (("terminal", terminal), ("rail", rail),
                 ("positive", pins["p"]), ("negative", pins["n"])),
                (("rail_kind", rail_kind), ("rail_terminal", rail_pin),
                 ("signal_terminal", signal_pin), ("operation", "unresolved")),
            ), rule="Primitive resistor-to-rail connection")

    for resistor in resistors:
        for capacitor in capacitors:
            shared = set(resistor.ends) & set(capacitor.ends)
            if len(shared) != 1:
                continue
            junction = next(iter(shared))
            members = frozenset({resistor.name, capacitor.name})
            incidents = graph.incidents(junction)
            if (junction in ports or junction in graph.supply_nets
                    or len(incidents) != 2 or {pin.device for pin in incidents} != members):
                continue
            resistor_end = next(net for net in resistor.ends if net != junction)
            capacitor_end = next(net for net in capacitor.ends if net != junction)
            blocks.add(BlockCandidate(
                "series_rc", members,
                (("resistor", (resistor.name,)), ("capacitor", (capacitor.name,))),
                (("resistor_end", resistor_end), ("capacitor_end", capacitor_end), ("junction", junction)),
                (("recognition", "isolated_series_connection"), ("operation", "unresolved")),
            ), rule=_RULE)

    for lower in resistors:
        returns = [net for net in lower.ends if net in graph.vss_nets]
        if len(returns) != 1:
            continue
        return_net = returns[0]
        tap = next(net for net in lower.ends if net != return_net)
        if tap in graph.supply_nets:
            continue
        for upper in resistors:
            if upper.name == lower.name or tap not in upper.ends:
                continue
            input_net = next(net for net in upper.ends if net != tap)
            if input_net in graph.supply_nets:
                continue
            members = frozenset({upper.name, lower.name})
            other = tuple(pin for pin in graph.incidents(tap) if pin.device not in members)
            if any(graph.devices[pin.device].type == "resistor" for pin in other):
                continue
            loading = "none" if not other else (
                "mos_gate_only" if all(pin.pin == "g" and mos.is_supported_mos(graph.devices[pin.device])
                                       for pin in other) else "other")
            blocks.add(BlockCandidate(
                "resistive_divider_candidate", members,
                (("upper_resistor", (upper.name,)), ("lower_resistor", (lower.name,))),
                (("input", input_net), ("tap", tap), ("return", return_net)),
                (("recognition", "two_resistor_path"), ("tap_loading", loading),
                 ("tap_scope", "port" if tap in ports else "undeclared"), ("operation", "unresolved")),
            ), rule=_RULE)
