"""Scoped Boolean driver provenance and conditional CMOS rail paths.

These queries consume a validated immutable view. They neither rerun analog
recognition nor join hierarchical/flat objects by name. A conducting clamp
channel does not establish a node voltage or whole-block shutdown.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
from itertools import product
import json
from typing import Iterable

from spice_canonical.canonical_netlist import Circuit, Device
from .mos_interfaces import resolve_mos_terminals
from .logic import (
    LogicCellContract, LogicGate, LogicIssue, LogicResult, LogicInputLoad, _exportable, _output_view, _input_only_load,
    channel_supply_nets, circuit_digest, recognize_logic,
)


def _result_digest(result: LogicResult) -> str:
    return hashlib.sha256(json.dumps(result.to_dict(), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class ControlLogicView:
    circuit: Circuit
    result: LogicResult
    circuit_sha256: str
    result_sha256: str


def bind_control_logic(circuit: Circuit, result: LogicResult | None = None, *,
                       library: Iterable[LogicCellContract] = (), definitions: Iterable[Circuit] = (),
                       vdd_nets: Iterable[str] | None = None, vss_nets: Iterable[str] | None = None,
                       max_inputs: int | None = None, max_devices: int | None = None,
                       recognize_transistors: bool | None = None,
                       input_loads: Iterable[LogicInputLoad] | None = None) -> ControlLogicView:
    """Derive a view, or validate supplied evidence against this exact Circuit.

    Supplying a prior result rederives it once, with the same library authority;
    a matching circuit name alone is insufficient. Subsequent queries only
    check immutable content digests and never repeat recognition.
    """
    high = tuple(vdd_nets) if vdd_nets is not None else result.vdd_nets if result else ()
    low = tuple(vss_nets) if vss_nets is not None else result.vss_nets if result else ()
    inputs = max_inputs if max_inputs is not None else result.max_inputs if result else 6
    devices = max_devices if max_devices is not None else result.max_devices if result else 32
    transistors = recognize_transistors if recognize_transistors is not None else result.recognize_transistors if result else True
    actual = recognize_logic(circuit, vdd_nets=high, vss_nets=low, library=library,
                             definitions=definitions, max_inputs=inputs, max_devices=devices,
                             recognize_transistors=transistors,
                             input_loads=tuple(input_loads) if input_loads is not None else result.input_loads if result else ())
    if result is not None and actual != result:
        raise ValueError("Supplied LogicResult is stale or incompatible with this circuit, scope or authority")
    return ControlLogicView(circuit, actual, circuit_digest(circuit), _result_digest(actual))


def validate_control_logic(view: ControlLogicView) -> None:
    """Check saved view integrity without recognition; this does not authenticate a file.

    Deserializers must preserve the stored digests, never regenerate them from
    mismatched components. Use bind_control_logic for newly supplied evidence.
    """
    if (circuit_digest(view.circuit) != view.circuit_sha256 or _result_digest(view.result) != view.result_sha256
            or view.circuit.name != view.result.circuit or view.circuit.pins != view.result.pins):
        raise ValueError("ControlLogicView content or scope changed; bind the current circuit again")


@dataclass(frozen=True)
class TerminalAttachment:
    device: str
    terminal: str
    device_type: str
    cell: str = ""


@dataclass(frozen=True)
class DriverBoundary:
    net: str
    kind: str
    attachments: tuple[TerminalAttachment, ...]


@dataclass(frozen=True)
class ControlDriver:
    circuit: str
    circuit_sha256: str
    net: str
    status: str
    inputs: tuple[str, ...]
    table: tuple[int, ...]
    gates: tuple[LogicGate, ...]
    boundaries: tuple[DriverBoundary, ...]
    issues: tuple[LogicIssue, ...]
    high_nets: tuple[str, ...]
    low_nets: tuple[str, ...]
    assumptions: tuple[str, ...]
    channel_high_nets: tuple[str, ...] = ()
    channel_low_nets: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        value = asdict(self)
        for gate in value["gates"]:
            gate["members"] = sorted(gate["members"])
        return value


def _attachments(circuit: Circuit, net: str, *, omit: frozenset[str] = frozenset()) -> tuple[TerminalAttachment, ...]:
    return tuple(TerminalAttachment(device.name, pin.pin, device.type,
                                   device.black_box.cell if device.black_box else "")
                 for device in circuit.devices if device.name not in omit
                 for pin in device.connections if pin.net == net)


def _boundary(view: ControlLogicView, net: str, all_drivers: dict[str, list[LogicGate]]) -> DriverBoundary:
    attached = _attachments(view.circuit, net)
    if net in all_drivers:
        kind = "excluded_logic_driver"
    else:
        safe_loads = True
        for item in attached:
            library_input = any(item.device in gate.members and net in gate.inputs
                and net not in {out.pin for out in gate.outputs} and gate.basis != "static_cmos"
                for gate in view.result.gates)
            explicit_load = _input_only_load(next(d for d in view.circuit.devices if d.name == item.device), net, view.result.input_loads)
            valid_mos = resolve_mos_terminals(next(d for d in view.circuit.devices if d.name == item.device)) is not None
            if not library_input and not explicit_load and not (valid_mos and item.terminal.casefold() == "g"):
                safe_loads = False
        kind = "binary_input_port" if net in view.circuit.pins and safe_loads else "unproved_binary_boundary"
    return DriverBoundary(net, kind, attached)


def explain_control_driver(view: ControlLogicView, net: str, *, max_inputs: int = 12) -> ControlDriver:
    """Compose one exact output function and its transitive authority cone.

    ``proved_from_binary_ports`` is conditional on the explicit binary input
    assumptions. ``boundary_function`` preserves a useful local function but
    exposes unproved/cut roots; it cannot authorize a clamp-condition proof.
    """
    validate_control_logic(view)
    if type(max_inputs) is not int or not 0 <= max_inputs <= 12:
        raise ValueError("Driver exhaustive input bound must be between zero and twelve")
    constants = {name: 1 for name in view.result.vdd_nets} | {name: 0 for name in view.result.vss_nets}
    gates, _, network_issues = _exportable(view.result)
    drivers, all_drivers = {}, {}
    for gate in view.result.gates:
        for output in gate.outputs:
            all_drivers.setdefault(output.pin, []).append(gate)
    for gate in gates:
        for output in gate.outputs:
            drivers[output.pin] = (gate, output, *_output_view(gate, output, constants))
    issues = tuple(dict.fromkeys((*view.result.unresolved, *network_issues)))
    base = dict(circuit=view.circuit.name, circuit_sha256=view.circuit_sha256, net=net,
                assumptions=view.result.assumptions)
    if net not in drivers:
        relevant = tuple(issue for issue in issues if net in issue.nets)
        if not relevant:
            relevant = (LogicIssue("no_proved_logic_driver", (), (net,), "No exportable function drives this exact scoped net"),)
        return ControlDriver(**base, status="unresolved", inputs=(), table=(), gates=(),
                             boundaries=(_boundary(view, net, all_drivers),), issues=relevant, high_nets=(), low_nets=())
    order, roots, used, visiting = [], [], set(), set()

    def visit(signal: str) -> None:
        if signal in constants or signal in used:
            return
        if signal not in drivers:
            if signal not in roots:
                roots.append(signal)
            return
        if signal in visiting:
            raise ValueError("Exportable logic contains an unexpected cycle")
        visiting.add(signal)
        for input_net in drivers[signal][2]:
            visit(input_net)
        visiting.remove(signal)
        used.add(signal)
        order.append(signal)

    visit(net)
    # Boolean support is narrower than the physical binary prerequisites of
    # the proved tables. A tied XOR input can disappear from its truth table,
    # yet an analog/cut input has not thereby become a valid binary signal.
    qualified, qualifying, qualification_gates = set(), set(), set()
    prerequisite_roots, cycles = [], []

    def qualify(signal: str) -> None:
        if signal in constants or signal in qualified:
            return
        if signal in qualifying:
            if signal not in cycles:
                cycles.append(signal)
            return
        if signal not in drivers:
            if signal not in prerequisite_roots:
                prerequisite_roots.append(signal)
            return
        qualifying.add(signal)
        gate = drivers[signal][0]
        qualification_gates.add(gate.id)
        for input_net in gate.inputs:
            qualify(input_net)
        qualifying.remove(signal)
        qualified.add(signal)

    qualify(net)
    cone = tuple(gate for gate in gates if gate.id in qualification_gates)
    boundaries = tuple(_boundary(view, root, all_drivers) for root in prerequisite_roots)
    boundaries += tuple(DriverBoundary(root, "unproved_binary_cycle", _attachments(view.circuit, root)) for root in cycles)
    relevant_nets = set(prerequisite_roots) | set(order) | qualified
    relevant = tuple(issue for issue in issues if relevant_nets.intersection(issue.nets))
    target = drivers[net][0]
    # Full supply/body roles remain distinct from actual channel rail pairs.
    high = tuple(dict.fromkeys(rail for gate in cone for rail in gate.high_nets))
    low = tuple(dict.fromkeys(rail for gate in cone for rail in gate.low_nets))
    # Static gates retain channel rails in high_nets/low_nets; their explicit
    # body incidences supply additional body-role witnesses for this cone.
    for gate in cone:
        if gate.basis == "static_cmos":
            for device in view.circuit.devices:
                if device.name in gate.members:
                    bodies = tuple(pin.net for pin in device.connections if pin.pin.casefold() == "b")
                    if device.type == "pmos":
                        high = tuple(dict.fromkeys((*high, *bodies)))
                    elif device.type == "nmos":
                        low = tuple(dict.fromkeys((*low, *bodies)))
    domains = {channel_supply_nets(gate) for gate in cone}
    if None in domains or len(domains) != 1:
        return ControlDriver(**base, status="unresolved", inputs=tuple(roots), table=(), gates=cone,
                             boundaries=boundaries, issues=relevant + (LogicIssue("unproved_power_domain_crossing", (), tuple(order),
                                 "Transitive driver prerequisites lack one equal proved channel-supply pair"),), high_nets=high, low_nets=low)
    domain = channel_supply_nets(target)
    base.update(channel_high_nets=tuple(sorted(domain[0])), channel_low_nets=tuple(sorted(domain[1])))
    if len(roots) > max_inputs:
        return ControlDriver(**base, status="input_bound", inputs=tuple(roots), table=(), gates=cone,
                             boundaries=boundaries, issues=relevant + (LogicIssue("driver_input_bound", (), tuple(roots),
                                 "Transitive driver exceeds exhaustive composition bound"),), high_nets=high, low_nets=low)
    table = []
    for bits in product((0, 1), repeat=len(roots)):
        values = constants | dict(zip(roots, bits))
        for signal in order:
            _, _, inputs, function = drivers[signal]
            index = 0
            for input_net in inputs:
                index = (index << 1) | values[input_net]
            values[signal] = function[index]
        table.append(values[net])
    # Remove globally inessential roots after composing correlated branches.
    positions = tuple(i for i in range(len(roots)) if any(
        table[row] != table[row ^ (1 << (len(roots) - i - 1))] for row in range(len(table))))
    inputs = tuple(roots[i] for i in positions)
    reduced = []
    for bits in product((0, 1), repeat=len(inputs)):
        values = dict(zip(inputs, bits))
        index = 0
        for root in roots:
            index = (index << 1) | values.get(root, 0)
        reduced.append(table[index])
    status = "proved_from_binary_ports" if all(boundary.kind == "binary_input_port" for boundary in boundaries) else "boundary_function"
    return ControlDriver(**base, status=status, inputs=inputs, table=tuple(reduced), gates=cone,
                         boundaries=boundaries, issues=relevant, high_nets=high, low_nets=low)


@dataclass(frozen=True)
class ChannelModel:
    """Caller-reviewed ideal CMOS channel authority for an exact model identity."""
    identity: str
    kind: str
    provenance: str

    def __post_init__(self) -> None:
        if not self.identity or self.kind not in {"nmos", "pmos"} or not self.provenance.strip():
            raise ValueError("Channel authority needs exact model, nmos/pmos kind and provenance")


@dataclass(frozen=True)
class ConditionalRailClamp:
    circuit: str
    circuit_sha256: str
    device: str
    node: str
    gate: str
    rail: str
    body: str
    kind: str
    driver: ControlDriver
    active_table: tuple[int, ...]
    attachments: tuple[TerminalAttachment, ...]
    gate_loads: tuple[str, ...]
    diode_references: tuple[str, ...]
    opposing_rail_attachments: tuple[str, ...]
    model_authority: str
    claim: str = "conditional_channel_connection_only"
    unresolved: tuple[str, ...] = (
        "Other node attachments remain present; no node voltage or forced rail is established.",
        "No current magnitude, mirror shutdown, timing or power sequencing is established.",
    )
    assumptions: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        value = asdict(self)
        value["driver"] = self.driver.to_dict()
        if not self.assumptions:
            del value["assumptions"]
        return value


@dataclass(frozen=True)
class ClampQuery:
    clamps: tuple[ConditionalRailClamp, ...]
    issues: tuple[LogicIssue, ...]

    def to_dict(self) -> dict:
        return {"clamps": [clamp.to_dict() for clamp in self.clamps], "issues": [asdict(issue) for issue in self.issues]}


def _pins(device: Device) -> dict[str, str] | None:
    terminals = resolve_mos_terminals(device)
    return terminals.as_pins() if terminals is not None else None


def technology_channel_authorities(circuit: Circuit, resolution) -> dict[str, str]:
    """Reuse exact resolved CMOS variant authority without promoting its identity globally.

    Reserved parameter spelling is not authority on its own. The caller must
    supply the validated literal/functional/registry snapshot for this scope.
    """
    if resolution is None:
        return {}
    resolution.__post_init__()
    if resolution.functional_circuit != circuit or resolution.functional_sha256 != circuit_digest(circuit):
        raise ValueError("Technology channel authority differs from the bound functional scope")
    contracts = {(c.identity, c.variant): c for c in resolution.registry.contracts}
    devices = {d.name: d for d in circuit.devices}
    result = {}
    for binding in resolution.bindings:
        contract = contracts.get((binding.identity, binding.variant))
        device = devices.get(binding.device)
        if (contract is None or device is None or binding.functional_connections != device.connections
                or binding.functional_type != device.type or contract.functional_type != device.type
                or [(p.name, p.value) for p in device.parameters if p.name == "technology_contract"] !=
                   [("technology_contract", binding.identity + ":" + binding.variant)]):
            raise ValueError("Technology channel binding differs from its exact occurrence variant")
        identities = [p.value for p in device.parameters if p.name.casefold() in {"model", "source_type"}]
        if device.black_box:
            identities.append(device.black_box.cell)
        if contract.kind == "mos" and (set(identities) != {binding.identity}
                or [p.value for p in device.parameters if p.name == "technology_family"] != [contract.family]
                or [p.value for p in device.parameters if p.name == "technology_channel_behavior"] != [contract.channel_behavior]):
            raise ValueError("Technology model identity or channel metadata contradicts its resolved contract")
        if contract.kind == "mos" and contract.family == "cmos" and contract.channel_behavior == "ideal_bidirectional" and device.type in {"nmos", "pmos"}:
            result[binding.device] = "Reviewed technology variant " + binding.identity + ":" + binding.variant + "; " + contract.provenance
    return result


def _model(device: Device, authorities: dict[str, ChannelModel], scoped: dict[str, str] | None = None) -> str | None:
    identities = [parameter.value for parameter in device.parameters if parameter.name.casefold() in {"model", "source_type"}]
    if device.black_box:
        identities.append(device.black_box.cell)
    if scoped and device.name in scoped and len(set(identities)) <= 1:
        return scoped[device.name]
    if not identities:
        if any(p.name == "technology_channel_behavior" and p.value != "ideal_bidirectional" for p in device.parameters):
            return None
        return "Canonical ideal CMOS device without model metadata; binary switch abstraction only"
    if len(set(identities)) != 1:
        return None
    authority = authorities.get(identities[0])
    return authority.provenance if authority and authority.kind == device.type else None


def conditional_rail_clamps(view: ControlLogicView, *, channel_models: Iterable[ChannelModel] = (),
                            technology_resolution=None, max_inputs: int = 12) -> ClampQuery:
    """Find oriented source-to-rail clamps with a proved same-domain control.

    Recognized logic members are excluded from clamp discovery. Named or
    wrapped channel models need explicit CMOS ideal-switch authority; mapping
    a DMOS model to canonical nmos alone never grants that authority. A local
    driver domain keeps its channel pair separate from body roles. Absent B
    uses the source-tie convention. Separate PW/NW terminals remain visible but
    need operating/model authority beyond the current channel-model contract.
    """
    validate_control_logic(view)
    if type(max_inputs) is not int or not 0 <= max_inputs <= 12:
        raise ValueError("Driver exhaustive input bound must be between zero and twelve")
    models = tuple(channel_models)
    authorities = {model.identity: model for model in models}
    if len(authorities) != len(models):
        raise ValueError("Duplicate channel model authority")
    scoped = technology_channel_authorities(view.circuit, technology_resolution)
    logic_members = frozenset(name for gate in view.result.gates for name in gate.members)
    rails = set(view.result.vdd_nets) | set(view.result.vss_nets)
    clamps, issues = [], []
    for device in view.circuit.devices:
        if device.name in logic_members or device.type not in {"nmos", "pmos"}:
            continue
        pins = _pins(device)
        if pins is None:
            issues.append(LogicIssue("incomplete_clamp_interface", (device.name,), (),
                                    "Clamp requires unique nonempty D/G/S and valid optional B/PW/NW terminals"))
            continue
        if pins["s"] not in rails or pins["d"] in rails or len({pins["d"], pins["g"], pins["s"]}) != 3:
            continue
        wells = tuple(pins[role] for role in ("pw", "nw") if role in pins)
        ancillary = any(p.name == "technology_ancillary_roles" and p.value.strip() for p in device.parameters)
        if ancillary:
            issues.append(LogicIssue("unproved_clamp_ancillary_domain", (device.name,), (),
                                    "Additional projected technology regions lack operating-domain authority"))
            continue
        if wells:
            issues.append(LogicIssue("unproved_clamp_well_domain", (device.name,), wells,
                                    "PW/NW remain independent of B; their operating domain and model authority are unproved"))
            continue
        driver = explain_control_driver(view, pins["g"], max_inputs=max_inputs)
        if driver.status != "proved_from_binary_ports":
            issues.append(LogicIssue("unproved_clamp_control", (device.name,), (pins["g"],),
                                    "No complete same-scope driver function from binary input ports"))
            continue
        static_members = {name for gate in driver.gates if gate.basis == "static_cmos" for name in gate.members}
        unapproved = tuple(member.name for member in view.circuit.devices if member.name in static_members
                           and _model(member, authorities, scoped) is None)
        if unapproved:
            issues.append(LogicIssue("unapproved_driver_channel_model", unapproved, (pins["g"],),
                                    "Static driver models need explicit CMOS authority before authorizing a clamp"))
            continue
        expected = set(driver.low_nets if device.type == "nmos" else driver.high_nets)
        channel_rails = set(driver.channel_low_nets if device.type == "nmos" else driver.channel_high_nets)
        if pins["s"] not in channel_rails or pins["b"] not in expected:
            issues.append(LogicIssue("clamp_domain_or_body_mismatch", (device.name,), (pins["s"], pins["b"]),
                                    "Clamp source and body must belong to the driver's corresponding local supply set"))
            continue
        authority = _model(device, authorities, scoped)
        if authority is None:
            issues.append(LogicIssue("unapproved_clamp_channel_model", (device.name,), (pins["g"],),
                                    "Named/wrapped model has no explicit CMOS ideal-switch authority"))
            continue
        attachments = _attachments(view.circuit, pins["d"], omit=frozenset({device.name}))
        loads, references, opposing = [], [], []
        opposite = set(driver.channel_high_nets if device.type == "nmos" else driver.channel_low_nets)
        for other in view.circuit.devices:
            if other.name == device.name:
                continue
            other_pins = _pins(other)
            if other_pins and other.type in {"nmos", "pmos"}:
                if other_pins["g"] == pins["d"]:
                    loads.append(other.name)
                if (other.type == device.type and other_pins["d"] == other_pins["g"] == pins["d"]
                        and other_pins["s"] == pins["s"] and other_pins["b"] in expected):
                    references.append(other.name)
                if pins["d"] in (other_pins["d"], other_pins["s"]) and ({other_pins["d"], other_pins["s"]} & opposite):
                    opposing.append(other.name)
        clamps.append(ConditionalRailClamp(view.circuit.name, view.circuit_sha256, device.name,
            pins["d"], pins["g"], pins["s"], pins["b"], device.type, driver,
            tuple(value if device.type == "nmos" else 1 - value for value in driver.table),
            attachments, tuple(loads), tuple(references), tuple(opposing), authority,
            assumptions=(("body_basis=implicit_source_tie: absent B uses the source net by interface convention",)
                         if resolve_mos_terminals(device).body_basis == "implicit_source_tie" else ())))
    return ClampQuery(tuple(clamps), tuple(issues))


def logic_prerequisite_audit(view: ControlLogicView) -> tuple[LogicIssue, ...]:
    """Report literal missing MOS/well and opaque-interface facts in this scope.

    This is an evidence inventory, not a sufficient-condition test for a logic
    gate. Fully specified analog devices may still implement no Boolean gate.
    """
    validate_control_logic(view)
    issues = [issue for issue in view.result.unresolved if issue.code in {"unproved_well_domain", "unproved_ancillary_domain", "unproved_technology_channel"}]
    recognized = frozenset(name for gate in view.result.gates for name in gate.members)
    high, low = set(view.result.vdd_nets), set(view.result.vss_nets)
    for device in view.circuit.devices:
        if device.name in recognized:
            continue
        if device.type in {"nmos", "pmos", "mosfet"}:
            pins = _pins(device)
            if pins is None:
                issues.append(LogicIssue("incomplete_mos_interface", (device.name,),
                    tuple(pin.net for pin in device.connections),
                    "Static CMOS requires unique nonempty D/G/S and valid optional B/PW/NW terminals"))
            elif device.type == "mosfet":
                issues.append(LogicIssue("unknown_mos_polarity", (device.name,), (pins["g"],),
                    "No reviewed NMOS/PMOS type authority"))
            else:
                wells = tuple(pins[role] for role in ("pw", "nw") if role in pins)
                if wells:
                    issues.append(LogicIssue("unproved_well_domain", (device.name,), wells,
                        "PW/NW remain independent of B; their operating domain and model authority are unproved"))
                expected = low if device.type == "nmos" else high
                if pins["b"] not in expected:
                    issues.append(LogicIssue("unproved_body_supply", (device.name,), (pins["b"],),
                        f"{device.type} body is not a declared matching supply; no equivalence inferred"))
        elif device.black_box is not None or not device.connections:
            issues.append(LogicIssue("opaque_or_missing_interface", (device.name,),
                tuple(pin.net for pin in device.connections),
                "Opaque cell or empty interface remains unresolved; cell name supplies no Boolean function"))
    return tuple(issues)
