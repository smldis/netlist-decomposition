"""Neutral recurrence/branch explanations for inspecting level-transfer circuits.

The name describes the user's question, not a classifier: a latch, an analog
cross-coupled load and a level-shifter can expose the same literal relations.
No transfer table, stable state, powered domain or voltage compatibility follows
from these relations. Existing bound Boolean evidence is reused only to compare
control functions under its own explicit binary assumptions.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, is_dataclass
from itertools import combinations, product

from spice_canonical.canonical_netlist import Circuit, Device
from .control_drivers import ControlDriver, ControlLogicView, explain_control_driver, validate_control_logic
from .logic import circuit_digest
from .mos_interfaces import resolve_mos_terminals
from .power_domains import PowerDomainEvidence, SupplyPairEvidence, validate_power_evidence


def _json_value(value):
    if is_dataclass(value):
        return _json_value(asdict(value))
    if isinstance(value, dict):
        return {key: _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted(_json_value(item) for item in value)
    return value


@dataclass(frozen=True)
class ChannelConnection:
    device: str
    polarity: str
    drain: str
    gate: str
    source: str
    body: str
    model_identities: tuple[str, ...]
    body_basis: str = "explicit_terminal"
    pwell: str | None = None
    nwell: str | None = None


@dataclass(frozen=True)
class NetAttachment:
    net: str
    device: str
    device_type: str
    terminal: str


@dataclass(frozen=True)
class BranchPath:
    """Ordered drain-to-source incidence, not a proved conducting path."""
    start: str
    endpoint: str
    channels: tuple[ChannelConnection, ...]

    @property
    def members(self) -> tuple[str, ...]:
        return tuple(channel.device for channel in self.channels)

    @property
    def controls(self) -> tuple[str, ...]:
        return tuple(channel.gate for channel in self.channels)


@dataclass(frozen=True)
class ControlFunction:
    net: str
    status: str
    inputs: tuple[str, ...]
    table: tuple[int, ...]
    driver: ControlDriver | None
    assumptions: tuple[str, ...]


@dataclass(frozen=True)
class ComplementaryControls:
    controls: tuple[str, str]
    status: str
    inputs: tuple[str, ...]
    tables: tuple[tuple[int, ...], tuple[int, ...]]
    functions: tuple[ControlFunction, ControlFunction]
    counterexample: tuple[tuple[str, int], ...] = ()
    claim: str = "binary_function_relation_only"


@dataclass(frozen=True)
class RecurrenceBranches:
    paths: tuple[BranchPath, BranchPath]
    reference: str
    common_controls: tuple[str, ...]
    recurrence_controls: tuple[str, ...]
    entry_controls: ComplementaryControls
    controls: tuple[ControlFunction, ...]
    supply_facts: tuple[SupplyPairEvidence, ...] = ()
    claim: str = "disjoint_oriented_opposite_polarity_branches"


@dataclass(frozen=True)
class CrossCoupledCore:
    members: tuple[str, str]
    polarity: str
    source: str
    nodes: tuple[str, str]
    channels: tuple[ChannelConnection, ChannelConnection]
    branches: tuple[RecurrenceBranches, ...]
    attachments: tuple[NetAttachment, ...]
    source_is_port: bool
    source_declared_roles: tuple[str, ...]
    paths_truncated: bool
    claim: str = "reciprocal_gate_drain_connections_with_shared_source"


@dataclass(frozen=True)
class LevelTransferExplanation:
    circuit: str
    circuit_sha256: str
    cores: tuple[CrossCoupledCore, ...]
    max_depth: int
    max_paths: int
    max_control_inputs: int
    issues: tuple[str, ...]
    unresolved: tuple[str, ...] = (
        "Reciprocal coupling does not establish regeneration, a stable state, startup or a level-transfer function.",
        "Source/reference topology and supply facts do not establish powered domains, gate voltage compatibility or device limits.",
        "Complementary Boolean functions retain binary input/power assumptions and do not establish analog threshold or timing compatibility.",
        "Ordered channel paths retain orientation and body connections; conduction requires separate channel-model and control evidence.",
        "External attachments and overlapping recurrence cores remain present; no core is an isolated or exclusive circuit decomposition.",
    )

    def to_dict(self) -> dict:
        return _json_value(self)


def _channel(device: Device) -> ChannelConnection | None:
    terminals = resolve_mos_terminals(device)
    if (device.type not in {"nmos", "pmos"} or terminals is None
            or terminals.drain == terminals.source):
        return None
    identities = tuple(sorted(set(
        [p.value for p in device.parameters if p.name.casefold() in {"model", "source_type"}]
        + ([device.black_box.cell] if device.black_box else []))))
    return ChannelConnection(device.name, device.type, terminals.drain, terminals.gate,
                             terminals.source, terminals.body, identities,
                             terminals.body_basis, terminals.pwell, terminals.nwell)


def _control(view: ControlLogicView | None, net: str, bound: int) -> ControlFunction:
    if view is None:
        return ControlFunction(net, "unproved", (), (), None, ("No bound Boolean control evidence supplied.",))
    driver = explain_control_driver(view, net, max_inputs=bound)
    if driver.status == "proved_from_binary_ports":
        return ControlFunction(net, "proved_binary_function", driver.inputs, driver.table, driver, driver.assumptions)
    # A gate-only external input is a conditional identity, never a proved
    # driven voltage/domain. Reuse the driver's literal boundary audit.
    if (driver.status == "unresolved" and len(driver.boundaries) == 1
            and driver.boundaries[0].net == net and driver.boundaries[0].kind == "binary_input_port"):
        return ControlFunction(net, "assumed_binary_port", (net,), (0, 1), driver,
                               ("This gate-only external input is assumed binary; its voltage domain and source are unproved.",))
    return ControlFunction(net, "unproved", driver.inputs, driver.table, driver, driver.assumptions)


def _compare(first: ControlFunction, second: ControlFunction, bound: int) -> ComplementaryControls:
    allowed = {"proved_binary_function", "assumed_binary_port"}
    inputs = tuple(sorted(set(first.inputs) | set(second.inputs)))
    controls, functions = (first.net, second.net), (first, second)
    if first.status not in allowed or second.status not in allowed or len(inputs) > bound:
        return ComplementaryControls(controls, "unproved", inputs, ((), ()), functions)
    tables = [[], []]
    witness = None
    for bits in product((0, 1), repeat=len(inputs)):
        values = dict(zip(inputs, bits))
        outputs = []
        for i, function in enumerate(functions):
            index = 0
            for net in function.inputs:
                index = (index << 1) | values[net]
            outputs.append(function.table[index])
            tables[i].append(outputs[-1])
        if outputs[0] == outputs[1] and witness is None:
            witness = tuple(zip(inputs, bits))
    # Independent port pairs are unresolved, rather than labelled physically
    # non-complementary: their external source may constrain joint values.
    independent_ports = all(function.status == "assumed_binary_port" for function in functions) and first.net != second.net
    status = "unproved" if independent_ports else "proved_binary_functions" if witness is None else "not_complementary_binary_functions"
    return ComplementaryControls(controls, status, inputs, (tuple(tables[0]), tuple(tables[1])), functions,
                                 witness if witness is not None else ())


def _paths(start: str, channels: tuple[ChannelConnection, ...], forbidden: frozenset[str],
           stops: frozenset[str], max_depth: int, max_paths: int) -> tuple[tuple[BranchPath, ...], bool]:
    adjacency = {}
    for channel in channels:
        if channel.device not in forbidden:
            adjacency.setdefault(channel.drain, []).append(channel)
    found = []
    truncated = False

    def walk(net, members, visited):
        nonlocal truncated
        for channel in adjacency.get(net, ()):
            if channel.source in visited or channel.device in {item.device for item in members}:
                continue
            if len(found) >= max_paths:
                truncated = True
                return
            path = (*members, channel)
            found.append(BranchPath(start, channel.source, path))
            if channel.source not in stops:
                if len(path) < max_depth:
                    walk(channel.source, path, visited | {channel.source})
                elif any(next_channel.source not in visited | {channel.source}
                         for next_channel in adjacency.get(channel.source, ())):
                    truncated = True

    walk(start, (), frozenset({start}))
    return tuple(found), truncated


def explain_level_transfer(circuit: Circuit, *, control_view: ControlLogicView | None = None,
                           power_evidence: PowerDomainEvidence | None = None,
                           max_depth: int = 4, max_paths: int = 64,
                           max_control_inputs: int = 12) -> LevelTransferExplanation:
    """Explain exact recurrence and branch/control relations without classifying.

    One call answers which devices couple reciprocally, what ordered opposite
    polarity paths attach each state node to a common reference, which entry
    controls are independently complementary, and what remains unproved.
    Parsing and recognition stay with their existing owners. Missing optional
    evidence preserves topology, never silently enables a behavioral claim.
    """
    if (type(max_depth) is not int or not 1 <= max_depth <= 16
            or type(max_paths) is not int or not 1 <= max_paths <= 1024
            or type(max_control_inputs) is not int or not 0 <= max_control_inputs <= 12):
        raise ValueError("Bounds require depth 1..16, paths 1..1024 and control inputs 0..12")
    names = [device.name for device in circuit.devices]
    if not all(names) or len(set(names)) != len(names):
        raise ValueError("Level-transfer inspection requires unique nonempty device identities")
    digest = circuit_digest(circuit)
    if control_view is not None:
        validate_control_logic(control_view)
        if control_view.circuit_sha256 != digest or control_view.circuit != circuit:
            raise ValueError("Control evidence belongs to a different circuit/scope")
    if power_evidence is not None:
        validate_power_evidence(circuit, power_evidence)
    supply_pairs = power_evidence.pairs if power_evidence is not None else ()
    high = frozenset(control_view.result.vdd_nets) if control_view else frozenset()
    low = frozenset(control_view.result.vss_nets) if control_view else frozenset()
    channels, issues = [], []
    for device in sorted(circuit.devices, key=lambda item: item.name):
        channel = _channel(device)
        if channel is not None:
            channels.append(channel)
        elif device.type in {"nmos", "pmos", "mosfet"}:
            issues.append("unusable_or_degenerate_channel:" + device.name)
    channels = tuple(channels)
    controls = {}

    def control(net):
        if net not in controls:
            controls[net] = _control(control_view, net, max_control_inputs)
        return controls[net]

    cores = []
    for first, second in combinations(channels, 2):
        if (first.polarity != second.polarity or first.source != second.source
                or first.drain == second.drain or first.gate != second.drain or second.gate != first.drain
                or first.source in {first.drain, second.drain}):
            continue
        nodes = first.drain, second.drain
        core_members = frozenset((first.device, second.device))
        opposite = tuple(channel for channel in channels if channel.polarity != first.polarity)
        left, left_truncated = _paths(nodes[0], opposite, core_members, high | low | frozenset(nodes), max_depth, max_paths)
        right, right_truncated = _paths(nodes[1], opposite, core_members, high | low | frozenset(nodes), max_depth, max_paths)
        branches = []
        for a, b in product(left, right):
            if (a.endpoint != b.endpoint or a.endpoint in {*nodes, first.source}
                    or set(a.members) & set(b.members)
                    or any(channel.source in nodes for channel in (*a.channels, *b.channels))):
                continue
            all_controls = tuple(dict.fromkeys((*a.controls, *b.controls)))
            pair = (first.source, a.endpoint) if first.polarity == "pmos" else (a.endpoint, first.source)
            branches.append(RecurrenceBranches((a, b), a.endpoint,
                tuple(sorted(set(a.controls) & set(b.controls))),
                tuple(sorted(set(all_controls) & set(nodes))),
                _compare(control(a.controls[0]), control(b.controls[0]), max_control_inputs),
                tuple(control(net) for net in all_controls),
                tuple(item for item in supply_pairs if (item.high, item.low) == pair)))
        attachments = tuple(NetAttachment(pin.net, device.name, device.type, pin.pin)
            for device in sorted(circuit.devices, key=lambda item: item.name) if device.name not in core_members
            for pin in device.connections if pin.net in nodes)
        roles = ("declared_high",) if first.source in high else ("declared_return",) if first.source in low else ()
        cores.append(CrossCoupledCore((first.device, second.device), first.polarity, first.source, nodes,
            (first, second), tuple(branches), attachments, first.source in circuit.pins, roles,
            left_truncated or right_truncated))
    return LevelTransferExplanation(circuit.name, digest, tuple(cores), max_depth, max_paths,
                                    max_control_inputs, tuple(issues))
