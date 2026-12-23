"""Exact reviewed level-transfer interfaces with explicit domain prerequisites.

Local functional authority comes from a reviewed opaque-cell contract, never a
transistor recurrence. Numeric source paths qualify only the supplied static
requirements; the result does not authorize global Boolean propagation.
"""
from __future__ import annotations
from dataclasses import asdict, dataclass
from fractions import Fraction
import hashlib
from pathlib import Path
import re
from typing import Iterable

from .domain_qualification import RelativeVoltage, relative_voltage
from .logic import circuit_digest, _validate_opaque_identity, _matches_opaque_cell
from .mos_interfaces import resolve_mos_terminals
from .power_domains import validate_power_evidence


@dataclass(frozen=True)
class TransferRequirement:
    positive_pin: str
    negative_pin: str
    minimum: str
    maximum: str
    purpose: str
    provenance: str

    def __post_init__(self):
        if (not all(isinstance(s, str) and s.strip() for s in (self.positive_pin, self.negative_pin, self.minimum, self.maximum, self.purpose, self.provenance))
                or self.positive_pin == self.negative_pin or self.purpose not in {'input_supply', 'output_supply', 'body', 'reference', 'isolation'}):
            raise ValueError('Transfer requirements need exact distinct pins, bounded voltage, purpose and provenance')
        try:
            low, high = Fraction(self.minimum), Fraction(self.maximum)
        except (ValueError, ZeroDivisionError) as exc:
            raise ValueError('Transfer limits must be exact numeric values') from exc
        if low > high:
            raise ValueError('Transfer voltage limits are reversed')


@dataclass(frozen=True)
class LevelTransferContract:
    cell: str
    pins: tuple[str, ...]
    input_pin: str
    output_pin: str
    input_high: str
    input_low: str
    output_high: str
    output_low: str
    body_pins: tuple[str, ...]
    function: tuple[int, int]
    requirements: tuple[TransferRequirement, ...]
    requirements_complete: bool
    provenance: str
    source_sha256: tuple[tuple[str, str], ...] = ()

    def __post_init__(self):
        _validate_opaque_identity(self.cell)
        fields = (self.pins, self.body_pins, self.function, self.requirements, self.source_sha256)
        if any(not isinstance(v, tuple) for v in fields) or type(self.requirements_complete) is not bool:
            raise ValueError('Transfer contracts need immutable interfaces and explicit completeness')
        supplies = (self.input_high, self.input_low, self.output_high, self.output_low)
        roles = (self.input_pin, self.output_pin, *supplies, *self.body_pins)
        if (not self.cell or not self.provenance.strip() or not all(isinstance(p, str) and p for p in roles)
                or len(set(self.pins)) != len(self.pins) or len(set(self.body_pins)) != len(self.body_pins)
                or set(roles) != set(self.pins) or self.input_pin == self.output_pin
                or {self.input_pin, self.output_pin} & set((*supplies, *self.body_pins))
                or set(self.body_pins) & set(supplies) or self.input_high == self.input_low or self.output_high == self.output_low):
            raise ValueError('Every physical transfer pin needs an exact signal, supply or body role')
        if len(self.function) != 2 or any(type(bit) is not int or bit not in (0, 1) for bit in self.function):
            raise ValueError('One-input Boolean transfer needs exactly two binary rows')
        if any(not isinstance(r, TransferRequirement) or {r.positive_pin, r.negative_pin} - set(self.pins) for r in self.requirements):
            raise ValueError('Transfer requirements must refer to physical contract pins')
        if any(not path or not re.fullmatch(r'[0-9a-f]{64}', digest) for path, digest in self.source_sha256):
            raise ValueError('Source provenance needs exact lowercase SHA-256')


@dataclass(frozen=True)
class TransferCheck:
    requirement: TransferRequirement
    positive_net: str
    negative_net: str
    observation: RelativeVoltage
    status: str


@dataclass(frozen=True)
class TransferIssue:
    device: str
    code: str
    detail: str


@dataclass(frozen=True)
class QualifiedTransfer:
    device: str
    cell: str
    input_net: str
    output_net: str
    input_domain: tuple[str, str]
    output_domain: tuple[str, str]
    body_bindings: tuple[tuple[str, str], ...]
    function: tuple[int, int]
    status: str
    checks: tuple[TransferCheck, ...]
    unresolved: tuple[str, ...]
    attachments: tuple[tuple[str, str, str], ...]
    provenance: str
    source_sha256: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class DomainTransferQuery:
    circuit_sha256: str
    transfers: tuple[QualifiedTransfer, ...]
    remainder: tuple[str, ...]
    issues: tuple[TransferIssue, ...]
    assumptions: tuple[str, ...] = (
        'Qualified means every explicit requirement of this reviewed static cell contract is established, not independent transistor verification.',
        'The input is assumed binary relative to its own input supply pair; the output function is relative to the separate output supply pair.',
        'Source constraints are reference-relative; no global ground, missing body condition or electrical rating is invented.',
        'Delay, startup, transient waveforms, loading strength, metastability, sequencing and isolation behavior beyond the declared contract remain unproved.',
        'No transfer result changes global CMOS rails, recognizes an arbitrary recurrent circuit, or automatically enters Boolean HDL/control propagation.',
    )

    def to_dict(self):
        return asdict(self)


def _missing_requirements(contract: LevelTransferContract) -> tuple[str, ...]:
    missing = []
    for purpose, high, low in (('input_supply', contract.input_high, contract.input_low), ('output_supply', contract.output_high, contract.output_low)):
        if not any(r.purpose == purpose and (r.positive_pin, r.negative_pin) == (high, low) and Fraction(r.minimum) > 0 for r in contract.requirements):
            missing.append('missing_positive_' + purpose + '_requirement')
    region_edges = {}
    for requirement in contract.requirements:
        if requirement.purpose in {'body', 'isolation'}:
            region_edges.setdefault(requirement.positive_pin, set()).add(requirement.negative_pin)
            region_edges.setdefault(requirement.negative_pin, set()).add(requirement.positive_pin)
    supplies = {contract.input_high, contract.input_low, contract.output_high, contract.output_low}
    for body in contract.body_pins:
        pending, visited = [body], {body}
        while pending:
            for neighbor in region_edges.get(pending.pop(), set()) - visited:
                visited.add(neighbor)
                pending.append(neighbor)
        if not visited & supplies:
            missing.append('missing_body_reference_requirement:' + body)
    if contract.input_low != contract.output_low and not any(r.purpose in {'reference', 'isolation'} and
            {r.positive_pin, r.negative_pin} == {contract.input_low, contract.output_low} for r in contract.requirements):
        missing.append('missing_reference_offset_requirement')
    if not contract.requirements_complete:
        missing.append('contract_operating_requirements_incomplete')
    return tuple(missing)


def qualify_domain_transfers(analysis, *, library: Iterable[LevelTransferContract] = ()) -> DomainTransferQuery:
    circuit, library = analysis.circuit, tuple(library)
    if circuit_digest(circuit) != analysis.circuit_sha256:
        raise ValueError('Transfer analysis has stale canonical scope')
    if len({c.cell for c in library}) != len(library):
        raise ValueError('Duplicate exact transfer contract identity')
    if analysis.power_evidence is not None:
        validate_power_evidence(circuit, analysis.power_evidence)
    contracts = {c.cell: c for c in library}
    result, issues = [], []
    for device in circuit.devices:
        contract = contracts.get(device.black_box.cell if device.black_box else device.type)
        if contract is None:
            continue
        if not _matches_opaque_cell(device, contract.cell):
            issues.append(TransferIssue(device.name, 'transfer_identity_conflict', 'Canonical device type contradicts the exact reviewed transfer cell identity'))
            continue
        pins = {p.pin: p.net for p in device.connections}
        if (device.parameters or len(pins) != len(device.connections)
                or not all(isinstance(p, str) and p and isinstance(n, str) and n for p, n in pins.items())):
            issues.append(TransferIssue(device.name, 'transfer_interface_mismatch', 'Fixed cell contract requires unique nonempty physical pins without instance overrides'))
            continue
        if device.black_box and device.black_box.pin_basis == 'positional':
            if set(pins) != {f'@{i}' for i in range(1, len(contract.pins)+1)}:
                issues.append(TransferIssue(device.name, 'transfer_interface_mismatch', 'Exact ordinal positional interface does not match'))
                continue
            pins = {pin: pins[f'@{i}'] for i, pin in enumerate(contract.pins, 1)}
        elif set(pins) != set(contract.pins):
            issues.append(TransferIssue(device.name, 'transfer_interface_mismatch', 'Exact named interface does not match'))
            continue
        input_net, output_net = pins[contract.input_pin], pins[contract.output_pin]
        input_domain = pins[contract.input_high], pins[contract.input_low]
        output_domain = pins[contract.output_high], pins[contract.output_low]
        bodies = tuple((p, pins[p]) for p in contract.body_pins)
        if ({input_net, output_net} & set((*input_domain, *output_domain, *(n for p, n in bodies)))
                or input_net == output_net or input_domain[0] == input_domain[1] or output_domain[0] == output_domain[1]):
            issues.append(TransferIssue(device.name, 'transfer_interface_short', 'Signal/supply/body short prevents the declared independent transfer interface'))
            continue
        unresolved, checks = list(_missing_requirements(contract)), []
        if analysis.power_evidence is None:
            unresolved.append('no_independent_power_evidence')
        else:
            for requirement in contract.requirements:
                positive, negative = pins[requirement.positive_pin], pins[requirement.negative_pin]
                observation = relative_voltage(analysis.power_evidence, positive, negative)
                status = observation.status
                if status == 'established':
                    status = 'established' if Fraction(requirement.minimum) <= Fraction(observation.value) <= Fraction(requirement.maximum) else 'contradicted'
                checks.append(TransferCheck(requirement, positive, negative, observation, status))
                if status == 'unresolved':
                    unresolved.append('unresolved_requirement:' + requirement.purpose + ':' + requirement.positive_pin + '-' + requirement.negative_pin)
        attachments = tuple((other.name, pin.pin, pin.net) for other in circuit.devices if other.name != device.name
                            for pin in other.connections if pin.net in {input_net, output_net})
        for other in circuit.devices:
            attached = tuple(p for p in other.connections if p.net == output_net)
            if other.name == device.name or not attached:
                continue
            if not (resolve_mos_terminals(other) is not None and all(p.pin.casefold() == 'g' for p in attached)):
                unresolved.append('unproved_output_attachment:' + other.name)
        status = ('contradicted' if any(c.status == 'contradicted' for c in checks) else
                  'unresolved' if unresolved or not checks else 'qualified')
        result.append(QualifiedTransfer(device.name, contract.cell, input_net, output_net, input_domain, output_domain,
            bodies, contract.function, status, tuple(checks), tuple(unresolved), attachments, contract.provenance, contract.source_sha256))
    known = {r.device for r in result}
    return DomainTransferQuery(analysis.circuit_sha256, tuple(result), tuple(d.name for d in circuit.devices if d.name not in known), tuple(issues))


def evaluate_domain_transfer(transfer: QualifiedTransfer, input_value: int) -> int:
    """Evaluate one qualified contract under its explicit binary input assumption."""
    if transfer.status != 'qualified' or type(input_value) is not int or input_value not in (0, 1):
        raise ValueError('Transfer evaluation requires qualified declared domains and an exact binary input')
    return transfer.function[input_value]


_TRANSFER_SOURCES = (
    ('sky130_fd_sc_hd__lpflow_lsbuf_lh_isowell_tap_1.spice', '2961ba462306ccaeae4b40c2e7c1be368f4b79114cbace872bb858eb7f7d0d50'),
    ('sky130_fd_sc_hd__lpflow_lsbuf_lh_isowell_tap.functional.v', 'ef6926aa4b0096bcf72c6e78bbd209c40f82db34d481a697f6e4f1f659f94f39'),
)


def build_sky130_transfer_contract(directory: str | Path) -> LevelTransferContract:
    """Pinned functional/interface witness; absent electrical limits stay unresolved."""
    directory = Path(directory)
    for path, digest in _TRANSFER_SOURCES:
        if hashlib.sha256((directory/path).read_bytes()).hexdigest() != digest:
            raise ValueError('Pinned transfer source mismatch: ' + path)
    return LevelTransferContract('sky130_fd_sc_hd__lpflow_lsbuf_lh_isowell_tap_1',
        ('A', 'LOWLVPWR', 'VGND', 'VPB', 'VPWR', 'X'), 'A', 'X', 'LOWLVPWR', 'VGND', 'VPWR', 'VGND',
        ('VPB',), (0, 1), (), False,
        'https://github.com/google/skywater-pdk-libs-sky130_fd_sc_hd/tree/ac7fb61f06e6470b94e8afdf7c25268f62fbd7b1/cells/lpflow_lsbuf_lh_isowell_tap; functional buffer and physical supply/body interface only',
        _TRANSFER_SOURCES)
