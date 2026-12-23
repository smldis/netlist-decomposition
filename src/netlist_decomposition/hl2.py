"""HL2 differential/cross-coupled pairs, cascode pairs, and source followers.

Implements the hierarchy-level-2 blocks of Abel et al. (2021) that need the
resolved biases (and therefore run after Algorithm 1, outside the monotone
rule engine):

- full differential pair (Eq. 13): two normal transistors of equal doping
  connected only at their sources, with a same-doping current-bias drain on
  the common source.  This runs against the pre-Eq.-19 current biases, as
  Algorithm 1 finds differential pairs before deleting irrelevant blocks;
- gate-connected couple (Eq. 14) and cascode differential pair (Eq. 15),
  with the folded/equal-doping subtypes of Eq. 16/17.  Couples are only
  tagged as constituents of a cascode pair; a standalone Eq. 14 match (for
  example the upper devices of a cascode current mirror) is not emitted;
- analog inverter (Eq. 18): two all-normal stacks of opposite doping
  joined at their drains, each source on the doping-matching declared
  rail, with no gate-gate, gate-drain, or source-source connection
  between any two member transistors.  Recognized last, as Algorithm 1
  line 19 prescribes;
- shared-source cross-coupled pair (extension): two same-polarity normal
  transistors with reciprocal gate-to-opposite-drain connections. This is
  connectivity evidence, not a claim of latching or oscillation;
- tail-current path (extension): automatically traces normal input-pair
  geometry to a MOS stack, ideal current source or actual circuit boundary,
  retaining gate-control connectivity without requiring a bias declaration;
- supported differential input (extension): exposes normal pair geometry with
  such a path, independently of the paper's recognized-current-bias predicate;
- source follower (extension, not in the paper): a normal transistor
  outside every differential pair, drain on the doping-matching declared
  rail (NMOS: vdd, PMOS: vss), with a same-doping Eq.-19-maximal current
  bias sinking from its source to the opposite rail.  Rail knowledge at
  HL2 follows the paper's own analog inverter (Eq. 18), and composing
  other HL2 blocks follows its current mirror (Eq. 12).  The follower's
  stage bias and the composed ``source_follower_stage`` are level-3 kinds
  (see ``netlist_decomposition.stages``).

``pair_views``/``unit_views`` rebuild the recognition data from the emitted
tags so the stage composition pass can run separately.
"""

from __future__ import annotations

from dataclasses import dataclass

from spice_canonical.canonical_netlist import Device

from netlist_decomposition import mos
from netlist_decomposition.bias import _stack_views, maximal
from netlist_decomposition.engine import (
    HL1_NORMAL,
    BlockCandidate,
    BlockIndex,
    BlockTag,
    CircuitGraph,
)


_RULE = "HL2 pair/follower resolution"
_POLARITY = {"nmos": "n", "pmos": "p"}
_DOPING_TYPE = {"n": "nmos", "p": "pmos"}


@dataclass(frozen=True)
class _Pair:
    """Input-pair geometry, in circuit order; full Eq. 13 also needs bias."""

    names: tuple[str, str]
    gates: tuple[str, str]
    drains: tuple[str, str]
    source: str
    doping: str
    members: frozenset[str]


@dataclass(frozen=True)
class _Unit:
    """One transconductance unit: a pair, optionally cascoded (Eq. 15)."""

    pair: _Pair
    couple: tuple[str, str] | None
    outs: tuple[str, str]
    members: frozenset[str]


def resolve_hl2_blocks(graph: CircuitGraph, blocks: BlockIndex) -> None:
    """Add pair, current-path, follower, and inverter tags after bias resolution."""

    normals = tuple(
        graph.devices[tag.devices_for("device")[0]]
        for tag in blocks.of_kind(HL1_NORMAL)
    )
    _cross_coupled_pairs(graph, blocks, normals)
    input_pairs = _input_pairs(normals, supply_nets=graph.supply_nets)
    _tail_current_paths(graph, blocks, input_pairs)
    pairs = _differential_pairs(blocks, input_pairs)
    supported = _differential_inputs(blocks, input_pairs)
    _cascode_pairs(graph, blocks, normals, pairs)
    maximal_cbs = maximal(blocks.of_kind("current_mirror_branch"))
    _source_followers(graph, blocks, normals, pairs + supported, maximal_cbs)
    # Inverters follow input recognition, excluding false tail-plus-input
    # stacks from both the paper and automatically supported input views.
    _analog_inverters(graph, blocks, pairs + supported)


def _input_pairs(
    normals: tuple[Device, ...], *, supply_nets: frozenset[str] = frozenset()
) -> tuple[_Pair, ...]:
    """Shared input geometry with supply checks, independent of tail evidence."""
    pairs = []
    for position, left in enumerate(normals):
        for right in normals[position + 1 :]:
            if not mos.is_differential_input_pair(left, right, supply_nets=supply_nets):
                continue
            source = mos.pin_net(left, "s")
            gates = (mos.pin_net(left, "g"), mos.pin_net(right, "g"))
            drains = (mos.pin_net(left, "d"), mos.pin_net(right, "d"))
            doping = mos.mos_polarity(left)
            pair = _Pair(
                names=(left.name, right.name),
                gates=gates,
                drains=drains,
                source=source,
                doping=doping,
                members=frozenset({left.name, right.name}),
            )
            pairs.append(pair)
    return tuple(pairs)


def _differential_pairs(
    blocks: BlockIndex, input_pairs: tuple[_Pair, ...]
) -> tuple[_Pair, ...]:
    bias_drains: dict[str, set[str]] = {"n": set(), "p": set()}
    for tag in blocks.of_kind("current_mirror_branch"):
        doping = _POLARITY[dict(tag.properties)["mos_type"]]
        bias_drains[doping].add(tag.net_for("drain") or "")
    pairs = []
    for pair in input_pairs:
        if pair.source in bias_drains[pair.doping]:
            pairs.append(pair)
            blocks.add(
                BlockCandidate(
                    kind="differential_pair",
                    members=pair.members,
                    roles=(
                        ("input_1", (pair.names[0],)),
                        ("input_2", (pair.names[1],)),
                    ),
                    nets=(
                        ("input_1", pair.gates[0]),
                        ("input_2", pair.gates[1]),
                        ("output_1", pair.drains[0]),
                        ("output_2", pair.drains[1]),
                        ("common_source", pair.source),
                    ),
                    properties=(("mos_type", _DOPING_TYPE[pair.doping]),),
                ),
                rule=_RULE,
            )
    return tuple(pairs)


def _differential_inputs(blocks: BlockIndex, pairs: tuple[_Pair, ...]) -> tuple[_Pair, ...]:
    """Expose normal input geometry supported by automatically found paths."""
    supported = {tag.devices_for("input_pair") for tag in blocks.of_kind("tail_current_path")}
    found = tuple(pair for pair in pairs if pair.names in supported)
    for pair in found:
        blocks.add(BlockCandidate(
            kind="differential_input", members=pair.members,
            roles=(("input_1", (pair.names[0],)), ("input_2", (pair.names[1],))),
            nets=(("input_1", pair.gates[0]), ("input_2", pair.gates[1]),
                  ("output_1", pair.drains[0]), ("output_2", pair.drains[1]),
                  ("common_source", pair.source)),
            properties=(("mos_type", _DOPING_TYPE[pair.doping]),
                        ("recognition", "automatic_current_path"), ("operation", "unresolved")),
        ), rule="Automatically supported differential input")
    return found


def _tail_current_paths(
    graph: CircuitGraph, blocks: BlockIndex, pairs: tuple[_Pair, ...]
) -> None:
    """Expose current-carrying tail attachments without supplied bias labels.

    A gate controls a MOS path; it is never labelled a literal current input.
    Gate-only connectivity does not establish a port, a constant bias, or an
    operating state. Circuit pins establish boundaries, not electrical intent.
    These tags do not change the paper's bias-dependent pair/stage predicates.
    """
    stacks = _stack_views(graph, blocks)
    ports = frozenset(graph.circuit.pins)
    for pair in pairs:
        if pair.source in graph.supply_nets:
            continue

        def emit(mechanism, feeding=(), nets=(), properties=(), ordered=()):
            roles = (("input_pair", pair.names), ("feeding_devices", tuple(feeding)))
            if ordered:
                roles += (("ordered_devices", tuple(ordered)),)
            blocks.add(BlockCandidate(
                kind="tail_current_path",
                members=pair.members | frozenset(feeding),
                roles=roles,
                nets=(("common_source", pair.source), *nets),
                properties=(("mechanism", mechanism), ("mos_type", _DOPING_TYPE[pair.doping]),
                            ("operation", "unresolved"), *properties),
            ), rule="Automatic tail-current path")

        eligible = tuple(stack for stack in stacks
                         if stack.doping == pair.doping and stack.drain == pair.source
                         and not stack.members & pair.members)
        for stack in eligible:
            # Shorter paths can end at a distinct port or branched node. Eq. 19
            # bias containment is not a valid deletion policy for these paths.
            nets = [("return", stack.source)]
            properties = []
            for i, gate in enumerate(stack.gates, 1):
                key = f"control_{i}"
                nets.append((key, gate))
                gate_only = all(incident.pin == "g"
                                and mos.is_supported_mos(graph.devices[incident.device])
                                for incident in graph.incidents(gate))
                properties.extend(((f"{key}_connection", "gate_only" if gate_only else "connected"),
                                   (f"{key}_scope", "port" if gate in ports else "undeclared")))
            emit("mos_stack", stack.names, tuple(nets), tuple(properties), stack.names)

        for device in graph.circuit.devices:
            if device.type != "isource":
                continue
            positive, negative = (graph.pin_net(device, pin) for pin in ("p", "n"))
            if positive is None or negative is None or positive == negative:
                continue
            if pair.source in (positive, negative):
                other = negative if pair.source == positive else positive
                emit("ideal_current_source", (device.name,),
                     (("return", other), ("positive", positive), ("negative", negative)))
        if pair.source in ports:
            emit("boundary_terminal")


def _cross_coupled_pairs(
    graph: CircuitGraph, blocks: BlockIndex, normals: tuple[Device, ...]
) -> None:
    """Recognize shared-source reciprocal gate/drain pairs of known polarity.

    Split-source structures need wider context and are outside this predicate.
    Bulk equality, bias current, gain and operating state are neither required
    nor inferred. No amplifier-stage composition consumes this extension.
    """
    for position, left in enumerate(normals):
        for right in normals[position + 1 :]:
            source = mos.pin_net(left, "s")
            if (
                not mos.same_polarity(left, right)
                or source is None
                or mos.pin_net(right, "s") != source
                or not mos.pins_connected(left, "g", right, "d")
                or not mos.pins_connected(right, "g", left, "d")
            ):
                continue
            blocks.add(
                BlockCandidate(
                    kind="cross_coupled_pair",
                    members=frozenset({left.name, right.name}),
                    roles=(("branch_1", (left.name,)), ("branch_2", (right.name,))),
                    nets=(("node_1", mos.pin_net(left, "d") or ""),
                          ("node_2", mos.pin_net(right, "d") or ""),
                          ("common_source", source)),
                    properties=(("mos_type", left.type),
                                ("connection", "reciprocal_gate_drain")),
                ),
                rule="Shared-source cross-coupled pair",
            )


def _cascode_units(normals: tuple[Device, ...], pairs: tuple[_Pair, ...]) -> tuple[_Unit, ...]:
    """Shared Eq. 15 geometry; no assumption about a pair's bias evidence."""
    units = []
    for pair in pairs:
        uppers = [tuple(device for device in normals
                        if device.name not in pair.members and mos.pin_net(device, "s") == drain)
                  for drain in pair.drains]
        for first in uppers[0]:
            for second in uppers[1]:
                gate = mos.pin_net(first, "g")
                outs = (mos.pin_net(first, "d"), mos.pin_net(second, "d"))
                if (first.name == second.name or not mos.same_polarity(first, second)
                        or mos.pin_net(second, "g") != gate or outs[0] == outs[1]
                        or {pair.source, *pair.gates} & {gate, *outs}):
                    continue
                couple = (first.name, second.name)
                units.append(_Unit(pair, couple, outs, pair.members | frozenset(couple)))
    return tuple(units)


def supported_units(graph: CircuitGraph, blocks: BlockIndex, pairs: tuple[_Pair, ...]) -> tuple[_Unit, ...]:
    """Compose supported input units with the same geometry as paper cascodes."""
    normals = tuple(graph.devices[t.devices_for("device")[0]] for t in blocks.of_kind(HL1_NORMAL))
    cascoded = _cascode_units(normals, pairs)
    covered = {unit.pair.members for unit in cascoded}
    return cascoded + tuple(_Unit(p, None, p.drains, p.members) for p in pairs if p.members not in covered)


def _cascode_pairs(
    graph: CircuitGraph, blocks: BlockIndex, normals: tuple[Device, ...], pairs: tuple[_Pair, ...]
) -> None:
    """Emit paper gcc/vdp tags through the shared Eq. 14-17 matcher."""
    for unit in _cascode_units(normals, pairs):
        pair, couple, outs = unit.pair, unit.couple, unit.outs
        first = graph.devices[couple[0]]
        gate = mos.pin_net(first, "g")
        variant = "cdp" if mos.mos_polarity(first) == pair.doping else "fcdp"
        blocks.add(BlockCandidate(
            kind="gate_connected_couple", members=frozenset(couple),
            roles=(("devices", couple),),
            nets=(("gate", gate), ("drain_1", outs[0]), ("drain_2", outs[1])),
            properties=(("mos_type", first.type),),
        ), rule=_RULE)
        blocks.add(BlockCandidate(
            kind="cascode_differential_pair", members=unit.members,
            roles=(("pair", pair.names), ("couple", couple)),
            nets=(("input_1", pair.gates[0]), ("input_2", pair.gates[1]),
                  ("output_1", outs[0]), ("output_2", outs[1]), ("common_source", pair.source)),
            properties=(("mos_type", _DOPING_TYPE[pair.doping]), ("variant", variant)),
        ), rule=_RULE)


def follower_biases(
    graph: CircuitGraph,
    maximal_cbs: tuple[BlockTag, ...],
    device: Device,
) -> tuple[BlockTag, ...]:
    """Maximal current biases sinking the follower output to the opposite rail."""

    rails = {"n": graph.vss_nets, "p": graph.vdd_nets}
    doping = mos.mos_polarity(device)
    output = mos.pin_net(device, "s")
    if doping is None or output is None:
        return ()
    return tuple(
        tag
        for tag in maximal_cbs
        if tag.net_for("drain") == output
        and dict(tag.properties)["mos_type"] == device.type
        and tag.net_for("source") in rails[doping]
        and device.name not in tag.members
    )


def _source_followers(
    graph: CircuitGraph,
    blocks: BlockIndex,
    normals: tuple[Device, ...],
    pairs: tuple[_Pair, ...],
    maximal_cbs: tuple[BlockTag, ...],
) -> None:
    """Source-follower recognition (extension, not a paper rule).

    The follower's drain sits on the rail its doping pulls towards
    (NMOS: vdd, PMOS: vss); the bias mirrors that on the opposite rail.
    Recognition requires the bias -- a rail-connected transistor alone is
    not a follower -- so nothing is found without declared rails.
    """

    drain_rails = {"n": graph.vdd_nets, "p": graph.vss_nets}
    paired = frozenset().union(*(pair.members for pair in pairs))
    for device in normals:
        doping = mos.mos_polarity(device)
        if doping is None or device.name in paired:
            continue
        if mos.pin_net(device, "d") not in drain_rails[doping]:
            continue
        if not follower_biases(graph, maximal_cbs, device):
            continue
        blocks.add(
            BlockCandidate(
                kind="source_follower",
                members=frozenset({device.name}),
                roles=(("devices", (device.name,)),),
                nets=(
                    ("input", mos.pin_net(device, "g") or ""),
                    ("output", mos.pin_net(device, "s") or ""),
                    ("rail", mos.pin_net(device, "d") or ""),
                ),
                properties=(
                    ("function", "voltage_buffer"),
                    ("mos_type", device.type),
                ),
            ),
            rule=_RULE,
        )


def _analog_inverters(
    graph: CircuitGraph, blocks: BlockIndex, pairs: tuple[_Pair, ...]
) -> None:
    """Eq. 18 analog inverters, recognized last per Algorithm 1 line 19.

    Two all-normal-transistor stacks of opposite doping share their drain
    net; each stack source sits on the doping-matching declared rail (so
    nothing is found without declared rails).  No gate-gate, gate-drain,
    or source-source connection may exist between any two member
    transistors -- which also excludes the gate-coupled digital CMOS
    inverter (that remains the legacy ``cmos_inverter`` tag).  Stacks
    sharing a device with a paper or automatically supported input pair are skipped: those
    are the Section 4.6 false stacks (tail plus input device) whose
    suppression the paper prescribes exactly to avoid false inverters.
    """

    paired = frozenset().union(*(pair.members for pair in pairs))
    rails = {"p": graph.vdd_nets, "n": graph.vss_nets}
    halves: dict[str, list] = {"p": [], "n": []}
    for stack in _stack_views(graph, blocks):
        if (
            all(item == "nt" for item in stack.member_classes.split(","))
            and stack.source in rails[stack.doping]
            and not (stack.members & paired)
        ):
            halves[stack.doping].append(stack)
    for upper in halves["p"]:
        for lower in halves["n"]:
            if upper.drain != lower.drain:
                continue
            devices = tuple(
                graph.devices[name] for name in (*upper.names, *lower.names)
            )
            if not mos.decoupled(devices, sources=True):
                continue
            blocks.add(
                BlockCandidate(
                    kind="analog_inverter",
                    members=upper.members | lower.members,
                    roles=(
                        ("stack_pmos", upper.names),
                        ("stack_nmos", lower.names),
                    ),
                    nets=(
                        ("output", upper.drain),
                        ("input_pmos", upper.gates[0]),
                        ("input_nmos", lower.gates[0]),
                    ),
                    properties=(
                        ("pmos_length", str(len(upper.names))),
                        ("nmos_length", str(len(lower.names))),
                    ),
                ),
                rule=_RULE,
            )


def pair_views(blocks: BlockIndex, kind: str = "differential_pair") -> tuple[_Pair, ...]:
    """Rebuild one declared pair projection without mixing its evidence basis."""

    return tuple(
        _Pair(
            names=(
                tag.devices_for("input_1")[0],
                tag.devices_for("input_2")[0],
            ),
            gates=(tag.net_for("input_1") or "", tag.net_for("input_2") or ""),
            drains=(
                tag.net_for("output_1") or "",
                tag.net_for("output_2") or "",
            ),
            source=tag.net_for("common_source") or "",
            doping=_POLARITY[dict(tag.properties)["mos_type"]],
            members=tag.members,
        )
        for tag in blocks.of_kind(kind)
    )


def unit_views(blocks: BlockIndex, pairs: tuple[_Pair, ...]) -> tuple[_Unit, ...]:
    """Rebuild the transconductance units: cascoded and simple pairs."""

    by_names = {pair.names: pair for pair in pairs}
    units = []
    cascoded: set[frozenset[str]] = set()
    for tag in blocks.of_kind("cascode_differential_pair"):
        pair = by_names[tag.devices_for("pair")]
        units.append(
            _Unit(
                pair=pair,
                couple=tag.devices_for("couple"),
                outs=(
                    tag.net_for("output_1") or "",
                    tag.net_for("output_2") or "",
                ),
                members=tag.members,
            )
        )
        cascoded.add(pair.members)
    units.extend(
        _Unit(pair=pair, couple=None, outs=pair.drains, members=pair.members)
        for pair in pairs
        if pair.members not in cascoded
    )
    return tuple(units)
