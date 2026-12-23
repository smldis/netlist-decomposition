"""Automatic reference provenance over explicit terminal dependencies.

The graph records potential dependencies, not solved operating points: a gate
or source can affect a MOS drain, and a resistor couples its ends. This does
not make the gate a fixed bias, establish causality, or prove a current ratio.
Signal and reference roles may coexist. Capacitor coupling stays opt-in.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Iterable

from spice_canonical.canonical_netlist import Circuit
from .engine import BlockTag
from .graph_algorithms import strongly_connected
from .logic import circuit_digest
from .mos_interfaces import resolve_mos_terminals


DC_DEPENDENCIES = ("gate_to_drain", "source_to_drain", "resistive_coupling", "source_output_control")


@dataclass(frozen=True)
class BiasDependency:
    id: str
    source: str
    target: str
    kind: str
    device: str
    source_terminal: str
    target_terminal: str
    witnesses: tuple[str, ...]


@dataclass(frozen=True)
class BiasGateConsumer:
    device: str
    gate: str
    source: str
    drain: str
    body: str
    body_basis: str
    pwell: str | None
    nwell: str | None
    drain_producers: tuple[str, ...]
    diode_references: tuple[str, ...]
    witness_tags: tuple[str, ...]
    stage_tags: tuple[str, ...]
    roles: tuple[str, ...]


@dataclass(frozen=True)
class BiasBoundary:
    net: str
    kind: str
    devices: tuple[str, ...]
    witnesses: tuple[str, ...] = ()


@dataclass(frozen=True)
class BiasReferenceGroup:
    reference: tuple[str, ...]
    source: str
    control_nets: tuple[str, ...]
    output_branches: tuple[tuple[str, ...], ...]
    output_nets: tuple[str, ...]
    witnesses: tuple[str, ...]


@dataclass(frozen=True)
class BiasComponent:
    nets: tuple[str, ...]
    dependencies: tuple[str, ...]
    kind: str


@dataclass(frozen=True)
class BiasNetwork:
    circuit: str
    circuit_sha256: str
    nets: tuple[str, ...]
    devices: tuple[str, ...]
    rails: tuple[str, ...]
    dependencies: tuple[BiasDependency, ...]
    consumers: tuple[BiasGateConsumer, ...]
    boundaries: tuple[BiasBoundary, ...]
    references: tuple[BiasReferenceGroup, ...]
    components: tuple[BiasComponent, ...]
    issues: tuple[str, ...]
    assumptions: tuple[str, ...] = (
        "Edges are literal potential terminal dependencies, not voltage/current equations or causal direction proofs.",
        "Diode ties, shared references and mirror witnesses do not establish a fixed bias or a current ratio.",
        "Signal and bias dependencies may coexist; cycles do not establish a unique operating point or startup.",
        "Capacitor coupling is excluded from default reference traversal; independent sources are boundaries, not wires.",
    )

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class BiasPath:
    nets: tuple[str, ...]
    dependencies: tuple[str, ...]
    stop: str


@dataclass(frozen=True)
class BiasTrace:
    circuit_sha256: str
    start: str
    direction: str
    kinds: tuple[str, ...]
    paths: tuple[BiasPath, ...]
    boundaries: tuple[BiasBoundary, ...]
    consumers: tuple[BiasGateConsumer, ...]
    components: tuple[BiasComponent, ...]
    max_hops: int
    max_paths: int
    truncated: bool

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class SharedBiasRoot:
    net: str
    kind: str
    targets: tuple[str, ...]
    witnesses: tuple[str, ...]


@dataclass(frozen=True)
class BiasProvenance:
    net: str
    direct_consumers: tuple[BiasGateConsumer, ...]
    reference_groups: tuple[BiasReferenceGroup, ...]
    upstream: BiasTrace
    dependency_classes: tuple[str, ...]
    fixed_bias: str = "unproved"

    def to_dict(self) -> dict:
        return asdict(self)


def _passive(device):
    if device.type not in {"resistor", "capacitor", "isource", "vsource"} or device.black_box is not None:
        return None
    pins = {pin.pin: pin.net for pin in device.connections}
    return pins if len(device.connections) == 2 and set(pins) == {"p", "n"} and all(pins.values()) and pins["p"] != pins["n"] else None


def build_bias_network(circuit: Circuit, tags: Iterable[BlockTag] = (), *,
                       vdd_nets: Iterable[str] = (), vss_nets: Iterable[str] = ()) -> BiasNetwork:
    """Collect reference/gate dependencies without per-instance bias labels.

    Supplied tags are a trusted matching snapshot, as in CircuitAnalysis. This
    consumer checks references, but does not re-run their producer predicates.
    Canonical roles and current-path witnesses supply boundary distinctions.
    """
    tags = tuple(tags)
    devices = {d.name: d for d in circuit.devices}
    if len(devices) != len(circuit.devices) or not all(devices):
        raise ValueError("Bias network requires unique nonempty device identities")
    nets = tuple(sorted(set(circuit.pins) | {p.net for d in circuit.devices for p in d.connections if p.net}))
    if any(not tag.members <= devices.keys() or any(net not in nets for _, net in tag.nets) for tag in tags):
        raise ValueError("Bias witnesses refer to absent circuit identities")
    if len({t.id for t in tags}) != len(tags):
        raise ValueError("Bias witnesses require unique tag identities")
    rails = frozenset((*vdd_nets, *vss_nets))
    if not rails <= set(nets) or not all(rails):
        raise ValueError("Bias rail declarations refer to absent/empty nets")
    mos = {name: p for name, d in devices.items() if d.type in {"nmos", "pmos"}
           and (p := resolve_mos_terminals(d)) is not None and p.drain != p.source}
    by_device = {name: tuple(t.id for t in tags if name in t.members) for name in devices}
    stage_kinds = {"amplification_stage", "amplification_stage_candidate", "source_follower_stage"}
    signal_nets = {net for t in tags if t.kind in stage_kinds for role, net in t.nets
                   if role.startswith("in_") or (t.kind == "source_follower_stage" and role == "input")}
    reference_nets = {t.net_for("bias") for t in tags if t.kind in {"current_mirror_block", "current_mirror_block_candidate"}}
    reference_nets |= {t.net_for("drain") for t in tags if t.kind == "voltage_bias"}
    rows, boundaries, consumers, issues = [], [], [], []

    def edge(source, target, kind, name, first, second, witnesses=()):
        if source != target:
            rows.append((source, target, kind, name, first, second, tuple(witnesses)))

    for name, p in mos.items():
        edge(p.gate, p.drain, "gate_to_drain", name, "g", "d", by_device[name])
        edge(p.source, p.drain, "source_to_drain", name, "s", "d", by_device[name])
        producer = tuple(other for other, q in mos.items() if q.drain == p.gate)
        diode = tuple(other for other in producer if mos[other].gate == p.gate)
        roles = []
        if p.gate in reference_nets or diode:
            roles.append("reference_connected_gate")
        if p.gate in signal_nets:
            roles.append("recognized_signal_input")
        if p.gate in circuit.pins:
            roles.append("external_port")
        if not roles:
            roles.append("unclassified_gate_dependency")
        consumers.append(BiasGateConsumer(name, p.gate, p.source, p.drain, p.body, p.body_basis,
            p.pwell, p.nwell, producer, diode, by_device[name],
            tuple(t.id for t in tags if t.kind in stage_kinds and name in t.members), tuple(roles)))
    for d in circuit.devices:
        p = _passive(d)
        if p is not None:
            if d.type in {"resistor", "capacitor"}:
                kind = "resistive_coupling" if d.type == "resistor" else "capacitive_coupling"
                edge(p["p"], p["n"], kind, d.name, "p", "n", by_device[d.name])
                edge(p["n"], p["p"], kind, d.name, "n", "p", by_device[d.name])
            else:
                for terminal in ("p", "n"):
                    boundaries.append(BiasBoundary(p[terminal], "ideal_current_source_terminal" if d.type == "isource"
                                                   else "voltage_source_terminal", (d.name,), by_device[d.name]))
        elif d.name not in mos:
            issues.append(f"unresolved_dependency_interface:{d.name}")
            for net in dict.fromkeys(pin.net for pin in d.connections if pin.net):
                boundaries.append(BiasBoundary(net, "unresolved_device_attachment", (d.name,), by_device[d.name]))
    for t in tags:
        if t.kind == "tail_current_path" and dict(t.properties).get("mechanism") == "boundary_terminal":
            net = t.net_for("common_source")
            if net in circuit.pins:
                boundaries.append(BiasBoundary(net, "external_current_path", t.devices_for("input_pair"), (t.id,)))
        # These roles specifically establish source-output incidence; ordinary
        # source/gate sharing cannot silently reverse the analog signal route.
        names = t.devices_for("source_output_device")
        if t.kind == "source_follower_stage":
            names = t.devices_for("follower")
        if t.kind == "complementary_source_output_pair":
            names = (*t.devices_for("n_source_device"), *t.devices_for("p_source_device"))
        for name in names:
            if name in mos and t.net_for("output") == mos[name].source:
                p = mos[name]
                edge(p.gate, p.source, "source_output_control", name, "g", "s", (t.id,))
    for net in circuit.pins:
        attached = tuple(d.name for d in circuit.devices if any(p.net == net for p in d.connections))
        if net in rails:
            continue
        diode = tuple(name for name, p in mos.items() if p.drain == p.gate == net)
        gates = tuple(name for name, p in mos.items() if p.gate == net)
        if diode:
            boundaries.append(BiasBoundary(net, "external_diode_reference_port", diode,
                                           tuple(t.id for t in tags if set(diode) & t.members)))
        if gates:
            boundaries.append(BiasBoundary(net, "signal_input_port" if net in signal_nets else "gate_control_port", gates))
        boundaries.append(BiasBoundary(net, "circuit_port", attached))
    boundaries.extend(BiasBoundary(net, "declared_supply_reference", ()) for net in sorted(rails))
    dependencies = tuple(BiasDependency(f"bias_dependency:{i}", *row) for i, row in enumerate(dict.fromkeys(rows), 1))
    grouped = {}
    for t in tags:
        if t.kind not in {"current_mirror_block", "current_mirror_block_candidate"}:
            continue
        reference = t.devices_for("voltage_bias") or t.devices_for("voltage_branch")
        output = t.devices_for("current_mirror_branch") or t.devices_for("current_branch")
        source = t.net_for("common_source")
        if not reference or not output or source is None or any(n not in mos for n in (*reference, *output)):
            continue
        grouped.setdefault((reference, source), []).append((t, output))
    references = tuple(BiasReferenceGroup(reference, source, tuple(dict.fromkeys(mos[n].gate for n in reference)),
        tuple(dict.fromkeys(output for _, output in group)), tuple(dict.fromkeys(t.net_for("output") for t, _ in group)),
        tuple(t.id for t, _ in group)) for (reference, source), group in grouped.items())
    active = tuple(e for e in dependencies if e.kind in DC_DEPENDENCIES and e.source not in rails and e.target not in rails)
    components = []
    for component in strongly_connected(tuple(n for n in nets if n not in rails), ((e.source, e.target) for e in active)):
        if len(component) < 2:
            continue
        internal = tuple(e for e in active if e.source in component and e.target in component)
        kind = "oriented_control_cycle" if any(e.kind in {"gate_to_drain", "source_output_control"} for e in internal) else "terminal_coupling_cycle"
        components.append(BiasComponent(component, tuple(e.id for e in internal), kind))
    return BiasNetwork(circuit.name, circuit_digest(circuit), nets, tuple(devices), tuple(sorted(rails)), dependencies,
                       tuple(consumers), tuple(dict.fromkeys(boundaries)), references, tuple(components), tuple(issues))


def validate_bias_network(circuit: Circuit, network: BiasNetwork) -> None:
    """Validate saved scope; supplied graph semantics retain producer authority."""
    if network.circuit != circuit.name or network.circuit_sha256 != circuit_digest(circuit):
        raise ValueError("Bias network belongs to a different canonical circuit")


def trace_bias(network: BiasNetwork, net: str, *, direction: str = "upstream",
               kinds: Iterable[str] = DC_DEPENDENCIES, max_hops: int = 12,
               max_paths: int = 256, include_rails: bool = False) -> BiasTrace:
    """Trace bounded simple dependency paths, preserving cycles and frontiers.

    A reached boundary is evidence, not necessarily the only producer. Ports
    with internal attachments remain traversable. Supply references terminate
    paths by default so a shared rail does not merge every bias lineage.
    """
    kinds = tuple(dict.fromkeys(kinds))
    if net not in network.nets or direction not in {"upstream", "downstream"}:
        raise ValueError("Choose a represented net and upstream/downstream direction")
    if not kinds or not set(kinds) <= {*DC_DEPENDENCIES, "capacitive_coupling"}:
        raise ValueError("Choose supported explicit dependency kinds")
    if type(max_hops) is not int or not 1 <= max_hops <= 64 or type(max_paths) is not int or not 1 <= max_paths <= 10000:
        raise ValueError("Bias query bounds require 1..64 hops and 1..10000 paths")
    adjacency = {}
    for e in network.dependencies:
        if e.kind in kinds:
            start, end = (e.target, e.source) if direction == "upstream" else (e.source, e.target)
            adjacency.setdefault(start, []).append((end, e.id))
    paths, reached, truncated = [], {net}, False

    def append(nodes, edges, stop):
        nonlocal truncated
        if len(paths) == max_paths:
            truncated = True
            return False
        paths.append(BiasPath(nodes, edges, stop))
        return True

    def visit(nodes, edges):
        nonlocal truncated
        current = nodes[-1]
        reached.add(current)
        if current in network.rails and not include_rails:
            return append(nodes, edges, "supply_reference")
        options = adjacency.get(current, ())
        if not options:
            return append(nodes, edges, "no_represented_dependency")
        if len(edges) == max_hops:
            truncated = True
            return append(nodes, edges, "hop_bound")
        for other, edge in options:
            reached.add(other)
            if other in nodes:
                if not append((*nodes, other), (*edges, edge), "dependency_cycle"):
                    return False
            elif not visit((*nodes, other), (*edges, edge)):
                return False
        return True

    visit((net,), ())
    return BiasTrace(network.circuit_sha256, net, direction, kinds, tuple(paths),
        tuple(b for b in network.boundaries if b.net in reached),
        tuple(c for c in network.consumers if c.gate in reached),
        tuple(c for c in network.components if set(c.nets) & reached), max_hops, max_paths, truncated)


def shared_bias_roots(network: BiasNetwork, nets: Iterable[str], **trace_options) -> tuple[SharedBiasRoot, ...]:
    """Find common represented nonrail boundary dependencies, not fixed sources.

    This query rejects truncated traces: incomplete exploration cannot justify
    an exhaustive shared-root answer. Call trace_bias for partial evidence.
    """
    targets = tuple(dict.fromkeys(nets))
    if len(targets) < 2:
        raise ValueError("Shared dependencies need at least two distinct target nets")
    traces = tuple(trace_bias(network, n, direction="upstream", **trace_options) for n in targets)
    if any(t.truncated for t in traces):
        raise ValueError("Shared-root query exceeded its bounds; inspect partial trace_bias results")
    roots = {}
    for target, trace in zip(targets, traces):
        for boundary in trace.boundaries:
            if boundary.net not in network.rails and boundary.kind != "circuit_port":
                roots.setdefault((boundary.net, boundary.kind), []).append((target, boundary.witnesses))
    return tuple(SharedBiasRoot(net, kind, tuple(dict.fromkeys(target for target, _ in rows)),
        tuple(dict.fromkeys(w for _, witnesses in rows for w in witnesses)))
        for (net, kind), rows in roots.items() if len({target for target, _ in rows}) > 1)


def explain_bias(network: BiasNetwork, net: str, **trace_options) -> BiasProvenance:
    """Explain one reference's consumers, upstream roles and unresolved roots.

    Classes report observed dependencies, never an exclusive circuit purpose.
    In particular, a signal-fed diode reference remains signal-dependent even
    when another tag calls its branch a voltage bias or current mirror.
    """
    upstream = trace_bias(network, net, direction="upstream", **trace_options)
    boundary_kinds = {b.kind for b in upstream.boundaries}
    classes = []
    for role, label in (("signal_input_port", "recognized_signal_dependency"),
                        ("external_current_path", "external_current_boundary_dependency"),
                        ("external_diode_reference_port", "external_reference_port_dependency"),
                        ("ideal_current_source_terminal", "ideal_current_source_dependency"),
                        ("gate_control_port", "external_gate_control_dependency"),
                        ("voltage_source_terminal", "voltage_source_dependency"),
                        ("unresolved_device_attachment", "unresolved_interface_dependency")):
        if role in boundary_kinds:
            classes.append(label)
    if upstream.components:
        classes.append("coupled_or_cyclic_dependencies")
    if any(path.stop == "no_represented_dependency" for path in upstream.paths):
        classes.append("open_dependency_frontier")
    if upstream.truncated:
        classes.append("unexplored_dependencies_remain")
    if any(e.kind == "capacitive_coupling" and net in (e.source, e.target) for e in network.dependencies):
        classes.append("separate_capacitive_attachment")
    return BiasProvenance(net, tuple(c for c in network.consumers if c.gate == net),
        tuple(r for r in network.references if net in r.control_nets), upstream, tuple(classes))
