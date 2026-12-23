"""Directed interface graphs and bounded structural control-loop candidates.

Direction means a represented block output reaches a declared signal or control
input. It is not a small-signal gain/sign or a proof of closed-loop operation.
SCCs are search regions; a valid candidate additionally needs compatible device
ownership and an exact, mode-qualified witness for every edge.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass
import hashlib
import json
from typing import Mapping

from .analysis import CircuitAnalysis
from .engine import CircuitGraph
from .graph_algorithms import strongly_connected
from .mos import is_supported_mos, pin_net
from .passives import _primitives
from .power_domains import _number, _source_values
from .relation_queries import switch_connectivity


@dataclass(frozen=True)
class StageNode:
    id: str
    kind: str
    members: frozenset[str]
    core_members: frozenset[str]
    support_members: frozenset[str]
    inputs: tuple[tuple[str, str], ...]
    outputs: tuple[tuple[str, str], ...]
    controls: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class CouplingStep:
    kind: str
    source: str
    target: str
    members: frozenset[str]
    witnesses: tuple[str, ...] = ()
    conditions: tuple[tuple[str, int], ...] = ()
    assumptions: tuple[str, ...] = ()


@dataclass(frozen=True)
class StageEdge:
    id: str
    source: str
    target: str
    output_role: str
    input_role: str
    input_kind: str
    output_net: str
    input_net: str
    steps: tuple[CouplingStep, ...]
    witnesses: tuple[str, ...]
    conditions: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class GraphIssue:
    code: str
    witnesses: tuple[str, ...]
    detail: str


@dataclass(frozen=True)
class StageGraph:
    circuit_sha256: str
    analysis_mode: str
    nodes: tuple[StageNode, ...]
    edges: tuple[StageEdge, ...]
    components: tuple[tuple[str, ...], ...]
    issues: tuple[GraphIssue, ...]
    max_passive_hops: int
    max_edges: int
    truncated: bool
    assumptions: tuple[str, ...]


@dataclass(frozen=True)
class ControlLoopCandidate:
    stages: tuple[str, ...]
    edges: tuple[StageEdge, ...]
    core_members: frozenset[str]
    shared_support: frozenset[str]
    conditions: tuple[tuple[str, int], ...]
    classification: str
    unresolved: tuple[str, ...]


@dataclass(frozen=True)
class LoopQuery:
    candidates: tuple[ControlLoopCandidate, ...]
    max_stages: int
    max_cycles: int
    truncated: bool
    depth_limited: bool
    rejected_overlaps: int
    graph_incomplete: bool
    graph_sha256: str


@dataclass(frozen=True)
class StagePath:
    stages: tuple[str, ...]
    edges: tuple[StageEdge, ...]
    conditions: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class StagePathQuery:
    source: str
    target: str
    paths: tuple[StagePath, ...]
    max_stages: int
    max_paths: int
    truncated: bool
    depth_limited: bool
    graph_incomplete: bool


@dataclass(frozen=True)
class CommonModeControl:
    network: str
    error_stage: str
    sensed_nets: tuple[str, str]
    comparison_inputs: tuple[str, ...]
    control_outputs: tuple[str, ...]
    actuated_stages: tuple[str, ...]
    closed_candidates: tuple[int, ...]
    weights: str
    unresolved: tuple[str, ...]


_AMPLIFIERS = {"amplification_stage", "amplification_stage_candidate"}
_SINGLE = {"source_follower_stage", "source_output_local_feedback", "source_output_feedback_feed",
           "rail_fed_cmos_pair", "driven_rail_mos"}
_OUTPUTS = {"dual_control_output_pair", "complementary_source_output_pair"}


def _graph_digest(graph: StageGraph) -> str:
    return hashlib.sha256(json.dumps(asdict(graph), sort_keys=True, separators=(",", ":"),
        default=lambda value: sorted(value) if isinstance(value, frozenset) else value).encode()).hexdigest()


def _node(tag, devices, rails):
    if tag.kind == "voltage_controlled_transfer":
        # Retain fixed-reference endpoints in the tag; graph ports are only
        # the nonrail control/output nets, never a fabricated two-output stage.
        inputs = tuple((k, n) for k, n in tag.nets if k.startswith("in_") and n not in rails)
        outputs = tuple((k, n) for k, n in tag.nets if k.startswith("out_") and n not in rails)
    elif tag.kind in _AMPLIFIERS or tag.kind == "logic_gate":
        inputs = tuple((k, n) for k, n in tag.nets if k.startswith("in_"))
        outputs = tuple((k, n) for k, n in tag.nets if k.startswith("out_"))
    elif tag.kind in _SINGLE:
        input_role = "control" if tag.kind == "driven_rail_mos" else "input"
        inputs = ((input_role, tag.net_for(input_role)),)
        outputs = (("output", tag.net_for("output")),)
    elif tag.kind in _OUTPUTS:
        inputs = tuple((k, n) for k, n in tag.nets if k in {"n_control", "p_control"} or k.startswith("input_"))
        outputs = tuple((k, n) for k, n in tag.nets if k == "output" or k.startswith("output_"))
    else:
        return None
    if not inputs or not outputs or any(not n or n in rails for _, n in (*inputs, *outputs)):
        return None
    # Scope IDs are trusted producer tags, but terminal evidence is checked
    # before projecting a role into the directed graph.
    for _, net in (*inputs, *outputs):
        if not any(c.net == net for name in tag.members for c in devices[name].connections):
            return None
    roles = dict(tag.roles)
    if tag.kind in _AMPLIFIERS:
        core = frozenset((*roles.get("transconductance", ()), *roles.get("load", ()),
                          *roles.get("signal_stack", ()))) or tag.members
    elif tag.kind == "rail_fed_cmos_pair":
        core = frozenset((*roles.get("n_signal", ()), *roles.get("p_signal", ())))
    elif tag.kind == "source_follower_stage":
        core = frozenset(roles.get("follower", ()))
    elif tag.kind == "source_output_feedback_feed":
        core = frozenset((*roles.get("source_output_device", ()), *roles.get("feedback_device", ()))) or tag.members
    else:
        core = tag.members
    signal_nets = {net for _, net in inputs}
    controls = []
    for name in sorted(tag.members):
        device = devices[name]
        if not is_supported_mos(device):
            continue
        gate = pin_net(device, "g")
        if gate and gate not in signal_nets | rails and gate != pin_net(device, "d"):
            controls.append((name + ".g", gate))
    return StageNode(tag.id, tag.kind, tag.members, core, tag.members - core,
                     inputs, outputs, tuple(controls))


def _compatible(left: StageNode, right: StageNode) -> bool:
    return (left.id == right.id or
            not (left.core_members & right.members or right.core_members & left.members))


def build_stage_graph(analysis: CircuitAnalysis, *, analysis_mode: str = "dc",
                      controls: Mapping[str, int] | None = None, max_passive_hops: int = 8,
                      max_edges: int = 10000) -> StageGraph:
    """Project output-to-input/control routes from one saved analysis.

    DC excludes capacitors. AC includes capacitor attachment under an explicit
    nonzero-frequency topology abstraction. Numeric independent sources retain
    their identity: DC=0 may be crossed in DC, while zero small-signal excitation
    may be crossed in AC. These are mode-specific constraints, never net merges.
    Switch paths require a conducting state in the supplied ideal binary model.
    Rails terminate coupling search. Depth and edge bounds are always visible.
    """
    if analysis_mode not in {"dc", "ac"}:
        raise ValueError("Stage graph analysis_mode must be dc or ac")
    if type(max_passive_hops) is not int or not 0 <= max_passive_hops <= 16:
        raise ValueError("Passive path depth must be 0..16")
    if type(max_edges) is not int or not 1 <= max_edges <= 100000:
        raise ValueError("Stage edge bound must be 1..100000")
    circuit = analysis.circuit
    devices = {d.name: d for d in circuit.devices}
    rails = set((*analysis.vdd_nets, *analysis.vss_nets))
    nodes = tuple(node for t in analysis.tags if (node := _node(t, devices, rails)) is not None)
    cg = CircuitGraph(circuit, vdd_nets=analysis.vdd_nets, vss_nets=analysis.vss_nets)
    adjacency, issues = defaultdict(list), []

    def couple(kind, first, second, members, witnesses=(), conditions=(), assumptions=()):
        if first == second or first in rails or second in rails:
            return
        adjacency[first].append(CouplingStep(kind, first, second, frozenset(members), witnesses, conditions, assumptions))
        adjacency[second].append(CouplingStep(kind, second, first, frozenset(members), witnesses, conditions, assumptions))

    for kind in ("resistor", "capacitor"):
        if kind == "capacitor" and analysis_mode == "dc":
            continue
        for primitive in _primitives(cg, kind):
            couple(kind, *primitive.ends, (primitive.name,), assumptions=(
                "Represented passive attachment; impedance, loading and gain remain unresolved.",))
    if analysis.power_evidence is not None:
        for constraint in analysis.power_evidence.voltages:
            d = devices[constraint.device]
            values = _source_values(d)
            ac_value = values[1] if values else None
            if analysis_mode == "dc" and _number(constraint.value) == 0:
                couple("zero_dc_probe", constraint.positive, constraint.negative, (d.name,), assumptions=(
                    "Ideal independent source DC=0 in the DC projection only; AC excitation is not applied and source identity is retained.",))
            elif analysis_mode == "ac" and ac_value == 0:
                couple("zero_ac_source", constraint.positive, constraint.negative, (d.name,), assumptions=(
                    "Ideal independent source has zero specified (or absent) AC excitation; only small-signal increments agree, not DC voltages.",))
            else:
                issues.append(GraphIssue("source_boundary_not_crossed", (d.name,),
                    "Nonzero or unresolved excitation in this analysis mode; endpoints remain distinct."))
        for issue in analysis.power_evidence.issues:
            if issue.code == "unresolved_voltage_source":
                issues.append(GraphIssue("unresolved_source_boundary", issue.witnesses,
                    "Voltage source has no exact numeric DC/interface evidence; it is not traversed."))
    states = switch_connectivity(analysis, controls=controls)
    for state in states:
        if state.state == "conducting":
            couple("switch", *state.endpoints, state.members, (state.tag,),
                   tuple((net, value) for net, value in state.controls if value is not None), state.assumptions)
        elif state.state == "unknown":
            issues.append(GraphIssue("unknown_switch_state", (state.tag,), "Unassigned controls omit this channel from directed routes."))
    for rows in adjacency.values():
        rows.sort(key=lambda x: (x.kind, x.target, tuple(sorted(x.members))))
    edges, seen, depth_cut, edge_cut = [], set(), False, False
    for source in nodes:
        for target in nodes:
            if not _compatible(source, target):
                continue
            forbidden = source.members | target.members
            for output_role, output_net in source.outputs:
                for input_kind, interfaces in (("signal", target.inputs), ("control", target.controls)):
                    for input_role, input_net in interfaces:
                        # A stage's internal mirror/reference gate can share
                        # one of its represented outputs. That is a local bias
                        # relation, not a second transfer around the whole stage.
                        if source.id == target.id and input_kind == "control" and output_net == input_net:
                            continue
                        def walk(net, visited, steps, used):
                            nonlocal depth_cut, edge_cut
                            if net == input_net:
                                guards = {}
                                for step in steps:
                                    for control, value in step.conditions:
                                        if control in guards and guards[control] != value:
                                            return
                                        guards[control] = value
                                key = (source.id, target.id, output_role, input_role, input_kind, steps)
                                if key in seen:
                                    return
                                seen.add(key)
                                if len(edges) >= max_edges:
                                    edge_cut = True
                                    return
                                witnesses = tuple(dict.fromkeys((source.id, target.id,
                                    *(w for step in steps for w in step.witnesses))))
                                edges.append(StageEdge("stage_edge:" + str(len(edges) + 1), source.id, target.id,
                                    output_role, input_role, input_kind, output_net, input_net, steps, witnesses,
                                    tuple(sorted(guards.items()))))
                                return
                            eligible = [s for s in adjacency.get(net, ()) if s.target not in visited
                                        and not s.members & (forbidden | used)]
                            if len(steps) >= max_passive_hops:
                                depth_cut |= bool(eligible)
                                return
                            for step in eligible:
                                if edge_cut:
                                    return
                                walk(step.target, visited | {step.target}, (*steps, step), used | step.members)
                        if not edge_cut:
                            walk(output_net, {output_net}, (), frozenset())
    if depth_cut:
        issues.append(GraphIssue("passive_depth_bound", (), "Some coupling paths exceed max_passive_hops; absence is not exhaustive."))
    if edge_cut:
        issues.append(GraphIssue("edge_count_bound", (), "Some interface routes exceed max_edges."))
    components = strongly_connected((n.id for n in nodes), ((e.source, e.target) for e in edges))
    assumptions = ("Directed edges assert output-to-input/control attachment, not gain or causal dominance.",
                   "Selected recognized block interfaces are a partial graph of the represented circuit.",
                   "Feedback sign, operating point, stability and intended control objective are unresolved.")
    return StageGraph(analysis.circuit_sha256, analysis_mode, nodes, tuple(edges), components, tuple(issues),
                      max_passive_hops, max_edges, edge_cut or depth_cut, assumptions)


def control_loop_candidates(graph: StageGraph, *, max_stages: int = 12,
                            max_cycles: int = 256) -> LoopQuery:
    """Enumerate bounded simple cycles with compatible stage/route ownership.

    Rotation-equivalent cycles occur once. Distinct parallel edge witnesses stay
    separate. Shared support is allowed only when it is not another stage's
    active core. A resistor/switch cannot be traversed twice to invent a loop.
    """
    if type(max_stages) is not int or not 1 <= max_stages <= 64:
        raise ValueError("Cycle length bound must be 1..64")
    if type(max_cycles) is not int or not 1 <= max_cycles <= 10000:
        raise ValueError("Cycle count bound must be 1..10000")
    nodes = {n.id: n for n in graph.nodes}
    adjacency = defaultdict(list)
    for edge in graph.edges:
        if edge.source not in nodes or edge.target not in nodes:
            raise ValueError("Stage edge references an absent node")
        adjacency[edge.source].append(edge)
    results, rejected, depth_limited, cutoff = [], 0, False, False
    for component in graph.components:
        for start in component:
            def walk(vertices, edges, used_coupling, guards):
                nonlocal rejected, depth_limited, cutoff
                for edge in adjacency[vertices[-1]]:
                    if edge.target not in component or edge.target < start:
                        continue
                    coupling = frozenset(m for step in edge.steps for m in step.members)
                    chosen_members = frozenset(m for v in vertices for m in nodes[v].members)
                    if coupling & (used_coupling | chosen_members):
                        rejected += 1
                        continue
                    new_guards = dict(guards)
                    if any(k in guards and guards[k] != v for k, v in edge.conditions):
                        continue
                    new_guards.update(edge.conditions)
                    if edge.target == start:
                        chosen = tuple(nodes[v] for v in vertices)
                        if len(results) >= max_cycles:
                            cutoff = True
                            return
                        all_edges = (*edges, edge)
                        core = frozenset(m for n in chosen for m in n.core_members)
                        shared = frozenset(m for n in chosen for m in n.support_members
                                           if sum(m in other.support_members for other in chosen) > 1)
                        classification = ("control_feedback_topology" if any(e.input_kind == "control" for e in all_edges)
                                          else "signal_feedback_topology")
                        if all(n.kind in {"logic_gate", "rail_fed_cmos_pair"} for n in chosen):
                            classification = "digital_recurrence_topology"
                        results.append(ControlLoopCandidate(vertices, all_edges, core, shared,
                            tuple(sorted(new_guards.items())), classification,
                            ("feedback_sign", "operating_point", "stability", "intended_control_function")))
                    elif edge.target not in vertices:
                        following = nodes[edge.target]
                        if (used_coupling | coupling) & following.members:
                            rejected += 1
                            continue
                        if not all(_compatible(nodes[v], following) for v in vertices):
                            rejected += 1
                            continue
                        if len(vertices) >= max_stages:
                            depth_limited = True
                            continue
                        walk((*vertices, edge.target), (*edges, edge), used_coupling | coupling, new_guards)
                        if cutoff:
                            return
            if not cutoff:
                walk((start,), (), frozenset(), {})
    return LoopQuery(tuple(results), max_stages, max_cycles, cutoff, depth_limited, rejected, graph.truncated, _graph_digest(graph))


def common_mode_controls(analysis: CircuitAnalysis, graph: StageGraph | None = None,
                         loops: LoopQuery | None = None) -> tuple[CommonModeControl, ...]:
    """Join a represented two-branch sensor to an error-stage/control interface.

    The two signals are not assumed to be equally weighted. Closed actuation
    is reported only when the actual enclosing graph contains a compatible
    loop through this error stage and its sensed source stage.
    """
    graph = graph if graph is not None else build_stage_graph(analysis)
    if graph.circuit_sha256 != analysis.circuit_sha256:
        raise ValueError("CMFB graph belongs to another circuit")
    loops = loops if loops is not None else control_loop_candidates(graph)
    if loops.graph_sha256 != _graph_digest(graph):
        raise ValueError("Loop query belongs to another stage graph")
    tags = {t.id: t for t in analysis.tags}
    nodes = {n.id: n for n in graph.nodes}
    result = []
    for relation in analysis.tags:
        if relation.kind != "resistive_input_connection":
            continue
        props = dict(relation.properties)
        network, stage = tags.get(props.get("network_tag")), nodes.get(props.get("stage_tag"))
        if network is None or stage is None:
            continue
        sensed = (network.net_for("endpoint_1"), network.net_for("endpoint_2"))
        junction = network.net_for("junction")
        if None in sensed or not junction:
            continue
        comparison = tuple(sorted({n for _, n in stage.inputs if n != junction}))
        if not comparison:
            continue
        actuation = tuple(sorted({e.target for e in graph.edges if e.source == stage.id
                                 and e.input_kind == "control" and e.target != stage.id}))
        closed = tuple(i for i, loop in enumerate(loops.candidates)
                       if stage.id in loop.stages and any(a in loop.stages for a in actuation)
                       and any(e.target == stage.id and e.input_net == junction
                               and e.output_net in sensed for e in loop.edges))
        result.append(CommonModeControl(network.id, stage.id, sensed, comparison,
            tuple(sorted({n for _, n in stage.outputs})), actuation, closed,
            dict(network.properties).get("weights", "unresolved"),
            ("sensing_weights_and_loading", "feedback_sign", "operating_point", "stability")
            + (() if closed else ("enclosing_actuation_loop",))))
    return tuple(result)


def directed_stage_paths(graph: StageGraph, source: str, target: str, *,
                         max_stages: int = 12, max_paths: int = 100) -> StagePathQuery:
    """Trace complete heterogeneous interface routes with compatible ownership."""
    nodes = {n.id: n for n in graph.nodes}
    if source not in nodes or target not in nodes:
        raise ValueError("Stage path endpoints are absent")
    if type(max_stages) is not int or not 1 <= max_stages <= 64 or type(max_paths) is not int or not 1 <= max_paths <= 10000:
        raise ValueError("Stage path bounds require 1..64 stages and 1..10000 paths")
    adjacency = defaultdict(list)
    for edge in graph.edges:
        if edge.source not in nodes or edge.target not in nodes:
            raise ValueError("Stage edge references an absent node")
        adjacency[edge.source].append(edge)
    result, cutoff, depth_cut = [], False, False
    def walk(vertices, edges, used, guards):
        nonlocal cutoff, depth_cut
        if vertices[-1] == target:
            if len(result) >= max_paths:
                cutoff = True
            else:
                result.append(StagePath(vertices, edges, tuple(sorted(guards.items()))))
            return
        for edge in adjacency[vertices[-1]]:
            if edge.target in vertices:
                continue
            next_node = nodes[edge.target]
            coupling = frozenset(m for s in edge.steps for m in s.members)
            members = frozenset(m for v in vertices for m in nodes[v].members)
            if (not all(_compatible(nodes[v], next_node) for v in vertices)
                    or used & next_node.members or coupling & (members | next_node.members | used)
                    or any(k in guards and guards[k] != v for k, v in edge.conditions)):
                continue
            if len(vertices) >= max_stages:
                depth_cut = True
                continue
            next_guards = dict(guards)
            next_guards.update(edge.conditions)
            walk((*vertices, edge.target), (*edges, edge), used | coupling, next_guards)
            if cutoff:
                return
    walk((source,), (), frozenset(), {})
    return StagePathQuery(source, target, tuple(result), max_stages, max_paths, cutoff, depth_cut, graph.truncated)
