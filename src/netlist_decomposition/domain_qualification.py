"""Reference-relative checks of declared device/domain requirements.

Only represented numeric source constraints determine voltages here. Unknown
waveforms stay unknown; satisfied declared static bounds do not constitute
transient, isolation, safe-operating-area or complete Boolean qualification.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from .analysis import CircuitAnalysis
from .power_domains import PowerDomainEvidence, _decimal, _relative, _voltage_graph


@dataclass(frozen=True)
class RelativeVoltage:
    positive: str
    negative: str
    status: str
    value: str | None
    witnesses: tuple[str, ...]
    basis: str


@dataclass(frozen=True)
class DeviceLimitCheck:
    device: str
    positive_role: str
    negative_role: str
    positive_net: str | None
    negative_net: str | None
    minimum: str
    maximum: str
    status: str
    observed: RelativeVoltage | None
    authority: str
    reason: str


@dataclass(frozen=True)
class DeviceDomainQualification:
    device: str
    family: str
    channel_behavior: str
    checks: tuple[DeviceLimitCheck, ...]
    status: str
    unresolved: tuple[str, ...]


@dataclass(frozen=True)
class DomainQualification:
    circuit_sha256: str
    devices: tuple[DeviceDomainQualification, ...]
    assumptions: tuple[str, ...]


def relative_voltage(evidence: PowerDomainEvidence, positive: str, negative: str) -> RelativeVoltage:
    """Inspect exact source constraints without choosing a global ground.

    A contradictory connected component invalidates even an otherwise known
    voltage within it. Unrepresented net pairs return unresolved, never zero.
    """
    if not all(isinstance(n, str) and n for n in (positive, negative)):
        raise ValueError("Relative voltage requires nonempty net identities")
    graph = _voltage_graph(evidence.voltages)
    _, _, components, conflicts, issues = graph
    conflicted = {components[n] for n in (positive, negative) if n in components} & conflicts
    if conflicted:
        witnesses = tuple(sorted({w for issue in issues if positive in issue.nets or negative in issue.nets
                                  for w in issue.witnesses}))
        return RelativeVoltage(positive, negative, "contradicted", None, witnesses, "inconsistent_source_constraints")
    if positive == negative:
        return RelativeVoltage(positive, negative, "established", "0", (), "same_literal_net")
    value, sources = _relative(positive, negative, graph)
    if value is None:
        return RelativeVoltage(positive, negative, "unresolved", None, (), "no_numeric_relative_constraint")
    return RelativeVoltage(positive, negative, "established", _decimal(value), sources, "numeric_source_path")


def qualify_device_domains(analysis: CircuitAnalysis) -> DomainQualification:
    """Evaluate every explicitly supplied voltage limit, including region pins.

    Technology bindings retain original substrate/isolation roles omitted from
    conduction recognition. Multiple contacts with one role can bind a limit
    only when all those contacts share one literal net.
    """
    evidence = analysis.power_evidence
    if evidence is None:
        return DomainQualification(analysis.circuit_sha256, (), ("Power evidence was not supplied.",))
    bindings = {} if analysis.technology_resolution is None else {
        b.device: b for b in analysis.technology_resolution.bindings}
    contracts = {} if analysis.technology_resolution is None else {
        (c.identity, c.variant): c for c in analysis.technology_resolution.registry.contracts}
    result = []
    for capability in evidence.devices:
        binding = bindings.get(capability.device)
        role_nets = {}
        for terminal in binding.terminals if binding is not None else capability.terminals:
            role_nets.setdefault(terminal.role, set()).add(terminal.net)
        body = binding.effective_body if binding is not None else capability.effective_body
        if body is not None:
            role_nets.setdefault("body", {body})
        contract = None if binding is None else contracts[binding.identity, binding.variant]
        limits = getattr(contract, "voltage_limits", ()) if contract is not None else capability.voltage_limits
        checks = []
        for limit in limits:
            pn, nn = role_nets.get(limit.positive_role, set()), role_nets.get(limit.negative_role, set())
            positive = next(iter(pn)) if len(pn) == 1 else None
            negative = next(iter(nn)) if len(nn) == 1 else None
            observation = relative_voltage(evidence, positive, negative) if positive and negative else None
            if observation is None:
                status, reason = "unresolved", "missing_or_multiple_role_nets"
            elif observation.status != "established":
                status, reason = observation.status, observation.basis
            elif Fraction(limit.minimum) <= Fraction(observation.value) <= Fraction(limit.maximum):
                status, reason = "established", "within_declared_static_bounds"
            else:
                status, reason = "contradicted", "outside_declared_static_bounds"
            checks.append(DeviceLimitCheck(capability.device, limit.positive_role, limit.negative_role,
                positive, negative, limit.minimum, limit.maximum, status, observation, limit.basis, reason))
        status = ("contradicted" if any(c.status == "contradicted" for c in checks) else
                  "established" if checks and all(c.status == "established" for c in checks) else "unresolved")
        unresolved = ["transient_waveforms", "safe_operating_area", "complete_operating_model"]
        if not checks:
            unresolved.append("no_declared_voltage_limits")
        if any(role in role_nets for role in ("pwell", "nwell", "substrate", "isolation", "well")):
            unresolved.append("region_junction_and_isolation_behavior")
        if capability.channel_behavior == "unproved":
            unresolved.append("channel_abstraction_authority")
        result.append(DeviceDomainQualification(capability.device, capability.family,
            capability.channel_behavior, tuple(checks), status, tuple(unresolved)))
    return DomainQualification(analysis.circuit_sha256, tuple(result), (
        "Status applies only to the explicitly declared static voltage requirements.",
        "No ground reference, bias input label, missing waveform or device rating is inferred.",
        "Satisfied bounds do not authorize cross-domain Boolean propagation or transient power behavior.",))
