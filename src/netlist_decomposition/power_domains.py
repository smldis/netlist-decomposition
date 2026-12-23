"""Noncircular, scoped evidence for local channel references and power interfaces.

Literal topology, reviewed interface roles and numeric source constraints remain
different claims. None alone proves powered logic, safe device voltages or a
Boolean signal domain. This module never recognizes logic or mutates rail sets.
"""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation, localcontext
from fractions import Fraction
import re
from typing import Iterable

from spice_canonical.canonical_netlist import Circuit, Device
from .device_capabilities import DeviceCapability, DeviceCapabilityProfile, device_capabilities
from .logic import LogicCellContract, circuit_digest


@dataclass(frozen=True)
class PowerPortPair:
    high: str
    low: str


@dataclass(frozen=True)
class PowerInterface:
    """Reviewed cell interface authority, independent of its Boolean behavior."""
    cell: str
    pins: tuple[str, ...]
    channel_pairs: tuple[PowerPortPair, ...]
    provenance: str
    high_body_pins: tuple[str, ...] = ()
    low_body_pins: tuple[str, ...] = ()
    isolation_pins: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        values = (self.pins, self.channel_pairs, self.high_body_pins, self.low_body_pins, self.isolation_pins)
        if not self.cell or not self.provenance.strip() or any(not isinstance(x, tuple) for x in values):
            raise ValueError("Power interface needs immutable pins/pairs and provenance")
        if (not self.pins or not all(isinstance(p, str) and p for p in self.pins)
                or len(set(self.pins)) != len(self.pins)):
            raise ValueError("Power interface pins must be unique and nonempty")
        roles = (*self.high_body_pins, *self.low_body_pins, *self.isolation_pins)
        if not set(roles) <= set(self.pins) or any(len(set(x)) != len(x) for x in values[2:]):
            raise ValueError("Body/isolation roles must reference distinct interface pins")
        if set(self.high_body_pins) & set(self.low_body_pins):
            raise ValueError("A body pin cannot have opposing declared roles")
        if len(set(self.channel_pairs)) != len(self.channel_pairs) or any(
                p.high == p.low or not {p.high, p.low} <= set(self.pins) for p in self.channel_pairs):
            raise ValueError("Channel pairs must name distinct represented ports")


def power_interface_from_logic_contract(contract: LogicCellContract) -> PowerInterface:
    """Reuse declared library port authority without recognizing a gate.

    A multi-domain aggregate contract needs explicit paired power interfaces;
    Cartesian products or body-pin intersections cannot manufacture the pairs.
    The supplied contract's function is irrelevant here. As with a manually
    constructed PowerInterface, its port declarations are caller authority.
    """
    high, low = contract.channel_high_pins, contract.channel_low_pins
    if not high and not low and len(contract.high_pins) == len(contract.low_pins) == 1:
        high, low = contract.high_pins, contract.low_pins
    if len(high) != 1 or len(low) != 1:
        raise ValueError("Power pairs require unique channel roles or a separate explicit multi-domain interface")
    return PowerInterface(contract.cell, contract.pins, (PowerPortPair(high[0], low[0]),),
        contract.provenance, tuple(p for p in contract.high_pins if p not in high),
        tuple(p for p in contract.low_pins if p not in low))


@dataclass(frozen=True)
class VoltageConstraint:
    device: str
    positive: str
    negative: str
    value: str
    parameter: str


@dataclass(frozen=True)
class PowerIssue:
    code: str
    witnesses: tuple[str, ...]
    nets: tuple[str, ...]
    detail: str


@dataclass(frozen=True)
class InterfacePowerBinding:
    instance: str
    cell: str
    channel_pairs: tuple[PowerPortPair, ...]
    high_body_nets: tuple[str, ...]
    low_body_nets: tuple[str, ...]
    isolation_nets: tuple[str, ...]
    provenance: str


@dataclass(frozen=True)
class ChannelReferencePath:
    polarity: str
    devices: tuple[str, ...]
    junction: str
    root: str
    endpoint_basis: str


@dataclass(frozen=True)
class SupplyPairEvidence:
    high: str
    low: str
    basis: str
    authority: str
    witnesses: tuple[str, ...]
    junctions: tuple[str, ...]
    voltage: str | None
    conditions: tuple[str, ...]
    voltage_witnesses: tuple[str, ...] = ()
    channel_paths: tuple[ChannelReferencePath, ...] = ()


@dataclass(frozen=True)
class PowerDomainEvidence:
    circuit_sha256: str
    devices: tuple[DeviceCapability, ...]
    voltages: tuple[VoltageConstraint, ...]
    pairs: tuple[SupplyPairEvidence, ...]
    interfaces: tuple[InterfacePowerBinding, ...]
    issues: tuple[PowerIssue, ...]

    def to_dict(self) -> dict:
        return asdict(self)


_NUMBER = re.compile(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)(meg|[tgkmunpf])?", re.I)
_SCALE = {"": "1", "t": "1e12", "g": "1e9", "meg": "1e6", "k": "1e3", "m": "1e-3",
          "u": "1e-6", "n": "1e-9", "p": "1e-12", "f": "1e-15"}


def _number(value: str) -> Fraction | None:
    if len(value) > 128:
        return None
    match = _NUMBER.fullmatch(value.strip())
    if match is None:
        return None
    try:
        decimal = Decimal(match[1])
        if not decimal.is_finite() or abs(decimal.as_tuple().exponent) > 300:
            return None
        number = Fraction(decimal) * Fraction(Decimal(_SCALE[(match[2] or "").lower()]))
    except (InvalidOperation, OverflowError):
        return None
    return number


def _decimal(value: Fraction) -> str:
    # All accepted source values have terminating base-ten expansions. Keep
    # exact addition even when, for example, a 1 V source rides on 1e30 V.
    with localcontext() as context:
        context.prec = len(str(abs(value.numerator))) + len(str(value.denominator)) + 2
        return format(Decimal(value.numerator) / Decimal(value.denominator), "f")


def _voltage_graph(constraints: tuple[VoltageConstraint, ...]):
    edges = defaultdict(list)
    for c in constraints:
        value = Fraction(c.value)
        edges[c.negative].append((c.positive, value, c.device))
        edges[c.positive].append((c.negative, -value, c.device))
    potentials, components, conflicts, issues = {}, {}, set(), []
    for root in sorted(edges):
        if root in potentials:
            continue
        potentials[root], components[root] = Fraction(0), root
        queue, nets, sources = deque([root]), set(), set()
        while queue:
            net = queue.popleft()
            nets.add(net)
            for neighbor, delta, source in edges[net]:
                sources.add(source)
                value = potentials[net] + delta
                if neighbor in potentials:
                    if potentials[neighbor] != value:
                        conflicts.add(root)
                else:
                    potentials[neighbor], components[neighbor] = value, root
                    queue.append(neighbor)
        if root in conflicts:
            issues.append(PowerIssue("inconsistent_voltage_constraints", tuple(sorted(sources)), tuple(sorted(nets)),
                                     "No relative voltage is trusted in this contradictory source component."))
    return edges, potentials, components, conflicts, issues


def _relative(high, low, graph):
    edges, potentials, components, conflicts, _ = graph
    if (high not in components or low not in components or components[high] != components[low]
            or components[high] in conflicts):
        return None, ()
    queue, seen = deque([(low, ())]), {low}
    while queue:
        net, sources = queue.popleft()
        if net == high:
            return potentials[high] - potentials[low], sources
        for neighbor, _, source in sorted(edges[net]):
            if neighbor not in seen:
                queue.append((neighbor, (*sources, source)))
                seen.add(neighbor)
    return None, ()


def _source_values(device: Device) -> tuple[Fraction, Fraction | None, str] | None:
    """Interpret exact constant source evidence retained by canonical.

    Accept one scalar DC/source parameter, or a source field containing DC value
    and optional AC magnitude/phase clauses in either order. Every clause operand
    must be numeric. Expressions, transient waveforms and duplicate fields remain
    unresolved. This is a bounded evidence interpretation, not netlist extraction.
    """
    pins = {c.pin: c.net for c in device.connections}
    if (device.type != "vsource" or device.black_box is not None or set(pins) != {"p", "n"}
            or len(device.connections) != 2 or not all(isinstance(n, str) and n for n in pins.values())):
        return None
    parameters = [(p.name.casefold(), p.value) for p in device.parameters]
    if any(k in {"waveform", "raw", "model", "source_type"} for k, _ in parameters):
        return None
    dc = [(k, v) for k, v in parameters if k in {"dc", "source"}]
    ac = [(k, v) for k, v in parameters if k in {"ac", "acmag"}]
    phases = [v for k, v in parameters if k == "acphase"]
    if len(dc) != 1 or len(ac) > 1 or len(phases) > 1:
        return None
    origin, raw = dc[0]
    value = _number(raw)
    magnitude = _number(ac[0][1]) if ac else Fraction(0)
    if phases and _number(phases[0]) is None:
        magnitude = None
    if value is not None:
        return value, magnitude, origin
    if origin != "source" or ac or phases:
        return None
    tokens, values = raw.split(), {}
    position = 0
    while position < len(tokens):
        key = tokens[position].casefold()
        if key not in {"dc", "ac"} or key in values or position + 1 == len(tokens):
            return None
        operand = _number(tokens[position + 1])
        if operand is None:
            return None
        values[key] = operand
        position += 2
        if key == "ac" and position < len(tokens) and tokens[position].casefold() not in {"dc", "ac"}:
            if _number(tokens[position]) is None:
                return None
            position += 1
    if "dc" not in values:
        return None
    return values["dc"], values.get("ac", Fraction(0)), "source"


def discover_power_domains(circuit: Circuit, *,
                           device_profiles: Iterable[DeviceCapabilityProfile] = (),
                           interfaces: Iterable[PowerInterface] = (),
                           max_depth: int = 4, max_paths: int = 128) -> PowerDomainEvidence:
    """Discover local reference evidence with no caller-supplied net role labels.

    Common-drain observations retain their oriented PMOS and NMOS source roots;
    they are useful supply hypotheses but also occur in analog circuits. Exact
    reviewed cell interfaces add declared roles. Independent numeric DC sources
    establish relative voltage, including series and floating source networks.
    Expressions, waveforms and inconsistent source networks stay unresolved.
    """
    capabilities = device_capabilities(circuit, profiles=device_profiles)
    if type(max_depth) is not int or not 1 <= max_depth <= 32 or type(max_paths) is not int or not 1 <= max_paths <= 4096:
        raise ValueError("Path bounds require depth 1..32 and paths 1..4096")
    interfaces = tuple(interfaces)
    if len({x.cell for x in interfaces}) != len(interfaces):
        raise ValueError("Duplicate power-interface cell identity")
    issues, constraints, bindings = [], [], []
    for d in circuit.devices:
        if d.type != "vsource":
            continue
        pins = {x.pin: x.net for x in d.connections}
        values = _source_values(d)
        if values is None:
            issues.append(PowerIssue("unresolved_voltage_source", (d.name,), tuple(sorted({n for n in pins.values() if isinstance(n, str) and n})),
                                     "Requires an exact p/n interface and one numeric DC value or exact constant DC/AC source clause."))
        else:
            constraints.append(VoltageConstraint(d.name, pins["p"], pins["n"], _decimal(values[0]), values[2]))
    constraints = tuple(sorted(constraints, key=lambda x: x.device))
    graph = _voltage_graph(constraints)
    issues.extend(graph[-1])

    # Physical source roots only: body/well roles are never substitutes.
    drains = defaultdict(lambda: {"n": [], "p": []})
    for cap in capabilities:
        d, s, g = cap.net("drain"), cap.net("source"), cap.net("gate")
        if cap.polarity and d and s and g and d != s:
            drains[d][cap.polarity].append(cap)
    observations = defaultdict(lambda: [set(), set()])
    for junction, polarities in drains.items():
        for p in polarities["p"]:
            for n in polarities["n"]:
                high, low = p.net("source"), n.net("source")
                if high != low:
                    observations[(high, low)][0].update((p.device, n.device))
                    observations[(high, low)][1].add(junction)
    pairs = []
    for (high, low), (witnesses, junctions) in sorted(observations.items()):
        voltage, sources = _relative(high, low, graph)
        authority = "topology_only" if voltage is None else "voltage_order" if voltage > 0 else "contradicted_voltage_order"
        pairs.append(SupplyPairEvidence(high, low, "opposite_polarity_common_drain_sources", authority,
            tuple(sorted(witnesses)), tuple(sorted(junctions)), None if voltage is None else _decimal(voltage),
            ("Channel-source geometry does not establish supply intent or powered operation.",
             "Body/isolation bias, model limits and signal levels remain separate requirements."), sources))

    # Extend literal source-root geometry through oriented, same-polarity MOS
    # channels. This can expose a represented tail return instead of leaving
    # every input-pair shared source as the terminal reference. No conduction,
    # gate bias or powered supply claim is attached to these paths.
    paths, cutoff = {}, set()
    for start in capabilities:
        if not start.polarity or not start.net("drain") or start.net("drain") == start.net("source"):
            continue
        found = []
        def visit(current, members, visited):
            root = current.net("source")
            if root in visited:
                return
            if len(found) >= max_paths:
                cutoff.add(start.device)
                return
            if root in circuit.pins:
                reason = "declared_boundary"
            elif current.net("body") == root:
                reason = ("implicit_source_body_tie" if current.body_basis == "implicit_source_tie"
                          else "source_body_tie")
            else:
                next_devices = drains.get(root, {}).get(current.polarity, ())
                if next_devices and len(members) >= max_depth:
                    cutoff.add(start.device)
                    return
                if next_devices:
                    for following in sorted(next_devices, key=lambda x: x.device):
                        if following.device not in members:
                            visit(following, (*members, following.device), visited | {root})
                    return
                reason = "unresolved_endpoint"
            found.append(ChannelReferencePath(start.polarity, members, start.net("drain"), root, reason))
        visit(start, (start.device,), {start.net("drain")})
        paths[start.device] = tuple(found)
    extended = defaultdict(set)
    for junction, polarities in drains.items():
        for p in polarities["p"]:
            for n in polarities["n"]:
                for pp in paths.get(p.device, ()):
                    for np in paths.get(n.device, ()):
                        if pp.root != np.root and len(pp.devices) + len(np.devices) > 2:
                            extended[(pp.root, np.root)].update((pp, np))
    for (high, low), channel_paths in sorted(extended.items()):
        voltage, sources = _relative(high, low, graph)
        authority = "topology_only" if voltage is None else "voltage_order" if voltage > 0 else "contradicted_voltage_order"
        ordered = tuple(sorted(channel_paths, key=lambda x: (x.junction, x.polarity, x.devices)))
        pairs.append(SupplyPairEvidence(high, low, "opposite_polarity_oriented_channel_paths", authority,
            tuple(sorted({m for p in ordered for m in p.devices})), tuple(sorted({p.junction for p in ordered})),
            None if voltage is None else _decimal(voltage),
            ("Oriented channel paths do not prove simultaneous conduction, current feed, or supply intent.",
             "Boundary and source/body-tie endpoints remain topology, not powered-domain authority."), sources, ordered))
    if cutoff:
        issues.append(PowerIssue("incomplete_channel_path_search", tuple(sorted(cutoff)), (),
                                 "Some channel paths exceeded the explicit depth/path bounds; emitted paths remain exact."))

    def bind(interface, instance, pins):
        mapped_pairs = tuple(PowerPortPair(pins[p.high], pins[p.low]) for p in interface.channel_pairs)
        if any(p.high == p.low for p in mapped_pairs):
            issues.append(PowerIssue("shorted_interface_channel_pair", (instance,), tuple(sorted(set(pins.values()))),
                                     "Distinct declared channel pins are shorted in this occurrence."))
            return
        bindings.append(InterfacePowerBinding(instance, interface.cell, mapped_pairs,
            tuple(pins[p] for p in interface.high_body_pins), tuple(pins[p] for p in interface.low_body_pins),
            tuple(pins[p] for p in interface.isolation_pins), interface.provenance))
        for pair in mapped_pairs:
            voltage, sources = _relative(pair.high, pair.low, graph)
            authority = "contradicted_voltage_order" if voltage is not None and voltage <= 0 else "declared_interface"
            pairs.append(SupplyPairEvidence(pair.high, pair.low, "reviewed_cell_power_interface", authority,
                (instance,), (), None if voltage is None else _decimal(voltage),
                ("A declared supply interface does not establish that power is present or within model limits.",), sources))

    for interface in interfaces:
        if circuit.name == interface.cell:
            if circuit.pins == interface.pins:
                bind(interface, "$scope", dict(zip(interface.pins, circuit.pins)))
            else:
                issues.append(PowerIssue("power_interface_mismatch", ("$scope",), circuit.pins,
                                         "Exact declared scope pin order does not match the reviewed interface."))
        for d in circuit.devices:
            identity = d.black_box.cell if d.black_box is not None else d.type
            if identity != interface.cell:
                continue
            pins = {c.pin: c.net for c in d.connections}
            if (len(pins) != len(d.connections) or set(pins) != set(interface.pins)
                    or not all(isinstance(net, str) and net for net in pins.values())
                    or (d.black_box is not None and d.black_box.pin_basis != "named")):
                issues.append(PowerIssue("power_interface_mismatch", (d.name,), tuple(sorted({n for n in pins.values() if isinstance(n, str) and n})),
                                         "Occurrence must carry every exact named interface pin once, bound to nonempty string nets."))
            else:
                bind(interface, d.name, pins)
    return PowerDomainEvidence(circuit_digest(circuit), capabilities, constraints, tuple(pairs),
                               tuple(bindings), tuple(issues))


def validate_power_evidence(circuit: Circuit, evidence: PowerDomainEvidence) -> None:
    """Reject stale/cross-scope snapshots; this is identity checking, not reproof.

    Externally supplied evidence remains trusted producer data. No semantic
    authentication or model/voltage qualification follows from a digest match.
    """
    if evidence.circuit_sha256 != circuit_digest(circuit):
        raise ValueError("Power evidence does not match this exact canonical circuit scope")
