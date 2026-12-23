"""Pure queries over saved structural evidence, with typed connection meanings.

Block paths and net paths have separate identity spaces. Capacitors, combining
resistors and switch channels never become unconditional direct stage edges.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping

from netlist_decomposition.analysis import CircuitAnalysis, circuit_nets
from netlist_decomposition.engine import BlockTag
from netlist_decomposition.mos_interfaces import resolve_mos_terminals


def relations(analysis: CircuitAnalysis, *, kinds: Iterable[str] = (),
              members: Iterable[str] = (), nets: Iterable[str] = ()) -> tuple[BlockTag, ...]:
    """Filter original immutable tags; no kind catalog limits future relations.

    Kinds are alternatives; all requested members and nets must be present.
    Empty filters return all interpretations, including overlapping alternatives.
    """
    kinds, members, nets = frozenset(kinds), frozenset(members), frozenset(nets)
    return tuple(tag for tag in analysis.tags
                 if (not kinds or tag.kind in kinds) and members <= tag.members
                 and nets <= {net for _, net in tag.nets})


@dataclass(frozen=True)
class RelationEdge:
    kind: str
    space: str
    source: str
    target: str
    directed: bool
    witnesses: tuple[str, ...]
    members: frozenset[str]
    bindings: tuple[tuple[str, str], ...]
    properties: tuple[tuple[str, str], ...]
    scope: str = "flat"


@dataclass(frozen=True)
class ConditionalSwitch:
    tag: str
    endpoints: tuple[str, str]
    controls: tuple[tuple[str, int | None], ...]
    n_state: str
    p_state: str
    state: str
    members: frozenset[str]
    qualifications: tuple[str, ...]
    assumptions: tuple[str, ...]
    scope: str = "flat"


_SWITCH_ASSUMPTIONS = (
    "Ideal bidirectional MOS channel model: NMOS conducts at gate=1; PMOS at gate=0.",
    "Supplied binary values describe this query only; unassigned controls remain unknown.",
    "Parallel-channel connectivity suffices when either channel conducts in that ideal model.",
    "Body/rail membership is reported separately; rail sets do not establish equal voltages or domain pairings.",
    "Thresholds, channel voltage range, body diodes, powered domains and loading are not validated.",
    "No clock phase, charge transfer, forced node voltage or whole-block enable/disable is established.",
)


def switch_connectivity(analysis: CircuitAnalysis, *,
                        controls: Mapping[str, int] | None = None) -> tuple[ConditionalSwitch, ...]:
    """Evaluate literal parallel channels under explicit ideal binary controls.

    This is a topological ideal-switch interpretation, not an electrical proof.
    No input value or complementary clock is inferred from a net's name.
    """
    controls = dict(controls or {})
    if not set(controls) <= circuit_nets(analysis.circuit):
        raise ValueError("Switch controls refer to absent flat-scope nets")
    if any(type(value) is not int or value not in (0, 1) for value in controls.values()):
        raise ValueError("Switch control values must be integer 0 or 1")
    if (any(controls.get(net, 1) != 1 for net in analysis.vdd_nets)
            or any(controls.get(net, 0) != 0 for net in analysis.vss_nets)):
        raise ValueError("Control values contradict the declared binary rail roles")
    devices = {device.name: device for device in analysis.circuit.devices}
    result = []
    for tag in relations(analysis, kinds=("complementary_switch_channel",)):
        nc, pc = tag.net_for("n_control"), tag.net_for("p_control")
        endpoints = (tag.net_for("channel_1"), tag.net_for("channel_2"))
        if None in (*endpoints, nc, pc) or not tag.devices_for("nmos") or not tag.devices_for("pmos"):
            raise ValueError("Switch snapshot lacks its declared channel/control roles")
        n, p = controls.get(nc), controls.get(pc)
        ns = "unknown" if n is None else "conducting" if n == 1 else "open"
        ps = "unknown" if p is None else "conducting" if p == 0 else "open"
        state = "conducting" if "conducting" in (ns, ps) else "open" if ns == ps == "open" else "unknown"
        qualifications = []
        for role, railset in (("nmos", analysis.vss_nets), ("pmos", analysis.vdd_nets)):
            for name in tag.devices_for(role):
                resolved = resolve_mos_terminals(devices[name])
                body = () if resolved is None else (resolved.body,)
                qualifications.append(f"{name}:body=" + (body[0] if len(body) == 1 else "unresolved"))
                if resolved is not None:
                    qualifications.append(f"{name}:body_basis=" + resolved.body_basis)
                    for role, net in (("pwell", resolved.pwell), ("nwell", resolved.nwell)):
                        if net is not None:
                            qualifications.append(f"{name}:{role}=" + net)
                qualifications.append(f"{name}:body_rail_membership=" +
                                      ("matching_declared_class" if len(body) == 1 and body[0] in railset else "unresolved"))
        result.append(ConditionalSwitch(tag.id, endpoints, tuple(dict.fromkeys(((nc, n), (pc, p)))),
                                        ns, ps, state, tag.members, tuple(qualifications), _SWITCH_ASSUMPTIONS))
    return tuple(result)


def relation_edges(analysis: CircuitAnalysis) -> tuple[RelationEdge, ...]:
    """Project known interface relations without losing their original witnesses.

    Unprojected kinds remain available through ``relations``. A switch edge here
    is geometry only; ``typed_paths`` traverses it only under conducting query
    conditions. Combining edges do not assert weights or feedback sign.
    """
    result = []
    tag_ids = {tag.id for tag in analysis.tags}
    for tag in analysis.tags:
        props = dict(tag.properties)
        witnesses = tuple(dict.fromkeys((tag.id, *(value for key, value in tag.properties
                                                  if key.endswith("_tag") and value in tag_ids))))
        def add(kind, space, source, target, directed=True):
            if source is None or target is None:
                raise ValueError(f"Relation {tag.id} lacks its declared endpoints")
            result.append(RelationEdge(kind, space, source, target, directed, witnesses,
                                       tag.members, tag.nets, tag.properties))
        if tag.kind == "stage_signal_connection":
            add("direct", "block", props.get("producer_tag"), props.get("consumer_tag"))
        elif tag.kind == "capacitor_signal_connection":
            add("capacitor", "block", props.get("producer_tag"), props.get("consumer_tag"))
            add("capacitor", "net", tag.net_for("producer_output"), tag.net_for("consumer_input"), False)
        elif tag.kind == "resistive_input_connection":
            add("combining", "block", props.get("network_tag"), props.get("stage_tag"))
        elif tag.kind == "resistive_combining_network":
            for endpoint in ("endpoint_1", "endpoint_2"):
                add("combining", "net", tag.net_for(endpoint), tag.net_for("junction"), False)
        elif tag.kind == "complementary_switch_channel":
            add("switch", "net", tag.net_for("channel_1"), tag.net_for("channel_2"), False)
        elif tag.kind == "switched_capacitor_attachment":
            add("capacitor", "net", tag.net_for("junction"), tag.net_for("capacitor_other"), False)
        elif tag.kind == "current_transfer_branch":
            # The pair input and RF drain share one literal junction. Distinct
            # owner IDs retain that useful fact even though the net is identical.
            add("current_transfer", "block", props.get("input_tag"), tag.id)
        elif tag.kind == "output_pair_stage_connection":
            add("gate_drive", "block", props.get("producer_tag"), props.get("pair_tag"))
        elif tag.kind == "driven_rail_mos":
            add("gate_drive", "block", props.get("driver_tag"), tag.id)
        elif tag.kind == "source_output_gate_feed":
            add("resistor", "net", tag.net_for("resistor_endpoint"), tag.net_for("gate"), False)
            add("capacitor", "net", tag.net_for("capacitor_endpoint"), tag.net_for("gate"), False)
    return tuple(result)


@dataclass(frozen=True)
class RelationPath:
    vertices: tuple[str, ...]
    edges: tuple[RelationEdge, ...]
    conditions: tuple[ConditionalSwitch, ...] = ()


@dataclass(frozen=True)
class PathQuery:
    source: str
    target: str
    space: str
    kinds: tuple[str, ...]
    paths: tuple[RelationPath, ...]
    max_hops: int
    truncated: bool
    unresolved_switches: tuple[ConditionalSwitch, ...] = ()


def typed_paths(analysis: CircuitAnalysis, source: str, target: str, *,
                space: str = "block", kinds: Iterable[str] = ("direct",),
                controls: Mapping[str, int] | None = None, max_hops: int = 8,
                max_paths: int = 100) -> PathQuery:
    """Enumerate bounded simple typed paths, retaining every witness alternative.

    Defaults traverse direct stage attachments only. ``space='net'`` permits
    combining/capacitor geometry and explicitly conditioned switch channels.
    Such mixed paths describe attachments, never signal gain or stored charge.
    ``truncated`` concerns the path-count bound; ``max_hops`` always records the
    explicitly bounded search. There is no implicit global stage ordering.
    """
    kinds = tuple(dict.fromkeys(kinds))
    if space not in {"block", "net"} or not kinds or not set(kinds) <= {"direct", "capacitor", "combining", "switch", "current_transfer", "gate_drive", "resistor"}:
        raise ValueError("Choose a represented path space and explicit supported connection kinds")
    if type(max_hops) is not int or not 1 <= max_hops <= 64 or type(max_paths) is not int or not 1 <= max_paths <= 10000:
        raise ValueError("Path bounds require 1..64 hops and 1..10000 paths")
    identities = {tag.id for tag in analysis.tags} if space == "block" else circuit_nets(analysis.circuit)
    if source not in identities or target not in identities:
        raise ValueError("Path endpoints are absent from the selected identity space")
    states = {state.tag: state for state in switch_connectivity(analysis, controls=controls)} if "switch" in kinds else {}
    adjacency = {}
    for edge in relation_edges(analysis):
        if edge.space != space or edge.kind not in kinds:
            continue
        if edge.kind == "switch" and states[edge.witnesses[0]].state != "conducting":
            continue
        adjacency.setdefault(edge.source, []).append((edge.target, edge))
        if not edge.directed:
            adjacency.setdefault(edge.target, []).append((edge.source, edge))
    found = []
    def visit(vertices, edges):
        if len(found) > max_paths:
            return
        if vertices[-1] == target:
            conditions = tuple(states[e.witnesses[0]] for e in edges if e.kind == "switch")
            found.append(RelationPath(vertices, edges, conditions))
        elif len(edges) < max_hops:
            for next_vertex, edge in adjacency.get(vertices[-1], ()):
                if next_vertex not in vertices:
                    visit((*vertices, next_vertex), (*edges, edge))
    visit((source,), ())
    return PathQuery(source, target, space, kinds, tuple(found[:max_paths]), max_hops,
                     len(found) > max_paths, tuple(s for s in states.values() if s.state == "unknown"))
