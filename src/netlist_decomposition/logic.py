"""Bounded, evidenced combinational logic over canonical connectivity.

Static CMOS is proved in an explicit binary ideal-switch abstraction. Library
functions require an explicit pin/function/power contract, optionally bound to
a verified canonical definition. Neither route proves analog operating levels,
timing, power sequencing, or the behavior of an unrepresented surrounding load.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
from itertools import product
import json
import re
from typing import Iterable, Mapping

from spice_canonical.canonical_netlist import Circuit, Device
from .mos_interfaces import resolve_mos_terminals


# These identifiers already carry canonical primitive semantics. An opaque
# contract cannot reinterpret them as a reviewed library function.
_OPAQUE_RESERVED_TYPES = frozenset("resistor capacitor inductor vsource isource behavioral_source diode mosfet nmos pmos vdmos bjt npn pnp jfet njfet pjfet mesfet nmes pmes vcvs vccs cccs ccvs voltage_switch current_switch transmission_line lossy_transmission_line uniform_rc_line mutual_inductor unresolved subcircuit recognized_digital_boundary".split())


def _validate_opaque_identity(cell: str) -> None:
    if not isinstance(cell, str) or not cell or cell.casefold() in _OPAQUE_RESERVED_TYPES:
        raise ValueError("Opaque library contracts cannot replace reserved canonical primitive semantics")


def _matches_opaque_cell(device: Device, cell: str) -> bool:
    """Preserved generic hierarchy carries identity in its exact BlackBox.

    A generic subcircuit container is compatible with a library contract;
    another concrete/native canonical type is a contradictory identity.
    """
    return device.type == cell or (device.type == "subcircuit" and device.black_box is not None
                                   and device.black_box.cell == cell)


ASSUMPTIONS = (
    "Declared high and return rails represent distinct, valid powered logic supplies.",
    "Inputs take binary rail levels; NMOS conducts at 1 and PMOS at 0 as undirected ideal channel switches.",
    "Static settled behavior only; voltage thresholds, strength, timing, hazards and power sequencing are not proved.",
    "Unrepresented loads and analog operation are outside the exported Boolean model.",
)


@dataclass(frozen=True)
class LogicOutput:
    """Output pin/net and exhaustive binary table, first input as the MSB."""

    pin: str
    table: tuple[int, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.table, tuple) or not self.pin:
            raise ValueError("LogicOutput needs a nonempty pin and immutable table")
        if not self.table or any(type(value) is not int or value not in (0, 1) for value in self.table):
            raise ValueError("LogicOutput table must contain only integer 0/1 values")


@dataclass(frozen=True)
class LogicDependency:
    """Transitive library authority used while deriving a cell function."""

    cell: str
    basis: str
    provenance: tuple[str, ...]
    definition_sha256: str = ""


@dataclass(frozen=True)
class LogicCellContract:
    """Explicit authority for an exact cell identity, never a name heuristic.

    ``pins`` is the physical positional interface. Every pin has exactly one
    input, output, high-supply/body, or return-supply/body role. A nonempty
    ``definition_sha256`` binds this contract to the canonical definition;
    provide that definition to recognition for verification. Empty hashes mean
    caller-approved external contracts, whose provenance remains visible.
    Optional channel roles distinguish actual signal supplies from body rails;
    empty tuples mean that distinction has not been established. Verification
    derives these roles from represented devices and child evidence.
    """

    cell: str
    pins: tuple[str, ...]
    inputs: tuple[str, ...]
    outputs: tuple[LogicOutput, ...]
    high_pins: tuple[str, ...]
    low_pins: tuple[str, ...]
    provenance: str
    definition_sha256: str = ""
    dependencies: tuple[LogicDependency, ...] = ()
    channel_high_pins: tuple[str, ...] = ()
    channel_low_pins: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _validate_opaque_identity(self.cell)
        sequences = (self.pins, self.inputs, self.outputs, self.high_pins, self.low_pins, self.dependencies,
                     self.channel_high_pins, self.channel_low_pins)
        if any(not isinstance(value, tuple) for value in sequences):
            raise ValueError("Cell contract interfaces must be immutable tuples")
        if not self.cell or not self.provenance.strip() or not self.outputs or not self.high_pins or not self.low_pins:
            raise ValueError("Cell identity, provenance, outputs and explicit high/return power roles are required")
        roles = (*self.inputs, *(out.pin for out in self.outputs), *self.high_pins, *self.low_pins)
        if (not all(isinstance(pin, str) and pin for pin in roles)
                or len(set(roles)) != len(roles) or len(set(self.pins)) != len(self.pins)
                or set(self.pins) != set(roles)):
            raise ValueError("Every declared cell pin must have exactly one explicit role")
        if len(self.inputs) > 12 or any(len(out.table) != 2 ** len(self.inputs) for out in self.outputs):
            raise ValueError("Cell truth tables must be complete, with at most twelve inputs")
        if self.definition_sha256 and not re.fullmatch(r"[a-f0-9]{64}", self.definition_sha256):
            raise ValueError("Definition digest must be a lowercase SHA-256")
        if (bool(self.channel_high_pins) != bool(self.channel_low_pins)
                or len(set(self.channel_high_pins)) != len(self.channel_high_pins)
                or len(set(self.channel_low_pins)) != len(self.channel_low_pins)
                or not set(self.channel_high_pins) <= set(self.high_pins)
                or not set(self.channel_low_pins) <= set(self.low_pins)):
            raise ValueError("Channel supply roles require both distinct subsets of the corresponding power/body roles")


@dataclass(frozen=True)
class LogicGate:
    id: str
    members: frozenset[str]
    inputs: tuple[str, ...]
    outputs: tuple[LogicOutput, ...]
    high_nets: tuple[str, ...]
    low_nets: tuple[str, ...]
    basis: str
    function: str
    cell: str = ""
    provenance: tuple[str, ...] = ()
    evidence: tuple[str, ...] = ()
    dependencies: tuple[LogicDependency, ...] = ()
    channel_high_nets: tuple[str, ...] = ()
    channel_low_nets: tuple[str, ...] = ()


def channel_supply_nets(gate: LogicGate) -> tuple[frozenset[str], frozenset[str]] | None:
    """Return one proved channel supply pair, or unknown domain information.

    Static gates carry literal channel endpoints. Verified library definitions
    carry derived channel roles, distinct from their full power/body interface.
    If every high and return role binds to one net respectively, the channel
    pair is unambiguous even without separate role metadata. Multiple channel
    rails need per-input/output domain contracts beyond this bounded interface;
    equality or intersection of their aggregate sets is insufficient.
    """
    high = frozenset(gate.channel_high_nets or gate.high_nets)
    low = frozenset(gate.channel_low_nets or gate.low_nets)
    return (high, low) if len(high) == len(low) == 1 else None


@dataclass(frozen=True)
class LogicIssue:
    code: str
    members: tuple[str, ...]
    nets: tuple[str, ...]
    detail: str


@dataclass(frozen=True)
class LogicBoundary:
    net: str
    kind: str
    devices: tuple[str, ...]


@dataclass(frozen=True)
class LogicInputLoad:
    """Caller-reviewed physical input-only terminals, without an output function.

    Used for exact known sequential clock/data/reset inputs. The declaration is
    authority, not a guess from a terminal name, and preserves its channel pair.
    """
    device: str
    cell: str
    input_terminals: tuple[str, ...]
    channel_high: str
    channel_low: str
    provenance: str

    def __post_init__(self):
        if (not isinstance(self.input_terminals, tuple) or not self.input_terminals
                or len(set(self.input_terminals)) != len(self.input_terminals)
                or not all(isinstance(x, str) and x for x in (*self.input_terminals, self.device, self.cell, self.channel_high, self.channel_low))
                or self.channel_high == self.channel_low or not self.provenance.strip()):
            raise ValueError("Input load contracts require exact physical terminals, domain and provenance")


def _input_only_load(device: Device, net: str, loads: tuple[LogicInputLoad, ...]) -> bool:
    attached = tuple(p.pin for p in device.connections if p.net == net)
    return bool(attached) and any(load.device == device.name and set(attached) <= set(load.input_terminals) for load in loads)


@dataclass(frozen=True)
class LogicResult:
    circuit: str
    pins: tuple[str, ...]
    gates: tuple[LogicGate, ...]
    boundaries: tuple[LogicBoundary, ...]
    unresolved: tuple[LogicIssue, ...]
    remainder: tuple[str, ...]
    vdd_nets: tuple[str, ...]
    vss_nets: tuple[str, ...]
    max_inputs: int
    max_devices: int
    assumptions: tuple[str, ...] = ASSUMPTIONS
    recognize_transistors: bool = True
    input_loads: tuple[LogicInputLoad, ...] = ()

    def to_dict(self) -> dict[str, object]:
        result = asdict(self)
        for gate in result["gates"]:
            gate["members"] = sorted(gate["members"])
        # Preserve existing bound-view digests when the new optional authority
        # and library-only policy are unused. Old evidence remains readable.
        if self.recognize_transistors:
            result.pop("recognize_transistors")
        if not self.input_loads:
            result.pop("input_loads")
        return result


@dataclass(frozen=True)
class HDLExport:
    module: str
    verilog: str
    net_identifiers: tuple[tuple[str, str], ...]
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    included_gates: tuple[str, ...]
    excluded_gates: tuple[str, ...]
    islands: tuple[tuple[str, ...], ...]
    complete: bool
    remainder: tuple[str, ...]
    boundaries: tuple[LogicBoundary, ...]
    unresolved: tuple[LogicIssue, ...]
    assumptions: tuple[str, ...] = ASSUMPTIONS

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


class LogicExportError(ValueError):
    """The requested complete/nonempty combinational HDL is not justified."""


def circuit_digest(circuit: Circuit) -> str:
    """Hash exact canonical identity, interfaces, parameters and device order."""
    data = asdict(circuit)
    # Old saved snapshots have no assignment field; empty context keeps their identity.
    if not circuit.parameter_assignments:
        data.pop("parameter_assignments")
    encoded = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def _pins(device: Device) -> dict[str, str] | None:
    pins = {pin.pin: pin.net for pin in device.connections}
    return pins if len(pins) == len(device.connections) and all(isinstance(p, str) and p for p in pins) and all(isinstance(n, str) and n for n in pins.values()) else None


def _function(inputs: tuple[str, ...], outputs: tuple[LogicOutput, ...]) -> str:
    if len(outputs) != 1:
        return "TRUTH_TABLE"
    values = outputs[0].table
    if len(inputs) == 1 and values == (1, 0):
        return "INV"
    if len(inputs) == 1 and values == (0, 1):
        return "BUF"
    if len(inputs) > 1:
        if values == (1,) * (len(values) - 1) + (0,):
            return "NAND"
        if values == (1,) + (0,) * (len(values) - 1):
            return "NOR"
        if values == (0,) * (len(values) - 1) + (1,):
            return "AND"
        if values == (0,) + (1,) * (len(values) - 1):
            return "OR"
    return "TRUTH_TABLE"


def _library_gate(device: Device, contract: LogicCellContract, definitions: Mapping[str, Circuit],
                  high: frozenset[str], low: frozenset[str], max_inputs: int, max_devices: int,
                  library: Mapping[str, LogicCellContract],
                  verification_cache: dict[str, tuple[str, LogicCellContract | None]]):
    def fail(code: str, detail: str):
        return None, LogicIssue(code, (device.name,), tuple(sorted({p.net for p in device.connections})), detail)

    if not _matches_opaque_cell(device, contract.cell):
        return fail("cell_identity_conflict", "Canonical device type contradicts the exact reviewed cell identity")
    if device.parameters:
        return fail("parameterized_cell", "Instance overrides are not covered by this fixed Boolean contract")
    pins = _pins(device)
    if pins is None:
        return fail("invalid_cell_interface", "Duplicate or empty instance terminals")
    if device.black_box is not None and device.black_box.pin_basis == "positional":
        expected = tuple(f"@{i}" for i in range(1, len(contract.pins) + 1))
        if set(pins) != set(expected):
            return fail("invalid_cell_interface", "Positional interface length does not match the approved contract")
        pins = {pin: pins[f"@{i}"] for i, pin in enumerate(contract.pins, 1)}
    elif set(pins) != set(contract.pins):
        return fail("invalid_cell_interface", "Named instance pins do not exactly match the contract")
    if not all(pins[pin] in high for pin in contract.high_pins) or not all(
            pins[pin] in low for pin in contract.low_pins):
        return fail("cell_power_mismatch", "Every power/body pin must bind to the corresponding declared rail")
    if len(contract.inputs) > max_inputs:
        return fail("input_bound", "Cell truth table exceeds the requested input bound")
    definition = definitions.get(contract.cell)
    dependencies = contract.dependencies
    channel_high, channel_low = contract.channel_high_pins, contract.channel_low_pins
    if contract.definition_sha256:
        if definition is None or circuit_digest(definition) != contract.definition_sha256:
            return fail("definition_mismatch", "Verified definition is absent or differs from the contract digest")
        # A digest establishes identity, not function. Recompute the represented
        # definition's Boolean function instead of trusting a caller-authored
        # table with a matching hash. Removing this cell from child contracts
        # also prevents recursive hierarchy from becoming self-justifying.
        if contract.cell not in verification_cache:
            try:
                derived = verify_logic_cell(
                    definition, inputs=contract.inputs, outputs=tuple(out.pin for out in contract.outputs),
                    high_pins=contract.high_pins, low_pins=contract.low_pins, provenance=contract.provenance,
                    library=tuple(item for name, item in library.items() if name != contract.cell),
                    definitions=tuple(definitions.values()), max_inputs=max_inputs, max_devices=max_devices)
                verification_cache[contract.cell] = (
                    "" if derived.outputs == contract.outputs else "Represented function differs from the supplied table", derived)
            except (ValueError, LogicExportError) as error:
                verification_cache[contract.cell] = str(error), None
        message, derived = verification_cache[contract.cell]
        if message:
            return fail("definition_function_mismatch", message)
        assert derived is not None
        if channel_high and (set(channel_high) != set(derived.channel_high_pins)
                             or set(channel_low) != set(derived.channel_low_pins)):
            return fail("definition_channel_roles_mismatch", "Supplied channel supply roles differ from the represented definition")
        channel_high, channel_low = derived.channel_high_pins, derived.channel_low_pins
        dependencies = derived.dependencies
        basis = ("conditional_verified_definition" if any(
            item.basis in {"approved_library_contract", "conditional_verified_definition"} for item in dependencies)
                 else "verified_definition")
    elif definition is not None:
        return fail("definition_not_verified", "A represented definition requires a contract verified against that definition")
    else:
        basis = "approved_library_contract"
    outputs = tuple(LogicOutput(pins[out.pin], out.table) for out in contract.outputs)
    output_nets = [out.pin for out in outputs]
    if len(set(output_nets)) != len(output_nets) or set(output_nets) & (high | low):
        return fail("invalid_cell_outputs", "Distinct contract outputs cannot be shorted together or to a supply")
    inputs = tuple(pins[pin] for pin in contract.inputs)
    return LogicGate("", frozenset({device.name}), inputs, outputs,
                     tuple(sorted({pins[pin] for pin in contract.high_pins})),
                     tuple(sorted({pins[pin] for pin in contract.low_pins})), basis,
                     _function(inputs, outputs), contract.cell, (contract.provenance,),
                     (("definition_sha256=" + contract.definition_sha256,) if contract.definition_sha256 else ()), dependencies,
                     tuple(sorted({pins[pin] for pin in channel_high})),
                     tuple(sorted({pins[pin] for pin in channel_low}))), None


def _static_gates(circuit: Circuit, ignored: frozenset[str], high: frozenset[str], low: frozenset[str],
                  max_inputs: int, max_devices: int):
    devices = {device.name: device for device in circuit.devices}
    valid = {}
    incidents: dict[str, list[tuple[str, str]]] = {}
    for device in circuit.devices:
        for pin in device.connections:
            incidents.setdefault(pin.net, []).append((device.name, pin.pin.casefold()))
        terminals = resolve_mos_terminals(device)
        pins = terminals.as_pins() if terminals is not None else None
        if (device.name not in ignored and device.type in {"nmos", "pmos"}
                and pins is not None
                and pins["d"] != pins["s"]
                and pins["b"] in (low if device.type == "nmos" else high)):
            valid[device.name] = pins
    channels = {kind: {} for kind in ("nmos", "pmos")}
    for name, pins in valid.items():
        for endpoint in (pins["d"], pins["s"]):
            channels[devices[name].type].setdefault(endpoint, []).append(name)
    outputs = sorted(set(channels["nmos"]) & set(channels["pmos"]) - high - low)
    gates, issues = [], []
    for output in outputs:
        networks, network_nodes, internal = {}, {}, set()
        error = ""
        for kind, rails, opposite in (("nmos", low, high), ("pmos", high, low)):
            selected, visited, pending, reached = set(), set(), [output], set()
            # Source/drain orientation is deliberately ignored for this digital
            # switch abstraction, unlike the analog stage/current-feed rules.
            # Declared supplies terminate a cone; otherwise every same-polarity
            # channel attached to it belongs to the represented network.
            while pending and not error:
                net = pending.pop()
                if net in rails:
                    reached.add(net)
                    continue
                if net in opposite:
                    error = "channel network reaches the opposite supply rail"
                    break
                if net in visited:
                    continue
                visited.add(net)
                if net != output:
                    internal.add(net)
                branches = channels[kind].get(net, ())
                if net != output and len(branches) < 2:
                    error = "dangling internal channel branch"
                    break
                for name in branches:
                    selected.add(name)
                    if len(selected) > max_devices:
                        error = "channel cone exceeds the device bound"
                        break
                    pins = valid[name]
                    pending.append(pins["s"] if pins["d"] == net else pins["d"])
            if error or not reached:
                error = error or "channel network does not reach its corresponding declared rail"
                break
            networks[kind] = frozenset(selected)
            network_nodes[kind] = visited
        members = frozenset().union(*networks.values())
        if error or len(networks) != 2:
            issues.append(LogicIssue("incomplete_cmos_cone", tuple(sorted(members)), (output,), error))
            continue
        if len(members) > max_devices:
            issues.append(LogicIssue("device_bound", tuple(sorted(members)), (output,), "Combined pull-up/down cone exceeds the bound"))
            continue
        if network_nodes["nmos"] & network_nodes["pmos"] != {output}:
            issues.append(LogicIssue("shared_internal_diffusion", tuple(sorted(members)), tuple(sorted(internal)),
                                     "Pull-up and pull-down networks meet at more than one nonrail node"))
            continue
        # Internal diffusion nodes are private to this gate and cannot be an
        # observable pin, a gate control, a body connection, or an unknown load.
        if any(net in circuit.pins or any(name not in members or pin not in {"d", "s"}
                                         for name, pin in incidents[net]) for net in internal):
            issues.append(LogicIssue("exposed_internal_node", tuple(sorted(members)), tuple(sorted(internal)),
                                     "Internal diffusion node has an external, control, body or port attachment"))
            continue
        # Canonical occurrence order survives net/device renaming. Sorting gate
        # names would permute input roles and truth rows under such a rename.
        inputs = tuple(dict.fromkeys(valid[device.name]["g"] for device in circuit.devices
                                     if device.name in members and valid[device.name]["g"] not in high | low))
        if output in inputs or set(inputs) & internal:
            issues.append(LogicIssue("feedback_in_cmos_cone", tuple(sorted(members)), (output,), "Output/internal feedback is not combinational input evidence"))
            continue
        if len(inputs) > max_inputs:
            issues.append(LogicIssue("input_bound", tuple(sorted(members)), inputs, "CMOS cone exceeds the exhaustive input bound"))
            continue
        table = []
        for values in product((0, 1), repeat=len(inputs)):
            assignment = dict(zip(inputs, values)) | {net: 1 for net in high} | {net: 0 for net in low}

            def connected(kind: str, rails: frozenset[str]) -> bool:
                pending, seen = [output], set()
                while pending:
                    net = pending.pop()
                    if net in rails:
                        return True
                    if net in seen:
                        continue
                    seen.add(net)
                    for name in networks[kind]:
                        pins = valid[name]
                        on = assignment[pins["g"]] == (1 if kind == "nmos" else 0)
                        if on and net in (pins["d"], pins["s"]):
                            pending.append(pins["s"] if pins["d"] == net else pins["d"])
                return False

            up, down = connected("pmos", high), connected("nmos", low)
            if up == down:
                issues.append(LogicIssue("noncomplementary_cmos", tuple(sorted(members)), (output,),
                                         f"Input valuation {values} has " + ("contention" if up else "no rail driver")))
                break
            table.append(int(up))
        else:
            output_table = (LogicOutput(output, tuple(table)),)
            implicit_bodies = tuple(d.name for d in circuit.devices if d.name in members
                                    and resolve_mos_terminals(d).body_basis == "implicit_source_tie")
            well_members = tuple(d.name for d in circuit.devices if d.name in members
                                 and {"pw", "nw"}.intersection(valid[d.name]))
            if well_members:
                well_nets = tuple(dict.fromkeys(valid[name][role] for name in well_members
                                               for role in ("pw", "nw") if role in valid[name]))
                issues.append(LogicIssue("unproved_well_domain", well_members, (output, *well_nets),
                    "Local channel table retains distinct PW/NW connections; their operating domain and model authority are unproved"))
            ancillary = tuple(d.name for d in circuit.devices if d.name in members and
                              any(p.name == "technology_ancillary_roles" and p.value.strip() for p in d.parameters))
            if ancillary:
                issues.append(LogicIssue("unproved_ancillary_domain", ancillary, (output,),
                    "Technology projection retains additional region roles; removing physical ancillary pins cannot qualify their operating domain"))
            channel_unproved = tuple(d.name for d in circuit.devices if d.name in members and
                any(p.name == "technology_channel_behavior" and p.value != "ideal_bidirectional" for p in d.parameters))
            if channel_unproved:
                issues.append(LogicIssue("unproved_technology_channel", channel_unproved, (output,),
                    "Technology declaration does not authorize an ideal bidirectional CMOS channel; local topology cannot qualify its own switch behavior"))
            channel_high = tuple(dict.fromkeys(valid[d.name][pin] for d in circuit.devices if d.name in members
                                               for pin in ("d", "s") if valid[d.name][pin] in high))
            channel_low = tuple(dict.fromkeys(valid[d.name][pin] for d in circuit.devices if d.name in members
                                              for pin in ("d", "s") if valid[d.name][pin] in low))
            gates.append(LogicGate("", members, inputs, output_table,
                                   channel_high, channel_low,
                                   "static_cmos", _function(inputs, output_table),
                                   provenance=("canonical complementary MOS switch connectivity",),
                                   evidence=(f"exhaustive_binary_valuations={2 ** len(inputs)}",
                                             "one conducting rail network at every valuation",
                                             ("private internal diffusion nodes; effective matching body rails"
                                              if implicit_bodies else "private internal diffusion nodes; explicit matching body rails"),
                                             *(f"body_basis=implicit_source_tie:{name}" for name in implicit_bodies),
                                             *(f"unproved_well_domain:{name}" for name in well_members)),
                                   channel_high_nets=channel_high, channel_low_nets=channel_low))
    return gates, issues


def recognize_logic(circuit: Circuit, *, vdd_nets: Iterable[str] = (), vss_nets: Iterable[str] = (),
                    library: Iterable[LogicCellContract] = (), definitions: Iterable[Circuit] = (),
                    max_inputs: int = 6, max_devices: int = 32,
                    recognize_transistors: bool = True, input_loads: Iterable[LogicInputLoad] = ()) -> LogicResult:
    """Recognize exact library occurrences and bounded static CMOS functions.

    Hierarchical occurrences remain single members with their original cell
    identities. Unknown cells remain unresolved. Library matching is exact and
    case sensitive, respecting canonical identity rather than guessing names.
    Verified contracts require the same definition in ``definitions``; supplied
    definitions cannot silently override an unverified external contract.

    Gates are local function evidence. Boundary/cycle/multiple-driver checks
    determine which islands can be exported; they do not erase local evidence.
    """
    if not 0 <= max_inputs <= 12 or not 1 <= max_devices <= 256:
        raise ValueError("Logic bounds require 0 <= max_inputs <= 12 and 1 <= max_devices <= 256")
    if type(recognize_transistors) is not bool:
        raise ValueError("recognize_transistors must be boolean")
    high, low = frozenset(vdd_nets), frozenset(vss_nets)
    if high & low or not all(high | low):
        raise ValueError("Logic supplies must be nonempty net identifiers with disjoint high/return sets")
    if len({d.name for d in circuit.devices}) != len(circuit.devices):
        raise ValueError("Logic recognition requires unique device occurrence names")
    input_loads = tuple(input_loads)
    occurrences = {d.name: d for d in circuit.devices}
    if len({load.device for load in input_loads}) != len(input_loads):
        raise ValueError("Duplicate physical input load authority")
    for load in input_loads:
        device = occurrences.get(load.device)
        if (device is None or (device.black_box.cell if device.black_box else device.type) != load.cell
                or not set(load.input_terminals) <= {p.pin for p in device.connections}
                or len({p.pin for p in device.connections}) != len(device.connections)
                or not all(isinstance(p.net, str) and p.net for p in device.connections)
                or load.channel_high not in high or load.channel_low not in low):
            raise ValueError("Input load authority differs from the represented occurrence, interface or rails")
    contracts, definition_map = {}, {}
    for contract in library:
        if contract.cell in contracts:
            raise ValueError(f"Duplicate cell contract: {contract.cell}")
        contracts[contract.cell] = contract
    for definition in definitions:
        if definition.name in definition_map:
            raise ValueError(f"Duplicate circuit definition: {definition.name}")
        definition_map[definition.name] = definition
    gates, issues, claimed, verification_cache = [], [], set(), {}
    for device in circuit.devices:
        cell = device.black_box.cell if device.black_box is not None else device.type
        contract = contracts.get(cell)
        if contract is not None:
            gate, issue = _library_gate(device, contract, definition_map, high, low, max_inputs, max_devices,
                                        contracts, verification_cache)
            if gate is not None:
                gates.append(gate)
                claimed.add(device.name)
            if issue is not None:
                issues.append(issue)
    static, static_issues = (_static_gates(circuit, frozenset(claimed), high, low, max_inputs, max_devices)
                             if recognize_transistors else ((), ()))
    gates.extend(static)
    issues.extend(static_issues)
    # Stable identifiers depend on sorted occurrence/output evidence, not an
    # interleaving between the library and transistor discovery paths.
    gates = sorted(gates, key=lambda gate: (tuple(out.pin for out in gate.outputs), tuple(sorted(gate.members))))
    from dataclasses import replace
    gates = [replace(gate, id=f"logic:{i}") for i, gate in enumerate(gates, 1)]
    members = frozenset().union(*(gate.members for gate in gates))
    remainder = tuple(sorted(device.name for device in circuit.devices if device.name not in members))
    for device in circuit.devices:
        if device.name in remainder:
            issues.append(LogicIssue("unrecognized_device", (device.name,), tuple(sorted({p.net for p in device.connections})),
                                     f"No accepted combinational function for canonical type {device.type!r}"))
    outputs = {out.pin for gate in gates for out in gate.outputs}
    inputs = {net for gate in gates for net in gate.inputs} - outputs - high - low
    boundaries = [LogicBoundary(net, "logic_input", ()) for net in sorted(inputs)]
    all_nets = inputs | outputs
    for net in sorted(all_nets):
        attached = tuple(sorted(d.name for d in circuit.devices if d.name in remainder
                                and any(p.net == net for p in d.connections)))
        if attached:
            boundaries.append(LogicBoundary(net, "unresolved_attachment", attached))
    for gate in gates:
        if gate.basis == "static_cmos":
            # Separate members of the global high/low sets are not proof of
            # equal voltage or of a common floating reference. The local table
            # remains inspectable under ideal-switch assumptions; export must
            # not silently turn a foreign rail into this gate's Boolean level.
            if len(gate.high_nets) != 1 or len(gate.low_nets) != 1:
                issues.append(LogicIssue("multiple_channel_supply_nets", tuple(sorted(gate.members)),
                                         (*gate.high_nets, *gate.low_nets),
                                         "One static cone reaches multiple distinct supply nets; their equivalence is unproved"))
        domain = channel_supply_nets(gate)
        local_rails = set().union(*domain) if domain is not None else set()
        controls = ({pin.net for device in circuit.devices if device.name in gate.members
                     for pin in device.connections if pin.pin.casefold() == "g"}
                    if gate.basis == "static_cmos" else set(gate.inputs))
        foreign = tuple(sorted((controls & (high | low)) - local_rails))
        if foreign:
            issues.append(LogicIssue("foreign_domain_rail_input", tuple(sorted(gate.members)), foreign,
                                     "A gate control is tied to a declared rail outside its local supply pair"))
        for out in gate.outputs:
            unsafe = []
            for device in circuit.devices:
                if device.name in gate.members:
                    continue
                attached = tuple(p for p in device.connections if p.net == out.pin)
                if not attached:
                    continue
                # Recognized cell inputs and MOS gates are explicit loads.
                known_input = any(other.basis != "static_cmos" and device.name in other.members and out.pin in other.inputs
                                  and out.pin not in {o.pin for o in other.outputs} for other in gates)
                mos_gate = resolve_mos_terminals(device) is not None and all(p.pin.casefold() == "g" for p in attached)
                known_output = any(device.name in other.members and out.pin in {o.pin for o in other.outputs}
                                   for other in gates)
                explicit_load = _input_only_load(device, out.pin, input_loads)
                if explicit_load:
                    load = next(load for load in input_loads if load.device == device.name)
                    if domain != (frozenset((load.channel_high,)), frozenset((load.channel_low,))):
                        issues.append(LogicIssue("unproved_input_load_domain", tuple(sorted(gate.members)), (out.pin,),
                            "Reviewed input-only load has a distinct or unresolved channel supply pair"))
                if not (known_input or mos_gate or known_output or explicit_load):
                    unsafe.append(device.name)
            if unsafe:
                issues.append(LogicIssue("unresolved_output_attachment", tuple(sorted(unsafe)), (out.pin,),
                                         "An output has an attachment with no approved input-only behavior; exclude it from Boolean HDL"))
    result = LogicResult(circuit.name, circuit.pins, tuple(gates), tuple(boundaries), tuple(issues), remainder,
                         tuple(sorted(high)), tuple(sorted(low)), max_inputs, max_devices)
    assumptions = result.assumptions
    if any(item.startswith("body_basis=implicit_source_tie:") for gate in gates for item in gate.evidence):
        assumptions += ("Absent MOS body terminals use the source-tie interface convention; canonical terminal incidence remains literal.",)
    if any(issue.code == "unproved_well_domain" for issue in issues):
        assumptions += ("Local channel tables do not establish operating conditions for distinct PW/NW terminals; such gates are not qualified for Boolean export or control propagation.",)
    result = replace(result, assumptions=assumptions, recognize_transistors=recognize_transistors, input_loads=input_loads)
    _, _, network_issues = _exportable(result)
    return replace(result, unresolved=result.unresolved + network_issues)


def _output_view(gate: LogicGate, output: LogicOutput,
                 constants: Mapping[str, int] | None = None) -> tuple[tuple[str, ...], tuple[int, ...]]:
    """Actual net dependencies, including tied pins and irrelevant inputs.

    Dependence is decided from the exhaustive table, not the cell-wide pin list.
    This lets an independent-output cell implement acyclic internal wiring
    without treating every self-connected input as a feedback loop.
    """
    constants = {} if constants is None else constants
    unique = tuple(dict.fromkeys(net for net in gate.inputs if net not in constants))
    values = []
    for bits in product((0, 1), repeat=len(unique)):
        assignment = dict(zip(unique, bits)) | dict(constants)
        index = 0
        for net in gate.inputs:
            index = (index << 1) | assignment[net]
        values.append(output.table[index])
    positions = tuple(i for i in range(len(unique)) if any(
        values[row] != values[row ^ (1 << (len(unique) - i - 1))] for row in range(len(values))))
    inputs = tuple(unique[i] for i in positions)
    reduced = []
    for bits in product((0, 1), repeat=len(inputs)):
        assignment = dict(zip(inputs, bits))
        index = 0
        for net in unique:
            index = (index << 1) | assignment.get(net, 0)
        reduced.append(values[index])
    return inputs, tuple(reduced)


def _exportable(result: LogicResult):
    constants = {net: 1 for net in result.vdd_nets} | {net: 0 for net in result.vss_nets}
    drivers: dict[str, list[str]] = {}
    for gate in result.gates:
        for out in gate.outputs:
            drivers.setdefault(out.pin, []).append(gate.id)
    excluded, issues = set(), []
    domain_blocked_members = {name for issue in result.unresolved
                             if issue.code in {"multiple_channel_supply_nets", "foreign_domain_rail_input", "unproved_well_domain", "unproved_ancillary_domain", "unproved_technology_channel", "unproved_input_load_domain"}
                             for name in issue.members}
    excluded.update(gate.id for gate in result.gates if gate.members & domain_blocked_members)
    for net, ids in drivers.items():
        if len(ids) > 1:
            excluded.update(ids)
            issues.append(LogicIssue("multiple_logic_drivers", tuple(sorted(ids)), (net,), "No single-driver combinational interpretation"))
    unsafe = {net for issue in result.unresolved if issue.code == "unresolved_output_attachment" for net in issue.nets}
    excluded.update(gate.id for gate in result.gates if any(out.pin in unsafe for out in gate.outputs))
    adjacency: dict[str, set[str]] = {}
    for gate in result.gates:
        for out in gate.outputs:
            inputs, _ = _output_view(gate, out, constants)
            adjacency.setdefault(out.pin, set()).update(net for net in inputs if net in drivers)
            for net in inputs:
                for source in result.gates:
                    if not any(output.pin == net for output in source.outputs):
                        continue
                    source_domain, target_domain = channel_supply_nets(source), channel_supply_nets(gate)
                    if source_domain is None or target_domain is None or source_domain != target_domain:
                        excluded.add(gate.id)
                        issues.append(LogicIssue("unproved_power_domain_crossing", (source.id, gate.id), (net,),
                                                 "Direct Boolean dependence has distinct or unproved channel supply pairs; no level-transfer contract"))
    # Tarjan SCCs identify cycles alone; a downstream gate may still be emitted
    # with the omitted driver's net exposed as an unresolved boundary input.
    counter, indices, lowlinks, stack, onstack = 0, {}, {}, [], set()

    def visit(node: str) -> None:
        nonlocal counter
        indices[node] = lowlinks[node] = counter
        counter += 1
        stack.append(node)
        onstack.add(node)
        for target in sorted(adjacency[node]):
            if target not in indices:
                visit(target)
                lowlinks[node] = min(lowlinks[node], lowlinks[target])
            elif target in onstack:
                lowlinks[node] = min(lowlinks[node], indices[target])
        if lowlinks[node] == indices[node]:
            component = []
            while True:
                target = stack.pop()
                onstack.remove(target)
                component.append(target)
                if target == node:
                    break
            if len(component) > 1 or node in adjacency[node]:
                affected = {driver for net in component for driver in drivers[net]}
                excluded.update(affected)
                issues.append(LogicIssue("combinational_cycle", tuple(sorted(affected)), tuple(sorted(component)),
                                         "Output-function feedback is outside combinational HDL"))

    for node in adjacency:
        if node not in indices:
            visit(node)
    return tuple(gate for gate in result.gates if gate.id not in excluded), tuple(sorted(excluded)), tuple(issues)


_VERILOG_KEYWORDS = frozenset("always and assign automatic begin buf bufif0 bufif1 case casex casez cell cmos config deassign default defparam design disable edge else end endcase endconfig endfunction endgenerate endmodule endprimitive endspecify endtable endtask event for force forever fork function generate genvar highz0 highz1 if ifnone incdir include initial inout input instance integer join large liblist library localparam macromodule medium module nand negedge nmos nor noshowcancelled not notif0 notif1 or output parameter pmos posedge primitive pull0 pull1 pulldown pullup pulsestyle_onevent pulsestyle_ondetect rcmos real realtime reg release repeat rnmos rpmos rtran rtranif0 rtranif1 scalared showcancelled signed small specify specparam strong0 strong1 supply0 supply1 table task time tran tranif0 tranif1 tri tri0 tri1 triand trior trireg unsigned use vectored wait wand weak0 weak1 while wire wor xnor xor".split())


# SystemVerilog keywords are excluded as well because the same synthesizable
# source is commonly compiled in SV mode. Includes Verilog-2005 ``uwire``.
# Cross-checked against Icarus' primary lexor_keyword.gperf keyword inventory.
_VERILOG_KEYWORDS |= frozenset("accept_on alias always_comb always_ff always_latch assert assume before bind bins binsof bit bool break byte chandle checker class clocking const constraint context continue cover covergroup coverpoint cross dist do endchecker endclass endclocking endgroup endinterface endpackage endprogram endproperty endsequence enum eventually expect export extends extern final first_match foreach forkjoin global iff ignore_bins illegal_bins implements implies import inside int interconnect interface intersect join_any join_none let local logic longint matches modport nettype new nexttime null package packed priority program property protected pure rand randc randcase randsequence ref reject_on restrict return s_always s_eventually s_nexttime s_until s_until_with sequence shortint shortreal soft solve static string strong struct super sync_accept_on sync_reject_on tagged this throughout timeprecision timeunit type typedef union unique unique0 until until_with untyped uwire var virtual void wait_order weak wildcard with within wone".split())


def export_combinational_verilog(result: LogicResult, *, module_name: str = "recognized_logic",
                                 require_complete: bool = False) -> HDLExport:
    """Export valid recognized islands, with all cut nets explicit as inputs.

    All recognized outputs (including intermediate nets) are observation ports.
    Every HDL identifier is generated; original net names occur only in the
    returned mapping, never interpolated into Verilog. Complete means all input
    devices are represented by the supported Boolean abstraction, not electrical
    equivalence. Cycles, multiple drivers and unknown output loads are excluded.
    No output-producing gate means an error, not a misleading empty HDL module.
    """
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", module_name) or module_name in _VERILOG_KEYWORDS:
        raise ValueError("Module name must be a nonreserved Verilog identifier")
    gates, excluded, export_issues = _exportable(result)
    complete = not result.remainder and not excluded and bool(gates)
    if require_complete and not complete:
        raise LogicExportError("Complete combinational export is unavailable; inspect the result's unresolved devices, boundaries and gates")
    if not gates:
        raise LogicExportError("No output-producing combinational island can be exported")
    high, low = frozenset(result.vdd_nets), frozenset(result.vss_nets)
    logic_constants = {net: 1 for net in high} | {net: 0 for net in low}
    outputs = tuple(sorted({out.pin for gate in gates for out in gate.outputs}))
    signals = {net for gate in gates for net in gate.inputs} | set(outputs)
    inputs = tuple(sorted(signals - set(outputs) - high - low))
    constants = signals & (high | low)
    names = {net: f"n{i}" for i, net in enumerate(sorted(signals))}
    lines = ["// Binary static combinational abstraction; see the separate evidence/net mapping.",
             "// Partial recognized islands." if not complete else "// All represented devices covered under the recorded Boolean assumptions.",
             "`default_nettype none", f"module {module_name} ({', '.join(names[net] for net in (*inputs, *outputs))});"]
    if inputs:
        lines.append("  input wire " + ", ".join(names[net] for net in inputs) + ";")
    lines.append("  output wire " + ", ".join(names[net] for net in outputs) + ";")
    for net in sorted(constants):
        lines.append(f"  wire {names[net]};")
        lines.append(f"  assign {names[net]} = 1'b{int(net in high)};")
    for gate in gates:
        for out in gate.outputs:
            function_inputs, function_table = _output_view(gate, out, logic_constants)
            terms = []
            for row, value in enumerate(function_table):
                if value:
                    literals = [names[net] if row & (1 << (len(function_inputs) - i - 1)) else f"~{names[net]}"
                                for i, net in enumerate(function_inputs)]
                    terms.append("(" + " & ".join(literals) + ")" if literals else "1'b1")
            expression = " | ".join(terms) if terms else "1'b0"
            lines.append(f"  assign {names[out.pin]} = {expression};")
    lines.extend(("endmodule", "`default_nettype wire", ""))
    remaining = set(gate.id for gate in gates)
    connected = {gate.id: {other.id for other in gates if other.id != gate.id and (
        {out.pin for out in gate.outputs} & set(other.inputs)
        or {out.pin for out in other.outputs} & set(gate.inputs))} for gate in gates}
    islands = []
    while remaining:
        pending, component = [min(remaining)], set()
        while pending:
            item = pending.pop()
            if item in component:
                continue
            component.add(item)
            pending.extend(connected[item] - component)
        remaining -= component
        islands.append(tuple(sorted(component)))
    omitted_members = {name for gate in result.gates if gate.id in excluded for name in gate.members}
    boundaries = list(result.boundaries)
    for net in inputs:
        if net not in {b.net for b in boundaries if b.kind == "logic_input"}:
            boundaries.append(LogicBoundary(net, "omitted_driver_input", tuple(sorted(
                name for gate in result.gates if gate.id in excluded and any(out.pin == net for out in gate.outputs)
                for name in gate.members))))
    return HDLExport(module_name, "\n".join(lines), tuple(sorted(names.items())), inputs, outputs,
                     tuple(gate.id for gate in gates), excluded, tuple(islands), complete,
                     tuple(sorted(set(result.remainder) | omitted_members)), tuple(boundaries),
                     result.unresolved + tuple(issue for issue in export_issues if issue not in result.unresolved), result.assumptions)


def evaluate_logic(result: LogicResult, values: Mapping[str, int]) -> dict[str, int]:
    """Evaluate the exportable islands for a complete binary boundary assignment."""
    export = export_combinational_verilog(result)
    if any(net not in values or type(values[net]) is not int or values[net] not in (0, 1) for net in export.inputs):
        raise ValueError("Every exported boundary input requires a binary integer assignment")
    known = {net: values[net] for net in export.inputs}
    known.update({net: 1 for net in result.vdd_nets})
    known.update({net: 0 for net in result.vss_nets})
    constants = {net: 1 for net in result.vdd_nets} | {net: 0 for net in result.vss_nets}
    pending = [(out, *_output_view(gate, out, constants)) for gate in result.gates if gate.id in export.included_gates
               for out in gate.outputs]
    while pending:
        ready = [item for item in pending if all(net in known for net in item[1])]
        if not ready:
            raise LogicExportError("No acyclic evaluation order for exported gates")
        for item in ready:
            out, function_inputs, function_table = item
            row = 0
            for net in function_inputs:
                row = (row << 1) | known[net]
            known[out.pin] = function_table[row]
            pending.remove(item)
    return {net: known[net] for net in export.outputs}


def verify_logic_cell(definition: Circuit, *, inputs: tuple[str, ...], outputs: tuple[str, ...],
                      high_pins: tuple[str, ...], low_pins: tuple[str, ...], provenance: str,
                      library: Iterable[LogicCellContract] = (), definitions: Iterable[Circuit] = (),
                      max_inputs: int = 6, max_devices: int = 32) -> LogicCellContract:
    """Derive a cell contract from an entirely recognized combinational body.

    Pin roles are explicit contract evidence. Internal gates/functions are
    discovered, then the complete definition is exhaustively evaluated. This
    supports a buffer or arbitrary multigate Boolean combination without parsing
    or evaluating source expressions. Verify child definitions first and supply
    their contracts if the definition contains hierarchy.
    """
    if len(inputs) > max_inputs:
        raise ValueError("Cell interface exceeds exhaustive verification input bound")
    provisional = LogicCellContract(definition.name, definition.pins, inputs,
                                    tuple(LogicOutput(pin, (0,) * (2 ** len(inputs))) for pin in outputs),
                                    high_pins, low_pins, provenance)
    if definition.parameter_defaults:
        raise ValueError("Parameterized cell definitions are outside fixed-function verification")
    result = recognize_logic(definition, vdd_nets=high_pins, vss_nets=low_pins, library=library,
                             definitions=definitions, max_inputs=max_inputs, max_devices=max_devices)
    exported = export_combinational_verilog(result, require_complete=True)
    if set(exported.inputs) - set(inputs) or set(inputs) & set(exported.outputs) or not set(outputs) <= set(exported.outputs):
        raise ValueError("Declared cell directions do not cover the actual combinational interface")
    tables = {pin: [] for pin in outputs}
    for bits in product((0, 1), repeat=len(inputs)):
        values = evaluate_logic(result, dict(zip(inputs, bits)))
        for pin in outputs:
            tables[pin].append(values[pin])
    dependencies = []
    for gate in result.gates:
        if gate.cell:
            digest = next((item.partition("=")[2] for item in gate.evidence if item.startswith("definition_sha256=")), "")
            dependencies.extend((LogicDependency(gate.cell, gate.basis, gate.provenance, digest), *gate.dependencies))
    domains = tuple(channel_supply_nets(gate) for gate in result.gates)
    channel_high = (tuple(pin for pin in high_pins if any(pin in domain[0] for domain in domains))
                    if all(domain is not None for domain in domains) else ())
    channel_low = (tuple(pin for pin in low_pins if any(pin in domain[1] for domain in domains))
                   if all(domain is not None for domain in domains) else ())
    return LogicCellContract(provisional.cell, provisional.pins, inputs,
                             tuple(LogicOutput(pin, tuple(tables[pin])) for pin in outputs),
                             high_pins, low_pins, provenance, circuit_digest(definition), tuple(dict.fromkeys(dependencies)),
                             channel_high, channel_low)


def resolve_logic_blocks(graph, blocks) -> None:
    """Use a bound front-pass result when present; default remains static-only."""
    from .engine import BlockCandidate
    # Other structural relations may legitimately preserve an ambiguous rail
    # classification. It supplies no Boolean power proof, but must not make
    # unrelated decomposition fail. The explicit logic API stays strict.
    if (graph.vdd_nets & graph.vss_nets or not all(graph.supply_nets)
            or len({d.name for d in graph.circuit.devices}) != len(graph.circuit.devices)):
        return
    result = getattr(graph, "preidentified_logic", None)
    if result is None:
        result = recognize_logic(graph.circuit, vdd_nets=graph.vdd_nets, vss_nets=graph.vss_nets)
    _, excluded, _ = _exportable(result)
    for gate in result.gates:
        nets = tuple((f"in_{i}", net) for i, net in enumerate(gate.inputs, 1))
        nets += tuple((f"out_{i}", out.pin) for i, out in enumerate(gate.outputs, 1))
        nets += tuple((f"high_{i}", net) for i, net in enumerate(gate.high_nets, 1))
        nets += tuple((f"return_{i}", net) for i, net in enumerate(gate.low_nets, 1))
        props = (("recognition", gate.basis), ("function", gate.function),
                 ("operation", "binary_static_switch_abstraction"),
                 ("scope", "local_channel_network" if gate.basis == "static_cmos" else "reviewed_library_cell"),
                 ("hdl_eligible", "false" if gate.id in excluded else "true"))
        props += tuple((f"out_{i}_truth_table", "".join(map(str, out.table))) for i, out in enumerate(gate.outputs, 1))
        ordered_members = tuple(device.name for device in graph.circuit.devices if device.name in gate.members)
        blocks.add(BlockCandidate("logic_gate", gate.members, (("devices", ordered_members),), nets, props),
                   rule="Exhaustive static CMOS logic" if gate.basis == "static_cmos" else "Reviewed library combinational logic")
