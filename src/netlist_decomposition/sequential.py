"""Exact reviewed one-bit latch/flip-flop contracts and partial behavioral HDL.

State is never inferred from an arbitrary recurrent transistor graph. Supplied
contracts are explicit library authority; pinned SkyWater helpers preserve the
upstream model/interface hashes used by independent transition qualification.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import re
from typing import Iterable, Mapping

from spice_canonical.canonical_netlist import Circuit
from .mos_interfaces import resolve_mos_terminals
from .logic import LogicExportError, LogicIssue, circuit_digest, _VERILOG_KEYWORDS, _validate_opaque_identity, _matches_opaque_cell


@dataclass(frozen=True)
class SequentialCellContract:
    cell: str
    pins: tuple[str, ...]
    data: str
    event: str
    output: str
    kind: str
    high_pins: tuple[str, ...]
    low_pins: tuple[str, ...]
    channel_high: str
    channel_low: str
    provenance: str
    reset: str = ""
    reset_active: int = 0
    set_pin: str = ""
    set_active: int = 0
    source_sha256: tuple[tuple[str, str], ...] = ()

    def __post_init__(self):
        _validate_opaque_identity(self.cell)
        if self.kind not in {"dff_posedge", "latch_high"} or not self.cell or not self.provenance.strip():
            raise ValueError("A reviewed supported sequential identity and provenance are required")
        if any(not isinstance(v, tuple) for v in (self.pins, self.high_pins, self.low_pins, self.source_sha256)):
            raise ValueError("Sequential interfaces must be immutable")
        roles = (self.data, self.event, self.output, *self.high_pins, *self.low_pins,
                 *((self.reset,) if self.reset else ()), *((self.set_pin,) if self.set_pin else ()))
        if (not self.high_pins or not self.low_pins or not all(isinstance(p, str) and p for p in roles)
                or len(set(roles)) != len(roles) or len(set(self.pins)) != len(self.pins) or set(roles) != set(self.pins)
                or self.channel_high not in self.high_pins or self.channel_low not in self.low_pins):
            raise ValueError("Every physical pin needs one exact sequential or power role")
        if any(type(x) is not int or x not in (0, 1) for x in (self.reset_active, self.set_active)):
            raise ValueError("Asynchronous control active levels must be binary")
        if any(not path or not re.fullmatch(r"[0-9a-f]{64}", digest) for path, digest in self.source_sha256):
            raise ValueError("Sequential source provenance needs exact lowercase SHA-256")

    @property
    def inputs(self) -> tuple[str, ...]:
        return (self.data, self.event, *((self.reset,) if self.reset else ()), *((self.set_pin,) if self.set_pin else ()))


@dataclass(frozen=True)
class SequentialCell:
    instance: str
    contract: SequentialCellContract
    bindings: tuple[tuple[str, str], ...]

    def net(self, pin: str) -> str:
        return dict(self.bindings)[pin]


@dataclass(frozen=True)
class SequentialResult:
    circuit: Circuit
    circuit_sha256: str
    cells: tuple[SequentialCell, ...]
    remainder: tuple[str, ...]
    unresolved: tuple[LogicIssue, ...]
    high_nets: tuple[str, ...]
    low_nets: tuple[str, ...]
    assumptions: tuple[str, ...] = (
        "Known library state contracts only; transistor recurrence is not state authority.",
        "Valid powered binary interfaces and settled data before the sampling event are assumed.",
        "Initial state is unknown until a justified capture, transparent update or asynchronous control.",
        "Conflicting set/reset is invalid; unknown required controls produce unknown state, not a guessed binary value.",
        "Metastability, setup/hold, delays, analog startup, power sequencing and clock-domain synchronization are unproved.",
    )

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class StateTransition:
    before: int | None
    after: int | None
    status: str
    event: str
    output: tuple[tuple[str, int | None], ...]


def _bit(value):
    return value if type(value) is int and value in (0, 1) else None


def step_sequential(cell: SequentialCell | SequentialCellContract, state: int | None,
                    previous: Mapping[str, object], current: Mapping[str, object]) -> StateTransition:
    """Evaluate one contract step; instance values use actual nets, contracts use pins."""
    if state is not None and _bit(state) is None:
        raise ValueError("Sequential state is binary or explicitly unknown None")
    contract = cell.contract if isinstance(cell, SequentialCell) else cell
    net = cell.net if isinstance(cell, SequentialCell) else lambda pin: pin
    def result(after, status, event):
        return StateTransition(state, after, status, event, ((net(contract.output), after),))
    reset = _bit(current.get(net(contract.reset))) if contract.reset else 1 - contract.reset_active
    set_value = _bit(current.get(net(contract.set_pin))) if contract.set_pin else 1 - contract.set_active
    if reset is None or set_value is None:
        return result(None, "invalid_inputs", "unknown_async_control")
    if reset == contract.reset_active and set_value == contract.set_active:
        return result(None, "invalid_inputs", "conflicting_async_controls")
    if reset == contract.reset_active:
        return result(0, "updated", "async_reset")
    if set_value == contract.set_active:
        return result(1, "updated", "async_set")
    active = _bit(current.get(net(contract.event)))
    if active is None:
        return result(None, "invalid_inputs", "unknown_event_control")
    if contract.kind == "latch_high":
        capture = active == 1
        event = "transparent" if capture else "hold"
    else:
        old = _bit(previous.get(net(contract.event)))
        if active == 1 and old is None:
            return result(None, "invalid_inputs", "ambiguous_clock_edge")
        capture = old == 0 and active == 1
        event = "rising_edge" if capture else "hold"
    if not capture:
        return result(state, "held" if state is not None else "unknown_state", event)
    data = _bit(current.get(net(contract.data)))
    return result(data, "updated" if data is not None else "invalid_inputs", event if data is not None else "unknown_sampled_data")


def recognize_sequential(circuit: Circuit, *, library: Iterable[SequentialCellContract] = (),
                         vdd_nets: Iterable[str] = (), vss_nets: Iterable[str] = ()) -> SequentialResult:
    high, low, library = frozenset(vdd_nets), frozenset(vss_nets), tuple(library)
    if high & low or not all(high | low) or len({d.name for d in circuit.devices}) != len(circuit.devices):
        raise ValueError("Sequential scope needs unique occurrences and disjoint nonempty rail identifiers")
    if len({c.cell for c in library}) != len(library):
        raise ValueError("Duplicate sequential contract identity")
    contracts = {c.cell: c for c in library}
    cells, issues = [], []
    for device in circuit.devices:
        identity = device.black_box.cell if device.black_box else device.type
        contract = contracts.get(identity)
        if contract is None:
            continue
        pins = {c.pin: c.net for c in device.connections}
        reason = ""
        if not _matches_opaque_cell(device, contract.cell):
            reason = "Canonical device type contradicts the exact reviewed state cell identity"
        elif device.parameters:
            reason = "Instance overrides are outside the fixed sequential contract"
        elif (len(pins) != len(device.connections) or not all(isinstance(p, str) and p for p in pins)
              or not all(isinstance(n, str) and n for n in pins.values())):
            reason = "Malformed physical interface"
        elif device.black_box and device.black_box.pin_basis == "positional":
            if set(pins) != {f"@{i}" for i in range(1, len(contract.pins) + 1)}:
                reason = "Wrong positional interface"
            else:
                pins = {pin: pins[f"@{i}"] for i, pin in enumerate(contract.pins, 1)}
        elif set(pins) != set(contract.pins):
            reason = "Wrong exact named interface"
        if not reason and (any(pins[p] not in high for p in contract.high_pins)
                           or any(pins[p] not in low for p in contract.low_pins)):
            reason = "Unproved library power/body roles"
        if not reason and (pins[contract.output] in high | low):
            reason = "State output is tied to a declared supply"
        if reason:
            issues.append(LogicIssue("sequential_contract_mismatch", (device.name,), (), reason))
        else:
            cells.append(SequentialCell(device.name, contract, tuple((p, pins[p]) for p in contract.pins)))
    members = {c.instance for c in cells}
    return SequentialResult(circuit, circuit_digest(circuit), tuple(cells),
        tuple(d.name for d in circuit.devices if d.name not in members), tuple(issues), tuple(sorted(high)), tuple(sorted(low)))


@dataclass(frozen=True)
class SequentialHDL:
    module: str
    verilog: str
    net_identifiers: tuple[tuple[str, str], ...]
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    included: tuple[str, ...]
    excluded: tuple[str, ...]
    remainder: tuple[str, ...]
    complete: bool
    unresolved: tuple[LogicIssue, ...]
    assumptions: tuple[str, ...]

    def to_dict(self) -> dict:
        return asdict(self)


def export_sequential_verilog(result: SequentialResult, *, module_name: str = "recognized_state",
                              require_complete: bool = False) -> SequentialHDL:
    """Export known state islands with explicit unknown remainder and cut inputs."""
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_$]*", module_name) or module_name in _VERILOG_KEYWORDS:
        raise ValueError("Invalid state module name")
    if circuit_digest(result.circuit) != result.circuit_sha256:
        raise ValueError("Sequential evidence is stale")
    drivers, excluded, issues = {}, set(), list(result.unresolved)
    for cell in result.cells:
        drivers.setdefault(cell.net(cell.contract.output), []).append(cell)
    for net, owners in drivers.items():
        if len(owners) > 1:
            excluded.update(c.instance for c in owners)
            issues.append(LogicIssue("multiple_state_drivers", tuple(c.instance for c in owners), (net,), "State outputs have no resolved single-driver interpretation"))
    by_name = {c.instance: c for c in result.cells}
    for cell in result.cells:
        output = cell.net(cell.contract.output)
        for device in result.circuit.devices:
            attached = tuple(p for p in device.connections if p.net == output)
            if not attached:
                continue
            if device.name == cell.instance:
                if any(cell.net(pin) == output for pin in (cell.contract.event, cell.contract.reset, cell.contract.set_pin) if pin):
                    excluded.add(cell.instance)
                    issues.append(LogicIssue("self_driven_state_event", (cell.instance,), (output,),
                        "Self-driven clock/reset/set requires a feedback timing interpretation beyond this state island"))
                continue
            other = by_name.get(device.name)
            roles = ({f"@{i}": pin for i, pin in enumerate(other.contract.pins, 1)}
                     if other and device.black_box and device.black_box.pin_basis == "positional" else {})
            input_only = other is not None and all(roles.get(p.pin, p.pin) in other.contract.inputs for p in attached)
            if other is not None and input_only:
                same = (cell.net(cell.contract.channel_high), cell.net(cell.contract.channel_low)) == (other.net(other.contract.channel_high), other.net(other.contract.channel_low))
                if not same:
                    excluded.add(other.instance)
                    issues.append(LogicIssue("unproved_state_domain_crossing", (cell.instance, other.instance), (output,), "No sequential level-transfer authority for unequal channel domains"))
            elif not (resolve_mos_terminals(device) is not None and all(p.pin.casefold() == "g" for p in attached)):
                excluded.add(cell.instance)
                issues.append(LogicIssue("unsafe_state_output_attachment", (device.name,), (output,), "State output has no approved input-only load interpretation"))
    cells = tuple(c for c in result.cells if c.instance not in excluded)
    complete = bool(cells) and not excluded and not result.remainder
    if not cells or require_complete and not complete:
        raise LogicExportError("Requested sequential HDL has no eligible complete state island")
    high, low = set(result.high_nets), set(result.low_nets)
    outputs = tuple(sorted({c.net(c.contract.output) for c in cells}))
    signals = set(outputs) | {c.net(pin) for c in cells for pin in c.contract.inputs}
    inputs = tuple(sorted(signals - set(outputs) - high - low))
    names = {net: f"n{i}" for i, net in enumerate(sorted(signals))}
    lines = ["// Reviewed binary state contracts; initial state intentionally unknown.",
        "// Behavioral edge tracking rejects ambiguous X/Z clock edges; timing/metastability remain outside this model.",
        "`default_nettype none", f"module {module_name} ({', '.join(names[n] for n in (*inputs, *outputs))});"]
    if inputs:
        lines.append("input wire " + ", ".join(names[n] for n in inputs) + ";")
    lines.append("output wire " + ", ".join(names[n] for n in outputs) + ";")
    for net in sorted(signals & (high | low)):
        lines.append(f"wire {names[net]} = 1'b{int(net in high)};")
    for index, cell in enumerate(cells):
        contract = cell.contract
        signal = lambda pin: names[cell.net(pin)]
        state, previous = f"s{index}", f"previous_clock{index}"
        lines.extend((f"reg {state};", f"assign {signal(contract.output)} = {state};"))
        sensitivities = [signal(contract.event)]
        if contract.kind == "latch_high":
            sensitivities.append(signal(contract.data))
        sensitivities.extend(signal(pin) for pin in (contract.reset, contract.set_pin) if pin)
        if contract.kind == "dff_posedge":
            lines.append(f"reg {previous};")
        lines.append("always @(" + " or ".join(sensitivities) + ") begin")
        reset = f"({signal(contract.reset)} === 1'b{contract.reset_active})" if contract.reset else "1'b0"
        set_value = f"({signal(contract.set_pin)} === 1'b{contract.set_active})" if contract.set_pin else "1'b0"
        unknown = " || ".join(f"(({signal(pin)} !== 1'b0) && ({signal(pin)} !== 1'b1))" for pin in (contract.reset, contract.set_pin) if pin) or "1'b0"
        lines.extend((f"  if ({unknown} || ({reset} && {set_value})) {state} <= 1'bx;",
                      f"  else if ({reset}) {state} <= 1'b0;", f"  else if ({set_value}) {state} <= 1'b1;"))
        if contract.kind == "latch_high":
            lines.extend((f"  else if ({signal(contract.event)} === 1'b1) {state} <= {signal(contract.data)};",
                          f"  else if ({signal(contract.event)} !== 1'b0) {state} <= 1'bx;"))
        else:
            clock = signal(contract.event)
            lines.extend((f"  else if ({clock} === 1'b1 && {previous} === 1'b0) {state} <= {signal(contract.data)};",
                          f"  else if (({clock} !== 1'b0 && {clock} !== 1'b1) || ({clock} === 1'b1 && {previous} !== 1'b0 && {previous} !== 1'b1)) {state} <= 1'bx;",
                          f"  {previous} = {clock};"))
        lines.append("end")
    lines.extend(("endmodule", "`default_nettype wire", ""))
    remainder = tuple(sorted(set(result.remainder) | excluded))
    return SequentialHDL(module_name, "\n".join(lines), tuple(sorted(names.items())), inputs, outputs,
        tuple(c.instance for c in cells), tuple(sorted(excluded)), remainder, complete, tuple(issues), result.assumptions)


_SOURCE_HASHES = {
    "cells/dfrtp/sky130_fd_sc_hd__dfrtp.functional.v": "511c8d4ac435d10674238dfe3ad764b2d0c4da56d0716b4cbba6d7a04cd251e0",
    "cells/dlxtp/sky130_fd_sc_hd__dlxtp.functional.v": "b9d9c2c5d37a23b4a44414a9fa0d1e98f917899102d825b4ae65c7213cdd67f9",
    "models/udp_dff_pr/sky130_fd_sc_hd__udp_dff_pr.v": "fc07ffbd37bc042a95531da8bb421436f1034b435966b57d05e3f1a83fb10e7b",
    "models/udp_dlatch_p/sky130_fd_sc_hd__udp_dlatch_p.v": "a50221f6fea6f60c0f12acde5ec2b82393451dca0587b2c3012e66a1ceb24468",
    "cells/dfrtp/sky130_fd_sc_hd__dfrtp_1.spice": "624808d817faf1b89a4299580acb8873fc0b6e9898cc3cfab8493bff836f1101",
    "cells/dlxtp/sky130_fd_sc_hd__dlxtp_1.spice": "7aa511de2370a2d6862e60722b1e0d90afbaefa93ceaab072362d08c99da600a",
}


def build_sky130_sequential_library(directory: str | Path) -> tuple[SequentialCellContract, ...]:
    """Load two exact source-reviewed cells, checked by the standalone UDP oracle."""
    directory = Path(directory)
    for path, digest in _SOURCE_HASHES.items():
        if hashlib.sha256((directory / path).read_bytes()).hexdigest() != digest:
            raise ValueError("Pinned sequential source mismatch: " + path)
    origin = "https://github.com/google/skywater-pdk-libs-sky130_fd_sc_hd/tree/ac7fb61f06e6470b94e8afdf7c25268f62fbd7b1"
    sources = tuple(sorted(_SOURCE_HASHES.items()))
    return (
        SequentialCellContract("sky130_fd_sc_hd__dfrtp_1", ("CLK", "D", "RESET_B", "VGND", "VNB", "VPB", "VPWR", "Q"),
            "D", "CLK", "Q", "dff_posedge", ("VPWR", "VPB"), ("VGND", "VNB"), "VPWR", "VGND", origin,
            reset="RESET_B", source_sha256=sources),
        SequentialCellContract("sky130_fd_sc_hd__dlxtp_1", ("D", "GATE", "VGND", "VNB", "VPB", "VPWR", "Q"),
            "D", "GATE", "Q", "latch_high", ("VPWR", "VPB"), ("VGND", "VNB"), "VPWR", "VGND", origin,
            source_sha256=sources),
    )
