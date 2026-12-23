"""Supply-isolated current polarization behind a mirror reference.

This is a terminal-closure rule, independent of signal-stage recognition and
net names. Gate-only fanout exports bias; every other nonrail attachment must
be included and inspected. Capacitors are included, so an AC connection cannot
silently disappear. The input-side region must not reach any output of the
same reference group. A cell port can supply the diode input, but its external
drive remains unknown. Neither alternative proves fixed current or operation.
The separate seeded propagation pass can inherit external diode-port authority
from matching qualified outputs, without introducing any traversal cut point.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .engine import BlockCandidate, BlockIndex, BlockTag, CircuitGraph
from .mos_interfaces import resolve_mos_terminals


@dataclass(frozen=True)
class PolarizationBranch:
    devices: tuple[str, ...]
    bias_nets: tuple[str, ...]
    supplies: tuple[str, ...]
    reference_port: str | None
    rejection: str | None = None
    inherited_ports: tuple[str, ...] = ()


@dataclass(frozen=True)
class MirrorBiasGroup:
    reference: tuple[str, ...]
    reference_input: str
    common_source: str
    mirrors: tuple[BlockTag, ...]
    output_devices: tuple[str, ...]
    output_nets: tuple[str, ...]


def mirror_bias_groups(tags: Iterable[BlockTag]) -> tuple[MirrorBiasGroup, ...]:
    """Group all structural outputs before qualifying any as bias outputs.

    Both strict and connectivity-only witnesses participate. Group membership
    cannot depend on which pairwise outputs pass the later isolation check.
    """
    groups = {}
    for mirror in tags:
        if mirror.kind not in {"current_mirror_block", "current_mirror_block_candidate"}:
            continue
        reference = mirror.devices_for("voltage_bias") or mirror.devices_for("voltage_branch")
        output = mirror.devices_for("current_mirror_branch") or mirror.devices_for("current_branch")
        bias, source, drain = (mirror.net_for(role) for role in ("bias", "common_source", "output"))
        if reference and output and bias is not None and source is not None and drain is not None:
            groups.setdefault((reference, bias, source), []).append(mirror)
    return tuple(MirrorBiasGroup(
        reference, bias, source, tuple(mirrors),
        tuple(sorted({name for m in mirrors for name in
                      (m.devices_for("current_mirror_branch") or m.devices_for("current_branch"))})),
        tuple(sorted({m.net_for("output") for m in mirrors})),
    ) for (reference, bias, source), mirrors in groups.items())


def current_polarization_branch(
    graph: CircuitGraph, reference: tuple[str, ...], reference_input: str,
    *, output_devices: tuple[str, ...] = (), output_nets: tuple[str, ...] = (),
    inherited_reference_ports: tuple[str, ...] = (),
) -> PolarizationBranch:
    """Close one reference's complete terminal neighborhood, stopping at rails.

    The only excluded devices are supported MOS consumers attached solely by
    their gates at the visited node. All other incidences belong to the region.
    Direct qualification permits only an actual diode input port; propagation
    can additionally authorize specific inherited reference ports. This is
    scope-local: original hierarchy boundaries cannot be guessed after flattening.
    Supplied mirror-group outputs are forbidden anywhere in the input-side
    region, including indirect R/C and control paths. A rejected region is the
    inspected prefix up to the first violating attachment, not full closure.

    The propagation pass may authorize specific external diode ports through
    qualified upstream witnesses. These remain traversed nodes, not cut points.
    Callers must supply matching upstream proof; this helper checks incidence.
    """
    devices = graph.devices
    mos = {name: p for name, d in devices.items()
           if (p := resolve_mos_terminals(d)) is not None}
    ports = set(graph.circuit.pins) - graph.supply_nets
    diode_port = reference_input if reference_input in ports and any(
        name in mos and mos[name].drain == mos[name].gate == reference_input
        for name in reference
    ) else None
    inherited = frozenset(inherited_reference_ports)
    if any(net not in ports or not any(p.drain == p.gate == net for p in mos.values())
           for net in inherited):
        raise ValueError("Inherited reference ports require actual external diode incidence")
    members, visited, supplies = set(), set(), set()
    forbidden_devices, forbidden_nets = frozenset(output_devices), frozenset(output_nets)
    pending_devices, pending_nets = list(reference), []

    def result(rejection=None):
        exports = tuple(sorted(net for net in visited if any(
            incident.device not in members for incident in graph.incidents(net))))
        return PolarizationBranch(tuple(sorted(members)), exports,
                                  tuple(sorted(supplies)), diode_port, rejection,
                                  tuple(sorted(visited & inherited)))

    def gate_only(name, net):
        if name not in mos:
            return False
        p = mos[name]
        return p.gate == net and net not in (
            p.drain, p.source, p.body, p.pwell, p.nwell)

    while pending_devices or pending_nets:
        if pending_devices:
            name = pending_devices.pop()
            if name in members:
                continue
            device = devices[name]
            members.add(name)
            if name in forbidden_devices:
                return result(f"mirror_output_device:{name}")
            if name in mos:
                nets = tuple(mos[name].as_pins().values())
            elif device.type in {"resistor", "capacitor", "isource", "vsource"} and device.black_box is None:
                pins = {p.pin: p.net for p in device.connections}
                if len(device.connections) != 2 or set(pins) != {"p", "n"} or not all(pins.values()):
                    return result(f"unsupported_interface:{name}")
                nets = tuple(pins.values())
            else:
                return result(f"unsupported_interface:{name}")
            pending_nets.extend(nets)
            continue
        net = pending_nets.pop()
        if net in graph.supply_nets:
            supplies.add(net)
            continue
        if net in visited:
            continue
        visited.add(net)
        if net in forbidden_nets:
            return result(f"mirror_output_net:{net}")
        if net in ports and net != diode_port and net not in inherited:
            return result(f"nonbias_cell_port:{net}")
        for incident in graph.incidents(net):
            if incident.device not in members and not gate_only(incident.device, net):
                pending_devices.append(incident.device)

    # A locally floating gate is not an internally supplied polarization input.
    for name in sorted(members & mos.keys()):
        gate = mos[name].gate
        if gate not in graph.supply_nets and gate != diode_port and not any(
            i.device in members and i.pin.casefold() != "g"
            for i in graph.incidents(gate)
        ):
            return result(f"undriven_gate_control:{gate}")
    if len(supplies) < (1 if diode_port or visited & inherited else 2):
        return result("missing_supply_return")
    return result()


def resolve_mirror_biases(graph: CircuitGraph, blocks: BlockIndex) -> None:
    """Add context-qualified mirrors without changing structural stage rules."""
    for group in mirror_bias_groups(blocks):
        branch = current_polarization_branch(
            graph, group.reference, group.reference_input,
            output_devices=group.output_devices, output_nets=group.output_nets)
        if branch.rejection:
            continue
        for mirror in group.mirrors:
            blocks.add(_bias_candidate(group, mirror, branch),
                       rule="Current mirror bias reference isolation")


def _bias_candidate(group: MirrorBiasGroup, mirror: BlockTag, branch: PolarizationBranch,
                    *, upstream: tuple[BlockTag, ...] = ()) -> BlockCandidate:
    """Share the classification payload; direct records retain their old shape."""
    output = mirror.devices_for("current_mirror_branch") or mirror.devices_for("current_branch")
    nets = [("reference_input", group.reference_input)]
    nets += [(f"supply_{i}", net) for i, net in enumerate(branch.supplies, 1)]
    nets += [(f"bias_export_{i}", net) for i, net in enumerate(branch.bias_nets, 1)]
    nets += [(f"group_output_{i}", net) for i, net in enumerate(group.output_nets, 1)]
    nets.append(("output", mirror.net_for("output")))
    properties = [
        ("mirror_witness", mirror.id), ("mirror_witness_kind", mirror.kind),
        ("mirror_group_witnesses", ",".join(m.id for m in group.mirrors)),
        ("output_independence", "whole_reference_group"),
        ("basis", "upstream_current_mirror_bias" if upstream else
         "diode_input_cell_boundary" if branch.reference_port else
         "supply_isolated_current_polarization_branch"),
        ("external_drive", "unknown" if branch.reference_port or branch.inherited_ports else "none_in_scope"),
        ("recognition", "terminal_closure"), ("fixed_current", "unproved"), ("operation", "unresolved"),
    ]
    if upstream:
        roots = sorted({root for tag in upstream for root in _root_witnesses(tag)})
        depth = 1 + max(int(dict(tag.properties).get("propagation_depth", "0")) for tag in upstream)
        external = set(branch.inherited_ports)
        if branch.reference_port:
            external.add(branch.reference_port)
        nets += [(f"external_reference_{i}", net) for i, net in enumerate(sorted(external), 1)]
        properties += [
            ("upstream_bias_witnesses", ",".join(tag.id for tag in upstream)),
            ("root_bias_witnesses", ",".join(roots)), ("propagation_depth", str(depth)),
        ]
    return BlockCandidate(
        kind="current_mirror_bias", members=mirror.members | frozenset(branch.devices),
        roles=(("reference_branch", group.reference), ("output_branch", output),
               ("current_polarization_branch", branch.devices)),
        nets=tuple(nets), properties=tuple(properties),
    )


def _root_witnesses(tag: BlockTag) -> tuple[str, ...]:
    roots = dict(tag.properties).get("root_bias_witnesses")
    return tuple(roots.split(",")) if roots else (tag.id,)


def _external_reference_ports(tag: BlockTag, graph: CircuitGraph) -> tuple[str, ...]:
    ports = {net for role, net in tag.nets if role.startswith("external_reference_")}
    reference_input = tag.net_for("reference_input")
    if dict(tag.properties).get("basis") == "diode_input_cell_boundary" and reference_input is not None:
        ports.add(reference_input)
    return tuple(sorted(ports & (set(graph.circuit.pins) - graph.supply_nets)))


def resolve_mirror_bias_propagation(graph: CircuitGraph, blocks: BlockIndex) -> None:
    """Seeded mirror-output-to-reference propagation with full region validation.

    Every wave consumes the previous wave's qualified witnesses. Records added
    earlier, including directly qualified mirrors, are never replaced. Each
    successful wave removes at least one finite structural group from pending;
    an unseeded dependency cycle cannot qualify itself. Parent witnesses are
    those available at qualification time, not an exhaustive dependency graph.
    """
    pending = list(mirror_bias_groups(blocks))
    while pending:
        qualified = blocks.of_kind("current_mirror_bias")
        known = {dict(tag.properties).get("mirror_witness") for tag in qualified}
        next_pending = []
        additions = []
        for group in pending:
            missing = tuple(m for m in group.mirrors if m.id not in known)
            if not missing:
                continue
            if group.reference_input in graph.supply_nets:
                continue
            group_witnesses = {m.id for m in group.mirrors}
            upstream = tuple(sorted((tag for tag in qualified
                                     if tag.net_for("output") == group.reference_input
                                     and dict(tag.properties).get("mirror_witness") not in group_witnesses),
                                    key=lambda tag: tag.id))
            if not upstream:
                next_pending.append(group)
                continue
            ports = tuple(sorted({net for tag in upstream
                                  for net in _external_reference_ports(tag, graph)}))
            branch = current_polarization_branch(
                graph, group.reference, group.reference_input,
                output_devices=group.output_devices, output_nets=group.output_nets,
                inherited_reference_ports=ports,
            )
            if branch.rejection:
                next_pending.append(group)
                continue
            additions.extend(_bias_candidate(group, mirror, branch, upstream=upstream) for mirror in missing)
        if not additions:
            return
        for candidate in additions:
            blocks.add(candidate, rule="Current mirror bias propagation")
        pending = next_pending
