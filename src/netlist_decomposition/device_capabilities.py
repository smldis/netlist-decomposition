"""Exact device interfaces and technology authority, independent of recognition.

Canonical polarity establishes connectivity roles, not model operating limits
or ideal-switch behavior. Profiles are explicit reviewed caller authority for
an exact model identity and complete terminal interface; they are not inferred
from model-name substrings. No profile changes the canonical input circuit.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation
from typing import Iterable

from spice_canonical.canonical_netlist import Circuit, Device

from .mos_interfaces import resolve_mos_terminals


@dataclass(frozen=True)
class TerminalRole:
    pin: str
    role: str


@dataclass(frozen=True)
class TerminalBinding:
    pin: str
    role: str
    net: str


@dataclass(frozen=True)
class VoltageLimit:
    """Profile text authority; limits are not checked against an operating point."""
    positive_role: str
    negative_role: str
    minimum: str
    maximum: str
    basis: str

    def __post_init__(self) -> None:
        try:
            low, high = Decimal(self.minimum), Decimal(self.maximum)
        except (InvalidOperation, TypeError, ValueError) as error:
            raise ValueError("Voltage bounds require numeric volts") from error
        if (not low.is_finite() or not high.is_finite() or low > high or not self.basis.strip()
                or not self.positive_role or not self.negative_role or self.positive_role == self.negative_role):
            raise ValueError("Voltage limits require distinct roles, ordered finite bounds and authority")


@dataclass(frozen=True)
class DeviceCapabilityProfile:
    name: str
    identity: str
    canonical_type: str
    polarity: str
    family: str
    terminals: tuple[TerminalRole, ...]
    provenance: str
    channel_behavior: str = "unproved"
    voltage_limits: tuple[VoltageLimit, ...] = ()

    def __post_init__(self) -> None:
        if not all(isinstance(x, str) and x.strip() for x in
                   (self.name, self.identity, self.canonical_type, self.provenance)):
            raise ValueError("An exact identity, canonical type and provenance are required")
        if self.polarity not in {"n", "p"} or self.family not in {"cmos", "dmos", "unknown"}:
            raise ValueError("Explicit supported polarity and family are required")
        if self.channel_behavior not in {"unproved", "oriented", "ideal_bidirectional"}:
            raise ValueError("Unsupported channel behavior")
        if self.family != "cmos" and self.channel_behavior == "ideal_bidirectional":
            raise ValueError("Only an explicit CMOS profile may authorize this ideal abstraction")
        if not isinstance(self.terminals, tuple) or not isinstance(self.voltage_limits, tuple):
            raise ValueError("Profile interfaces and limits must be immutable")
        pins = [x.pin for x in self.terminals]
        roles = [x.role for x in self.terminals]
        allowed = {"drain", "gate", "source", "body", "pwell", "nwell", "well", "isolation", "substrate", "auxiliary",
                   "thermal_junction", "thermal_case"}
        if (not all(isinstance(p, str) and p for p in pins) or len(set(pins)) != len(pins)
                or not set(roles) <= allowed or any(roles.count(r) != 1 for r in ("drain", "gate", "source"))
                or any(roles.count(r) > 1 for r in ("body", "pwell", "nwell"))):
            raise ValueError("Profile needs one distinct drain/gate/source and a complete role map")
        native = {"nmos": "n", "pmos": "p"}.get(self.canonical_type)
        if native is not None and native != self.polarity:
            raise ValueError("Profile polarity contradicts canonical polarity")
        limit_roles = set(roles) | {"body"}  # Every valid MOS profile has an effective B, including B=S.
        if any(x.positive_role not in limit_roles or x.negative_role not in limit_roles or not x.basis
               for x in self.voltage_limits):
            raise ValueError("Voltage limits must cite represented roles and their authority")


@dataclass(frozen=True)
class DeviceCapability:
    device: str
    canonical_type: str
    polarity: str
    family: str
    identities: tuple[tuple[str, str], ...]
    terminals: tuple[TerminalBinding, ...]
    basis: str
    profile: str
    provenance: str
    channel_behavior: str
    voltage_limits: tuple[VoltageLimit, ...] = ()
    issues: tuple[str, ...] = ()
    effective_body: str | None = None
    body_basis: str | None = None

    def net(self, role: str) -> str | None:
        """Return a unique role binding; multiple well/isolation roles stay explicit."""
        found = tuple(x.net for x in self.terminals if x.role == role)
        if role == "body" and not found:
            return self.effective_body
        return found[0] if len(found) == 1 else None

    def to_dict(self) -> dict:
        return asdict(self)


def _identities(device: Device) -> tuple[tuple[str, str], ...]:
    rows = [(p.name.casefold(), p.value) for p in device.parameters
            if p.name.casefold() in {"model", "source_type"}]
    if device.black_box is not None:
        rows.append(("black_box", device.black_box.cell))
    if device.type not in {"nmos", "pmos"} and not rows:
        rows.append(("type", device.type))
    return tuple(sorted(rows))


def device_capabilities(circuit: Circuit, *,
                        profiles: Iterable[DeviceCapabilityProfile] = ()) -> tuple[DeviceCapability, ...]:
    """Describe MOS-like devices without erasing model or additional terminals.

    A profile matches only when every represented model/wrapper/source identity
    equals its exact identity, the canonical type agrees, and every physical pin
    appears exactly once. Unknown devices are included with unproved polarity;
    they cannot become channel topology. Positional wrappers need preparation
    with independently reviewed named interfaces before profile application.
    """
    profiles = tuple(profiles)
    keys = [(p.identity, p.canonical_type, frozenset(t.pin for t in p.terminals)) for p in profiles]
    if len(set(keys)) != len(keys) or len({p.name for p in profiles}) != len(profiles):
        raise ValueError("Duplicate technology profile identity or name")
    names = [d.name for d in circuit.devices]
    if len(set(names)) != len(names) or not all(names):
        raise ValueError("Device occurrences must have unique nonempty names")
    result = []
    for d in sorted(circuit.devices, key=lambda x: x.name):
        identities = _identities(d)
        native = {"nmos": "n", "pmos": "p"}.get(d.type, "")
        pins = [c.pin for c in d.connections]
        selected = [p for p in profiles if p.canonical_type == d.type and identities
                    and all(value == p.identity for _, value in identities)]
        exact = [p for p in selected if set(pins) == {t.pin for t in p.terminals}]
        profile = exact[0] if len(exact) == 1 else selected[0] if len(selected) == 1 else None
        valid = (len(set(pins)) == len(pins) and all(pins)
                 and all(isinstance(c.net, str) and c.net for c in d.connections))
        issues = []
        if not valid:
            issues.append("ambiguous_or_empty_terminals")
        if len({v for _, v in identities}) > 1:
            issues.append("conflicting_model_identities")
        if len({k for k, _ in identities}) != len(identities):
            issues.append("duplicate_model_identity_field")
        if d.black_box is not None and d.black_box.pin_basis != "named":
            issues.append("unresolved_positional_interface")
        if profile is not None:
            if (not valid or issues or set(pins) != {t.pin for t in profile.terminals}
                    or (d.black_box is not None and d.black_box.pin_basis != "named")):
                issues.append("profile_terminal_interface_mismatch")
                profile = None
        if profile is not None:
            mapped = {c.pin: c.net for c in d.connections}
            roles = {t.role: mapped[t.pin] for t in profile.terminals}
            result.append(DeviceCapability(d.name, d.type, profile.polarity, profile.family,
                identities, tuple(TerminalBinding(t.pin, t.role, mapped[t.pin]) for t in profile.terminals),
                "reviewed_exact_profile", profile.name, profile.provenance, profile.channel_behavior,
                profile.voltage_limits, tuple(issues), roles.get("body", roles["source"]),
                "explicit_terminal" if "body" in roles else "implicit_source_tie"))
            continue
        resolved = resolve_mos_terminals(d)
        if resolved is not None and valid and not issues:
            mapping = {"d": "drain", "g": "gate", "s": "source", "b": "body", "pw": "pwell", "nw": "nwell"}
            bindings = tuple(TerminalBinding(c.pin, mapping[c.pin.casefold()], c.net) for c in d.connections)
            if identities:
                issues.append("unprofiled_model_behavior")
            result.append(DeviceCapability(d.name, d.type, native, "unknown", identities, bindings,
                "canonical_terminal_roles", "", "Canonical type and named D/G/S with optional B/PW/NW; omitted B defaults to S",
                "unproved", (), tuple(issues), resolved.body, resolved.body_basis))
        else:
            if native and resolved is None:
                issues.append("unprofiled_terminal_interface")
            # Keep every original terminal, including unfamiliar isolation pins.
            result.append(DeviceCapability(d.name, d.type, "", "unknown", identities,
                tuple(TerminalBinding(c.pin, "unresolved", c.net) for c in d.connections),
                "unresolved_interface", "", "", "unproved", (), tuple(issues)))
    return tuple(result)
