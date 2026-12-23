"""Complementary MOS channels, capacitor attachments and CMOS signal cycles.

All relations concern represented connectivity. Gate controls are not assumed
complementary or digital; rail paths do not establish conduction. CMOS
pair/cycle geometry is separate from static-logic truth-table recognition.
"""

from __future__ import annotations

from netlist_decomposition import mos
from netlist_decomposition.context import _complete_mos_pins
from netlist_decomposition.engine import BlockCandidate, BlockIndex, CircuitGraph
from netlist_decomposition.passives import _primitives


_RULE = "Switch channels and CMOS signal cycles"


def _normal_pins(device):
    pins = _complete_mos_pins(device)
    return pins if pins is not None and len(set(pins.values())) == 3 else None


def _rail_paths(graph, devices, start, kind, forbidden, signal_nets):
    """All simple, oriented same-polarity MOS paths from start to its rail.

    Feed gates cannot be the selected pair's signal input or output. Other
    controls, including diode connections, stay literal unresolved evidence.
    Paths terminate at the first declared rail; crossing another rail fails.
    """
    wanted, wrong = ((graph.vss_nets, graph.vdd_nets) if kind == "nmos"
                     else (graph.vdd_nets, graph.vss_nets))
    paths = []

    def visit(net, names, nodes):
        if net in graph.supply_nets:
            if net in wanted and net not in wrong:
                paths.append((names, net))
            return
        for device, pins in devices:
            if (device.type != kind or device.name in forbidden or device.name in names
                    or pins["d"] != net or pins["s"] in nodes
                    or pins["g"] == pins["s"] or pins["g"] in signal_nets):
                continue
            visit(pins["s"], names + (device.name,), nodes | {pins["s"]})

    visit(start, (), {start})
    return tuple(paths)


def resolve_switching_geometry(graph: CircuitGraph, blocks: BlockIndex) -> None:
    """Recognize parallel complementary channels and rail-fed CMOS pairs.

    Channel endpoint roles follow NMOS drain/source solely for a stable witness;
    PMOS d/s may agree or reverse. Neither signal-flow direction nor control
    complementarity follows. Capacitor attachments expose one actual switch
    channel endpoint and the capacitor's other endpoint, not a clock phase.

    A rail-fed CMOS pair has normal complementary MOS with shared gate/drain,
    different sources and complete oriented source-to-rail support. Alternative
    rail paths are retained separately in numbered roles; they are not asserted
    to conduct simultaneously or to be independently fixed bias.
    """
    complete = tuple((device, pins) for device in graph.devices.values()
                     if mos.mos_polarity(device) is not None
                     and (pins := _complete_mos_pins(device)) is not None)
    normals = tuple((device, pins) for device, pins in complete if len(set(pins.values())) == 3)
    nmos = tuple(item for item in normals if item[0].type == "nmos")
    pmos = tuple(item for item in normals if item[0].type == "pmos")
    for nd, npins in nmos:
        for pd, ppins in pmos:
            if {npins["d"], npins["s"]} == {ppins["d"], ppins["s"]}:
                blocks.add(BlockCandidate(
                    "complementary_switch_channel", frozenset({nd.name, pd.name}),
                    (("nmos", (nd.name,)), ("pmos", (pd.name,))),
                    (("channel_1", npins["d"]), ("channel_2", npins["s"]),
                     ("n_control", npins["g"]), ("p_control", ppins["g"])),
                    (("n_channel_1_terminal", "d"),
                     ("p_channel_1_terminal", "d" if ppins["d"] == npins["d"] else "s"),
                     ("controls", "shared_unqualified" if npins["g"] == ppins["g"] else "distinct_unqualified"),
                     ("operation", "unresolved")),
                ), rule=_RULE)

            if (npins["g"] != ppins["g"] or npins["d"] != ppins["d"]
                    or npins["s"] == ppins["s"]
                    or {npins["g"], npins["d"]} & graph.supply_nets):
                continue
            core = frozenset({nd.name, pd.name})
            signal_nets = {npins["g"], npins["d"]}
            low_paths = _rail_paths(graph, complete, npins["s"], "nmos", core, signal_nets)
            high_paths = _rail_paths(graph, complete, ppins["s"], "pmos", core, signal_nets)
            if not low_paths or not high_paths:
                continue
            roles = [("n_signal", (nd.name,)), ("p_signal", (pd.name,))]
            nets = [("input", npins["g"]), ("output", npins["d"]),
                    ("n_source", npins["s"]), ("p_source", ppins["s"])]
            members = set(core)
            controls = []
            for prefix, paths in (("n", low_paths), ("p", high_paths)):
                for index, (path, rail) in enumerate(paths, 1):
                    roles.append((f"{prefix}_feed_{index}", path))
                    nets.append((f"{prefix}_rail_{index}", rail))
                    members.update(path)
                    for name in path:
                        gate = _complete_mos_pins(graph.devices[name])["g"]
                        if gate not in controls:
                            controls.append(gate)
            nets.extend((f"feed_control_{index}", net) for index, net in enumerate(controls, 1))
            blocks.add(BlockCandidate(
                "rail_fed_cmos_pair", frozenset(members), tuple(roles), tuple(nets),
                (("n_path_count", str(len(low_paths))), ("p_path_count", str(len(high_paths))),
                 ("feed_paths", "alternative_witnesses"),
                 ("feed_state", "unresolved"), ("operation", "unresolved")),
            ), rule=_RULE)

    for capacitor in _primitives(graph, "capacitor"):
        for channel in blocks.of_kind("complementary_switch_channel"):
            if capacitor.name in channel.members:
                continue
            for channel_terminal in ("channel_1", "channel_2"):
                junction = channel.net_for(channel_terminal)
                if junction not in capacitor.ends:
                    continue
                other = next(net for net in capacitor.ends if net != junction)
                far = channel.net_for("channel_2" if channel_terminal == "channel_1" else "channel_1")
                blocks.add(BlockCandidate(
                    "switched_capacitor_attachment", channel.members | {capacitor.name},
                    (("capacitor", (capacitor.name,)),
                     ("switch_nmos", channel.devices_for("nmos")),
                     ("switch_pmos", channel.devices_for("pmos"))),
                    (("junction", junction), ("capacitor_other", other), ("channel_other", far),
                     ("n_control", channel.net_for("n_control")),
                     ("p_control", channel.net_for("p_control"))),
                    (("channel_tag", channel.id), ("channel_terminal", channel_terminal),
                     ("capacitor_across_channel", "true" if other == far else "false"),
                     ("operation", "unresolved")),
                ), rule=_RULE)


def resolve_switching_relations(graph: CircuitGraph, blocks: BlockIndex) -> None:
    """Emit each simple directed cycle of rail-fed CMOS signal pairs once.

    Only output-to-input identity creates an edge. Core signal MOS cannot be
    reused, nor can a core MOS serve as another cycle member's selected rail
    feed. Each pair must retain a compatible path on both sides; an unusable
    alternative does not veto a usable one. Shared feed devices remain explicit;
    bias controls never create signal edges. Signal nets in a cycle are distinct.
    Cycle parity is a count, not a latching/oscillation verdict.
    """
    pairs = blocks.of_kind("rail_fed_cmos_pair")
    cores = tuple(frozenset(pair.devices_for("n_signal") + pair.devices_for("p_signal"))
                  for pair in pairs)
    adjacency = tuple(tuple(j for j, other in enumerate(pairs)
                            if i != j and pair.net_for("output") == other.net_for("input"))
                      for i, pair in enumerate(pairs))

    def emit(indices):
        chosen = tuple(pairs[index] for index in indices)
        core = frozenset().union(*(cores[index] for index in indices))
        if len({pair.net_for("output") for pair in chosen}) != len(chosen):
            return
        roles, nets, props = [], [], []
        feeds = set()
        for position, index in enumerate(indices, 1):
            pair = pairs[index]
            roles.extend(((f"stage_{position}_n_signal", pair.devices_for("n_signal")),
                          (f"stage_{position}_p_signal", pair.devices_for("p_signal"))))
            nets.append((f"signal_{position}", pair.net_for("output")))
            props.append((f"stage_{position}_tag", pair.id))
            for polarity in ("n", "p"):
                eligible = tuple((name, path) for name, path in pair.roles
                                 if name.startswith(polarity + "_feed_") and not (set(path) & core))
                if not eligible:
                    return
                for number, (name, path) in enumerate(eligible, 1):
                    roles.append((f"stage_{position}_{polarity}_feed_{number}", path))
                    nets.append((f"stage_{position}_{polarity}_rail_{number}",
                                 pair.net_for(name.replace("_feed_", "_rail_"))))
                    feeds.update(path)
        roles.append(("feed_devices", tuple(name for name in graph.devices if name in feeds)))
        props.extend((("stage_count", str(len(chosen))),
                      ("parity", "odd" if len(chosen) % 2 else "even"),
                      ("feed_state", "unresolved"), ("operation", "unresolved")))
        blocks.add(BlockCandidate(
            "cmos_signal_cycle", core | frozenset(feeds), tuple(roles), tuple(nets), tuple(props),
        ), rule=_RULE)

    for first in range(len(pairs)):
        def walk(path, used_core):
            for following in adjacency[path[-1]]:
                if following == first:
                    emit(path)
                elif following > first and following not in path and not (cores[following] & used_core):
                    walk(path + (following,), used_core | cores[following])
        walk((first,), cores[first])
