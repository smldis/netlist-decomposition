"""Bounded symbolic operating views at the digital/analog channel boundary.

Mode guards group exact binary assignments yielding identical channel states.
No circuit net is rewritten, no analog structure is deleted, and no sampled
voltage, forced rail or whole-block shutdown follows from an open channel.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass
from itertools import product
from typing import Iterable, Mapping

from .control_drivers import (ChannelModel, ControlDriver, ControlLogicView,
                              _model, explain_control_driver, validate_control_logic, technology_channel_authorities)
from .logic import circuit_digest
from .mos_interfaces import resolve_mos_terminals


@dataclass(frozen=True)
class ModeGuard:
    inputs: tuple[str, ...]
    valuations: tuple[tuple[int, ...], ...]
    claim: str = "exact_disjunction_of_binary_assignments"


@dataclass(frozen=True)
class ModeChannel:
    device: str
    kind: str
    endpoints: tuple[str, str]
    control: str
    state: str
    value: int | None
    model_authority: str
    body: str
    body_basis: str
    issues: tuple[str, ...]


@dataclass(frozen=True)
class ModeConnection:
    nets: tuple[str, ...]
    channels: tuple[str, ...]
    attachments: tuple[tuple[str, str, str], ...]
    claim: str = "ideal_channel_connectivity_component"


@dataclass(frozen=True)
class ModeOverlap:
    kind: str
    nets: tuple[str, ...]
    channels: tuple[str, ...]
    detail: str


@dataclass(frozen=True)
class ModeCapacitor:
    device: str
    endpoints: tuple[str, str]
    connected_endpoints: tuple[tuple[str, ...], tuple[str, ...]]
    same_component: bool
    claim: str = "terminal_connections_only_no_charge_or_sampled_voltage"


@dataclass(frozen=True)
class AnalogMode:
    id: str
    guard: ModeGuard
    channels: tuple[ModeChannel, ...]
    connections: tuple[ModeConnection, ...]
    overlaps: tuple[ModeOverlap, ...]
    capacitors: tuple[ModeCapacitor, ...]
    relations: tuple[tuple[str, str, tuple[str, ...]], ...]
    resolved_controls: tuple[tuple[tuple[str, int], ...], ...]


@dataclass(frozen=True)
class ModeAnalysis:
    circuit: str
    circuit_sha256: str
    inputs: tuple[str, ...]
    fixed_controls: tuple[tuple[str, int], ...]
    drivers: tuple[ControlDriver, ...]
    modes: tuple[AnalogMode, ...]
    contradictory_valuations: tuple[tuple[int, ...], ...]
    issues: tuple[str, ...]
    assumptions: tuple[str, ...] = (
        "Enumerated inputs and fixed controls are explicit binary query conditions, not inferred digital voltages.",
        "Qualified driver functions retain binary input, power and model prerequisites from their bound scope.",
        "Only authorized ideal CMOS channels establish conducting/open states; unqualified models or regions remain unknown.",
        "Both polarities use the declared ideal bidirectional channel abstraction; no DMOS authority is inferred.",
        "Overlap witnesses retain competing paths and ports; they do not prove forced voltages or destructive contention.",
        "Capacitors retain endpoint connectivity; charge, sampled voltage, nonoverlap, dead time and transients are unproved.",
    )

    def to_dict(self) -> dict:
        from .level_transfer import _json_value
        return _json_value(self)


def mode_views(analysis, *, binary_inputs: Iterable[str] = (), fixed_controls: Mapping[str, int] | None = None,
               control_view: ControlLogicView | None = None, channel_models: Iterable[ChannelModel] = (),
               max_inputs: int = 8, max_modes: int = 256) -> ModeAnalysis:
    """Group topology under explicit binary inputs and independently qualified drivers.

    Every represented supported MOS channel stays in the result, even if its
    state is unknown. Model authority uses the same exact identity rule as the
    clamp query. The default driver context is the analysis's bound flat view;
    named analog controls without that evidence remain unknown unless explicitly
    included as conditional binary query inputs. Source nets are never inferred
    digital from a clock/enable spelling.
    """
    circuit = analysis.circuit
    if circuit_digest(circuit) != analysis.circuit_sha256:
        raise ValueError("Mode analysis has stale canonical scope")
    nets = {x.net for d in circuit.devices for x in d.connections} | set(circuit.pins)
    fixed, requested = dict(fixed_controls or {}), tuple(binary_inputs)
    if len(set(requested)) != len(requested) or not set((*requested, *fixed)) <= nets:
        raise ValueError("Mode controls must reference distinct represented nets")
    if any(type(value) is not int or value not in (0, 1) for value in fixed.values()):
        raise ValueError("Fixed control values must be integer binary values")
    high, low = set(analysis.vdd_nets), set(analysis.vss_nets)
    if high & low or set(requested) & (high | low) or any(fixed.get(n, 1) != 1 for n in high) or any(fixed.get(n, 0) != 0 for n in low):
        raise ValueError("Mode conditions contradict or enumerate declared binary rails")
    if type(max_inputs) is not int or not 0 <= max_inputs <= 12 or type(max_modes) is not int or max_modes < 1:
        raise ValueError("Mode enumeration needs a 0..12 input bound and positive mode bound")
    if control_view is None:
        control_view = next((view.control_view for view in analysis.logic_views if view.scope == "flat" and view.control_view is not None), None)
    if control_view is not None:
        validate_control_logic(control_view)
        if (control_view.circuit != circuit or set(control_view.result.vdd_nets) != high
                or set(control_view.result.vss_nets) != low):
            raise ValueError("Mode control view differs from the analysis scope or rails")
    models = tuple(channel_models)
    authorities = {model.identity: model for model in models}
    if len(authorities) != len(models):
        raise ValueError("Duplicate channel model authority")
    scoped = technology_channel_authorities(circuit, getattr(analysis, "technology_resolution", None))
    devices = tuple((device, resolve_mos_terminals(device)) for device in circuit.devices
                    if device.type in {"nmos", "pmos"})
    candidates = tuple((device, terminals) for device, terminals in devices if terminals is not None and terminals.drain != terminals.source)
    drivers = {}
    if control_view:
        for gate in sorted({terminals.gate for _, terminals in candidates}):
            driver = explain_control_driver(control_view, gate, max_inputs=max_inputs)
            if driver.status == "proved_from_binary_ports":
                # A Boolean table by itself does not approve a named static
                # driver channel model for the analog boundary.
                static_members = {name for known in driver.gates if known.basis == "static_cmos" for name in known.members}
                if all(_model(device, authorities, scoped) is not None for device in circuit.devices if device.name in static_members):
                    drivers[gate] = driver
    logic_members = {name for driver in drivers.values() for gate in driver.gates for name in gate.members}
    candidates = tuple((device, terminals) for device, terminals in candidates if device.name not in logic_members)
    inputs = tuple(sorted((set(requested) | {net for driver in drivers.values() for net in driver.inputs}) - set(fixed)))
    if len(inputs) > max_inputs:
        raise ValueError("Mode inputs exceed the explicit exhaustive bound")
    groups, rejected, issues = {}, [], []
    issues.extend("unsupported_channel_interface:" + d.name for d in circuit.devices
                  if d.type in {"vdmos", "mosfet"})
    for device, terminals in devices:
        if terminals is None:
            issues.append("unresolved_channel_interface:" + device.name)
    for bits in product((0, 1), repeat=len(inputs)):
        values = {net: 1 for net in high} | {net: 0 for net in low} | dict(zip(inputs, bits)) | fixed
        consistent = True
        for net, driver in drivers.items():
            index = 0
            for root in driver.inputs:
                index = 2 * index + values[root]
            value = driver.table[index]
            if net in values and values[net] != value:
                consistent = False
                break
            values[net] = value
        if not consistent:
            rejected.append(bits)
            continue
        channels = []
        for device, terminal in candidates:
            authority = _model(device, authorities, scoped)
            region_unknown = terminal.pwell is not None or terminal.nwell is not None or any(
                p.name == "technology_ancillary_roles" and p.value.strip() for p in device.parameters)
            body_unknown = terminal.body != terminal.source and terminal.body not in (low if device.type == "nmos" else high)
            prerequisites = tuple(reason for reason, missing in (("unproved_channel_model", authority is None),
                ("unproved_body_domain", body_unknown),
                ("unproved_region_domain", region_unknown), ("unassigned_control", terminal.gate not in values)) if missing)
            value = values.get(terminal.gate)
            state = "unknown" if prerequisites else "conducting" if value == (1 if device.type == "nmos" else 0) else "open"
            channels.append(ModeChannel(device.name, device.type, (terminal.drain, terminal.source), terminal.gate,
                state, value, authority or "", terminal.body, terminal.body_basis, prerequisites))
        key = tuple((channel.device, channel.state, channel.issues) for channel in channels)
        if key not in groups:
            if len(groups) >= max_modes:
                raise ValueError("Distinct channel topologies exceed the explicit mode bound")
            groups[key] = [tuple(channels), [], []]
        groups[key][1].append(bits)
        groups[key][2].append(tuple(sorted((n, v) for n, v in values.items() if n not in high | low)))
    modes = []
    for number, (channels, guards, valuations) in enumerate(groups.values(), 1):
        parent = {net: net for channel in channels for net in channel.endpoints}
        def root(net):
            while parent[net] != net:
                parent[net] = parent[parent[net]]
                net = parent[net]
            return net
        for channel in channels:
            if channel.state == "conducting":
                a, b = map(root, channel.endpoints)
                parent[b] = a
        components = defaultdict(set)
        for net in parent:
            components[root(net)].add(net)
        connections, overlaps = [], []
        for component in sorted(components.values(), key=lambda ns: tuple(sorted(ns))):
            witnesses = tuple(channel.device for channel in channels if channel.state == "conducting" and set(channel.endpoints) <= component)
            if not witnesses:
                continue
            attachments = tuple((device.name, pin.pin, pin.net) for device in circuit.devices for pin in device.connections if pin.net in component)
            connections.append(ModeConnection(tuple(sorted(component)), witnesses, attachments))
            if component & high and component & low:
                overlaps.append(ModeOverlap("opposing_rail_connection", tuple(sorted(component & (high | low))), witnesses,
                    "Authorized ideal channel paths join declared high and return classes; actual voltages and current remain unresolved."))
            ports = component & set(circuit.pins) - high - low
            if len(ports) > 2:
                overlaps.append(ModeOverlap("multiport_overlap", tuple(sorted(ports)), witnesses,
                    "More than two signal boundary ports join through simultaneous channel paths; port direction and voltage are not inferred."))
        caps = []
        for device in circuit.devices:
            if device.type != "capacitor" or len(device.connections) != 2:
                continue
            endpoints = tuple(c.net for c in device.connections)
            sets = tuple(tuple(sorted(components[root(net)])) if net in parent else (net,) for net in endpoints)
            caps.append(ModeCapacitor(device.name, endpoints, sets, bool(set(sets[0]) & set(sets[1]))))
        channel_names = {channel.device for channel in channels}
        relations = tuple((tag.id, tag.kind, tuple(sorted(tag.members & channel_names))) for tag in analysis.tags if tag.members & channel_names)
        # A grouped mode may contain distinct input values but identical states.
        # Per-row resolved controls remain exact; do not present one row's gate
        # voltage as an invariant over the whole symbolic guard.
        grouped = tuple(ModeChannel(ch.device, ch.kind, ch.endpoints, ch.control, ch.state,
            next(iter(vs)) if len(vs := {(1 if ch.control in high else 0 if ch.control in low else dict(row).get(ch.control)) for row in valuations}) == 1 else None,
            ch.model_authority, ch.body, ch.body_basis, ch.issues) for ch in channels)
        modes.append(AnalogMode(f"mode:{number}", ModeGuard(inputs, tuple(guards)), grouped, tuple(connections),
                               tuple(overlaps), tuple(caps), relations, tuple(valuations)))
    return ModeAnalysis(circuit.name, analysis.circuit_sha256, inputs, tuple(sorted(fixed.items())),
                        tuple(drivers[n] for n in sorted(drivers)), tuple(modes), tuple(rejected), tuple(issues))
