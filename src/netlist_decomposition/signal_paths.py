"""Local later-stage candidates and their signal attachments.

The paper stage loop requires a direct inverter and one exact current-bias
stack. Here a signal can pass through a simple mirror, and a feed can consist
of separately supported segments. Neither geometry changes the paper tags.

Candidates activate from differential stages along device-disjoint routes.
Their identity is local, independent of which route found them. Connections
record local attachments, not a global stage order: multiple parents, feedback
and incompatible combinations of otherwise valid local edges remain visible.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from netlist_decomposition import mos
from netlist_decomposition.bias import _Stack, _stack_views
from netlist_decomposition.engine import BlockCandidate, BlockIndex, BlockTag, CircuitGraph


_RULE = "Local signal-path composition"
_KINDS = ("amplification_stage", "amplification_stage_candidate")


@dataclass(frozen=True)
class _Support:
    names: tuple[str, ...]
    kind: str
    tag_id: str


def _feed_segments(graph: CircuitGraph, blocks: BlockIndex) -> tuple[_Support, ...]:
    """Bias evidence and weaker mirror branches retain different meanings."""
    result = [_Support(t.devices_for("ordered_devices"), t.kind, t.id)
              for t in blocks.of_kind("current_mirror_branch")]
    for kind, role in (("current_mirror_block", "current_mirror_branch"),
                       ("current_mirror_block_candidate", "current_branch")):
        result.extend(_Support(t.devices_for(role), kind, t.id) for t in blocks.of_kind(kind))
    # Tie-break equivalent witnesses by circuit occurrence order, not spelling.
    # Keep the chosen exact reference inspectable even when several mirrors
    # support the same branch. This is not a device-permutation guarantee.
    positions = {name: i for i, name in enumerate(graph.devices)}
    tags = {tag.id: tag for tag in blocks}
    return tuple(sorted(result, key=lambda s: tuple(sorted(
        positions[n] for n in tags[s.tag_id].members))))


def _cover(names: tuple[str, ...], evidence: tuple[_Support, ...]) -> tuple[_Support, ...]:
    """Cover a source-to-drain stack by contiguous, nonoverlapping segments.

    Prefer fewer segments, then bias over stronger/weaker mirror evidence.
    This selects a concise witness; it never labels the union a paper bias.
    """
    rank = {"current_mirror_branch": 0, "current_mirror_block": 1, "current_mirror_block_candidate": 2}
    paths: dict[int, tuple[_Support, ...]] = {len(names): ()}
    for start in reversed(range(len(names))):
        options = []
        for item in evidence:
            stop = start + len(item.names)
            if item.names and names[start:stop] == item.names and stop in paths:
                options.append((item, *paths[stop]))
        if options:
            paths[start] = min(options, key=lambda p: (len(p), tuple(rank[s.kind] for s in p)))
    return paths.get(0, ())


@dataclass(frozen=True)
class _Local:
    tag: BlockCandidate | BlockTag
    # Secondary normal-MOS gates; diode gates remain bound but are not
    # mistaken for independent external controls.
    controls: frozenset[str] = frozenset()

    @property
    def inputs(self) -> tuple[tuple[str, str], ...]:
        return tuple((key, net) for key, net in self.tag.nets if key.startswith("in_"))

    @property
    def outputs(self) -> frozenset[str]:
        return frozenset(net for key, net in self.tag.nets if key.startswith("out_"))


def _local_candidates(graph: CircuitGraph, blocks: BlockIndex) -> tuple[_Local, ...]:
    rails = {"n": graph.vss_nets, "p": graph.vdd_nets}
    stacks = tuple(s for s in _stack_views(graph, blocks) if s.source in rails[s.doping])
    inputs = frozenset(n for kind in ("differential_input", "differential_pair")
                       for t in blocks.of_kind(kind) for n in t.members)
    signal_stacks = tuple(s for s in stacks if not s.members & inputs
                          and all(c == "nt" for c in s.member_classes.split(","))
                          and mos.decoupled(tuple(graph.devices[n] for n in s.names)))
    support = _feed_segments(graph, blocks)
    feeds = [(s, covered) for s in stacks if not s.members & inputs
             and (covered := _cover(s.names, support))]
    mirrors = blocks.of_kind("current_mirror_block") + blocks.of_kind("current_mirror_block_candidate")
    existing = tuple(t for kind in _KINDS for t in blocks.of_kind(kind))
    result: list[_Local] = []

    def emit(signal: _Stack, feed: _Stack, covered: tuple[_Support, ...],
             mirror: BlockTag | None = None) -> None:
        mirror_members = mirror.members if mirror else frozenset()
        if (signal.members & feed.members or mirror_members & (signal.members | feed.members)):
            return
        if not mirror and signal.source == feed.source:
            return
        members = signal.members | feed.members | mirror_members
        # A load-shaped fragment inside an existing stage is not another stage.
        if any(members <= t.members for t in existing):
            return
        gate, output = signal.gates[0], feed.drain
        if gate == output or gate in feed.gate_set:
            return
        ref = mirror.devices_for("voltage_bias") or mirror.devices_for("voltage_branch") if mirror else ()
        branch = mirror.devices_for("current_mirror_branch") or mirror.devices_for("current_branch") if mirror else ()
        roles = [("signal_stack", signal.names), ("mirror_reference", ref),
                 ("mirror_output", branch), ("feeding_stack", feed.names)]
        nets = [("in_1", gate), ("out_1", output),
                ("signal_return", signal.source), ("feed_return", feed.source)]
        props = [("recognition", "mirror_signal_path" if mirror else "direct_signal_path"),
                 ("operation", "unresolved"), ("feed_segment_count", str(len(covered)))]
        if mirror:
            nets += [("mirror_node", signal.drain), ("mirror_return", mirror.net_for("common_source") or "")]
            props.append(("mirror_basis", mirror.kind))
            props.append(("mirror_tag", mirror.id))
        for i, segment in enumerate(covered, 1):
            roles.append((f"feed_segment_{i}", segment.names))
            props.append((f"feed_segment_{i}_basis", segment.kind))
            props.append((f"feed_segment_{i}_tag", segment.tag_id))
        controls = set()
        for i, name in enumerate((*signal.names[1:], *feed.names), 1):
            device = graph.devices[name]
            control = graph.pin_net(device, "g") or ""
            nets.append((f"control_{i}", control))
            if control != graph.pin_net(device, "d"):
                controls.add(control)
            props.extend(((f"control_{i}_scope", "port" if control in graph.circuit.pins else "undeclared"),
                          (f"control_{i}_connection", "gate_only" if all(
                              pin.pin == "g" and mos.is_supported_mos(graph.devices[pin.device])
                              for pin in graph.incidents(control)) else "connected")))
        if gate in controls:
            return
        tag = BlockCandidate("amplification_stage_candidate", members,
                             tuple(roles), tuple(nets), tuple(props))
        local = _Local(tag, frozenset(controls))
        if local not in result:
            result.append(local)

    for signal in signal_stacks:
        for feed, covered in feeds:
            if feed.doping != signal.doping and feed.drain == signal.drain:
                emit(signal, feed, covered)
        for mirror in mirrors:
            ref = mirror.devices_for("voltage_bias") or mirror.devices_for("voltage_branch")
            out = mirror.devices_for("current_mirror_branch") or mirror.devices_for("current_branch")
            # Bounded first slice: one diode reference and one output MOS.
            if len(ref) != 1 or len(out) != 1 or mirror.net_for("bias") != signal.drain:
                continue
            reference = graph.devices[ref[0]]
            doping = mos.mos_polarity(reference)
            if (doping is None or doping == signal.doping
                    or mirror.net_for("common_source") not in rails[doping]
                    or mirror.net_for("common_source") == signal.source
                    or graph.pin_net(reference, "g") != graph.pin_net(reference, "d")):
                continue
            for feed, covered in feeds:
                if feed.doping == signal.doping and feed.drain == mirror.net_for("output"):
                    emit(signal, feed, covered, mirror)
    return tuple(result)


def secondary_controls(graph: CircuitGraph, tag: BlockTag | BlockCandidate) -> frozenset[str]:
    """Represented secondary gates for route checks, without proving fixed bias."""
    inputs = {net for key, net in tag.nets if key.startswith("in_")}
    roles = dict(tag.roles)
    if dict(tag.properties).get("recognition") in {"mirror_signal_path", "direct_signal_path"}:
        names = (*roles["signal_stack"][1:], *roles["feeding_stack"])
    else:
        names = tag.members
    return frozenset(gate for name in names
                     if mos.is_supported_mos(device := graph.devices[name])
                     and (gate := graph.pin_net(device, "g")) is not None
                     and gate not in inputs and gate != graph.pin_net(device, "d"))


def stage_routes(graph: CircuitGraph, blocks: BlockIndex, start: BlockTag,
                 finish: BlockTag, *, excluded: frozenset[str] = frozenset()):
    """Yield complete validated routes; local attachment edges alone are weaker.

    Referenced stage objects, rather than redundant edge role projections,
    supply device ownership. Recheck endpoint bindings, member disjointness and secondary controls on
    every step. Intermediate consumers have one distinct signal input. Cycles
    in the local graph remain present but cannot reuse a stage or a device in
    one yielded route. ``excluded`` reserves e.g. a proposed pass transistor.
    This proves represented route geometry, not feedback sign or operation.
    """
    if start.members & excluded:
        return
    tags = {t.id: t for kind in _KINDS for t in blocks.of_kind(kind)}
    adjacency: dict[str, list[BlockTag]] = {}
    for edge in blocks.of_kind("stage_signal_connection"):
        props = dict(edge.properties)
        producer, consumer = (tags.get(props.get(key, "")) for key in ("producer_tag", "consumer_tag"))
        if producer is None or consumer is None:
            continue
        signal = edge.net_for("signal")
        inputs = {net for key, net in consumer.nets if key.startswith("in_")}
        if (len(inputs) != 1 or signal not in inputs
                or consumer.net_for(props.get("consumer_input", "")) != signal
                or signal not in {net for key, net in producer.nets if key.startswith("out_")}):
            continue
        if consumer not in adjacency.setdefault(producer.id, []):
            adjacency[producer.id].append(consumer)
    pending = [(start, (start,), start.members | excluded, _Local(start).outputs)]
    while pending:
        node, path, used, outputs = pending.pop()
        if node.id == finish.id:
            yield path
            continue
        for target in reversed(adjacency.get(node.id, ())):
            if (target in path or target.members & used
                    or secondary_controls(graph, target) & outputs):
                continue
            pending.append((target, (*path, target), used | target.members, outputs | _Local(target).outputs))


def resolve_signal_paths(graph: CircuitGraph, blocks: BlockIndex) -> None:
    """Add local stage candidates reachable from differential stage evidence.

    Route discovery requires disjoint devices across the entire chosen route,
    and rejects a secondary control driven by an upstream stage output. All
    feasible routes are considered; a failed first witness cannot suppress an
    alternative. Discovery is finite because each step adds fresh devices.

    Emitted edges are only direct, device-disjoint net attachments. Combining
    them into a chain needs its own route checks; no global stage number,
    independent fixed bias, transfer sign, operating state or stability follows.
    """
    nodes = [_Local(t, secondary_controls(graph, t)) for kind in _KINDS for t in blocks.of_kind(kind)
             if dict(t.properties).get("recognition") not in {"mirror_signal_path", "direct_signal_path"}]
    nodes.extend(_local_candidates(graph, blocks))
    active = {i for i, node in enumerate(nodes) if len(node.inputs) >= 2
              and len({net for _, net in node.inputs}) >= 2}
    pending = deque((i, nodes[i].tag.members, nodes[i].outputs) for i in sorted(active))
    visited = set(pending)
    while pending:
        index, used, outputs = pending.popleft()
        driver = nodes[index]
        for i, target in enumerate(nodes):
            if (len(target.inputs) != 1 or target.inputs[0][1] not in driver.outputs
                    or used & target.tag.members or outputs & target.controls):
                continue
            active.add(i)
            state = (i, used | target.tag.members, outputs | target.outputs)
            if state not in visited:
                visited.add(state)
                pending.append(state)

    tags: list[BlockTag] = []
    for i in sorted(active):
        tag = nodes[i].tag
        if isinstance(tag, BlockCandidate):
            blocks.add(tag, rule=_RULE)
            tag = next(t for t in blocks.of_kind(tag.kind) if BlockIndex._key(t) == BlockIndex._key(tag))
        tags.append(tag)
    for producer in tags:
        outputs = {net for key, net in producer.nets if key.startswith("out_")}
        for consumer in tags:
            if producer.members & consumer.members:
                continue
            for role, net in consumer.nets:
                if role.startswith("in_") and net in outputs:
                    blocks.add(BlockCandidate(
                        "stage_signal_connection", producer.members | consumer.members,
                        (("producer", tuple(sorted(producer.members))),
                         ("consumer", tuple(sorted(consumer.members)))),
                        (("signal", net),),
                        (("producer_tag", producer.id), ("consumer_tag", consumer.id),
                         ("consumer_input", role), ("relation", "local_signal_attachment"),
                         ("operation", "unresolved")),
                    ), rule=_RULE)
