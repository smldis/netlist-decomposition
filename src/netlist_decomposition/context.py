"""Neutral gate and unresolved-device context after stage recognition.

These relations expose literal represented connections. They do not establish
digital function, shutdown states, fixed bias, transistor conduction or hidden
cell connectivity, and do not participate in stage or route recognition.
"""

from __future__ import annotations

from spice_canonical.canonical_netlist import Device

from netlist_decomposition import mos
from netlist_decomposition.engine import BlockCandidate, BlockIndex, CircuitGraph


_RULE = "Represented control and boundary context"
_STAGES = {"amplification_stage", "amplification_stage_candidate"}


def _unresolved(device: Device) -> bool:
    # Explicitly mapped MOS wrappers have usable canonical transistor pins.
    if device.type == "recognized_digital_boundary":
        return False
    return not mos.is_supported_mos(device) and (
        device.type == "unresolved" or device.black_box is not None)


def _rail_kind(graph: CircuitGraph, net: str) -> str:
    high, low = net in graph.vdd_nets, net in graph.vss_nets
    return "both" if high and low else "high" if high else "return" if low else "none"


def _complete_mos_pins(device: Device) -> dict[str, str] | None:
    """Require one nonempty binding for each channel/control terminal."""
    if not mos.is_supported_mos(device):
        return None
    pins = {}
    for terminal in ("d", "g", "s"):
        values = [pin.net for pin in device.connections if pin.pin == terminal]
        if len(values) != 1 or not values[0]:
            return None
        pins[terminal] = values[0]
    return pins if pins["d"] != pins["s"] else None


def resolve_control_context(graph: CircuitGraph, blocks: BlockIndex) -> None:
    """Append context without changing stage identities or following drivers.

    Each stage/control relation groups stage MOS gates other than the stage's
    declared signal inputs. Diode and source-connected gates remain represented;
    only a gate/drain tie distinct from the source is marked diode-connected.
    Incident-device roles concern literal local connectivity, including devices
    outside the stage. Empty interfaces never acquire fabricated attachments.

    Rail connections require complete, unambiguous d/g/s bindings and distinct
    drain/source nets. Either channel orientation and unknown MOS polarity are
    allowed because the relation makes no conduction or direction claim.
    """
    devices = tuple(graph.devices.values())
    ports = frozenset(graph.circuit.pins)
    contexts = {(dict(tag.properties).get("stage_tag"), tag.net_for("control")): tag
                for tag in blocks.of_kind("stage_control_context")}
    stages = tuple(tag for tag in blocks if tag.kind in _STAGES)
    stage_nets = {stage.id: {pin.net for device in devices if device.name in stage.members
                             for pin in device.connections
                             if pin.net and pin.net not in graph.supply_nets}
                  for stage in stages}
    for stage in stages:
        inputs = {net for key, net in stage.nets if key.startswith("in_")}
        grouped: dict[str, list[str]] = {}
        for device in devices:
            if device.name not in stage.members or not mos.is_supported_mos(device):
                continue
            for gate in dict.fromkeys(pin.net for pin in device.connections
                                      if pin.pin == "g" and pin.net):
                if gate not in inputs:
                    grouped.setdefault(gate, []).append(device.name)
        for control, names in grouped.items():
            incidents = graph.incidents(control)
            attached = tuple(dict.fromkeys(pin.device for pin in incidents))
            diodes = tuple(name for name in names
                           if (pins := _complete_mos_pins(graph.devices[name])) is not None
                           and pins["d"] == pins["g"] == control)
            candidate = BlockCandidate(
                "stage_control_context", frozenset(names),
                (("controlled_devices", tuple(names)), ("diode_connected_devices", diodes),
                 ("attached_devices", attached),
                 ("unresolved_neighbors", tuple(name for name in attached
                                                if _unresolved(graph.devices[name])))),
                (("control", control),),
                (("stage_tag", stage.id), ("scope", "port" if control in ports else "undeclared"),
                 ("connection", "gate_only" if all(
                     pin.pin == "g" and mos.is_supported_mos(graph.devices[pin.device])
                     for pin in incidents) else "connected"),
                 ("rail", _rail_kind(graph, control)), ("operation", "unresolved")),
            )
            if blocks.add(candidate, rule=_RULE):
                contexts[stage.id, control] = blocks.of_kind("stage_control_context")[-1]
            context = contexts[stage.id, control]
            for name in attached:
                pins = _complete_mos_pins(graph.devices[name])
                if pins is None:
                    continue
                for terminal, other in (("d", "s"), ("s", "d")):
                    rail = pins[other]
                    if pins[terminal] != control or rail not in graph.supply_nets:
                        continue
                    blocks.add(BlockCandidate(
                        "control_rail_connection", frozenset({name}), (("device", (name,)),),
                        (("control", control), ("rail", rail), ("gate", pins["g"])),
                        (("stage_tag", stage.id), ("control_context_tag", context.id),
                         ("control_terminal", terminal), ("rail_terminal", other),
                         ("rail_kind", _rail_kind(graph, rail)), ("operation", "unresolved")),
                    ), rule=_RULE)

    for device in devices:
        if not _unresolved(device):
            continue
        properties = [("scope", "circuit"),
                      ("location", "represented" if any(pin.net for pin in device.connections) else "unlocated"),
                      ("device_type", device.type)]
        if device.black_box is not None:
            properties.append(("cell", device.black_box.cell))
        represented = {pin.net for pin in device.connections if pin.net}
        associated = [stage.id for stage in stages if represented & stage_nets[stage.id]]
        if associated:
            properties.append(("association_basis", "shared_nonrail_incidence"))
            properties.extend((f"stage_{i}_tag", identity) for i, identity in enumerate(associated, 1))
        blocks.add(BlockCandidate(
            "unresolved_device_context", frozenset({device.name}), (("device", (device.name,)),),
            tuple((pin.pin, pin.net) for pin in device.connections), tuple(properties),
        ), rule=_RULE)
