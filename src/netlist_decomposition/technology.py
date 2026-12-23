"""TOML authority for exact opaque interfaces and an explicit functional view.

Resolution never opens a wrapper definition. The literal circuit remains the
source of represented incidence; the functional circuit is a declared-role
projection for existing recognizers, not an electrically equivalent netlist.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import hashlib
import json
from pathlib import Path
import tomllib
from typing import Mapping

from spice_canonical.canonical_netlist import BlackBox, Circuit, Connection, Device, Parameter
from .device_capabilities import DeviceCapabilityProfile, TerminalBinding, TerminalRole, VoltageLimit
from .logic import circuit_digest


_CORE = {
    "mos": {"drain": "d", "gate": "g", "source": "s", "body": "b"},
    "bjt": {"collector": "c", "base": "b", "emitter": "e"},
    "resistor": {"positive": "p", "negative": "n"},
    "capacitor": {"positive": "p", "negative": "n"},
    "inductor": {"positive": "p", "negative": "n"},
    "diode": {"anode": "a", "cathode": "k"},
}
_ANCILLARY = frozenset({"pwell", "nwell", "well", "substrate", "isolation", "thermal_junction", "thermal_case"})
_RESERVED = frozenset({"technology_contract", "technology_family", "technology_ancillary_roles", "technology_channel_behavior"})


@dataclass(frozen=True)
class DeviceContract:
    identity: str
    variant: str
    kind: str
    pins: tuple[str, ...]
    roles: tuple[str, ...]
    provenance: str
    polarity: str = ""
    family: str = ""
    channel_behavior: str = "unproved"
    voltage_limits: tuple[VoltageLimit, ...] = ()

    def __post_init__(self):
        if (not all(isinstance(x, str) and x.strip() for x in (self.identity, self.variant, self.provenance))
                or not all(isinstance(x, str) for x in (self.kind, self.polarity, self.family, self.channel_behavior))
                or self.kind not in _CORE or not isinstance(self.pins, tuple) or not isinstance(self.roles, tuple)
                or len(self.pins) != len(self.roles) or not self.pins
                or not all(isinstance(p, str) and p and not p.startswith("@") for p in self.pins)
                or not all(isinstance(r, str) and r for r in self.roles)
                or len(set(self.pins)) != len(self.pins)
                or any(self.roles.count(r) > 1 for r in self.roles if r not in _ANCILLARY)):
            raise ValueError("Contract needs exact identity, variant, unique ordered pins/core roles and provenance")
        required = set(_CORE[self.kind]) - ({"body"} if self.kind == "mos" else set())
        if not required <= set(self.roles) or not set(self.roles) <= set(_CORE[self.kind]) | _ANCILLARY:
            raise ValueError("Every conduction/control role is required; extra contacts need declared ancillary roles")
        if self.kind == "mos":
            if self.polarity not in {"n", "p", "unknown"} or self.family not in {"cmos", "dmos", "unknown"}:
                raise ValueError("MOS contracts require polarity and technology family")
            if self.channel_behavior not in {"unproved", "oriented", "ideal_bidirectional"}:
                raise ValueError("Unsupported MOS channel abstraction")
            if self.channel_behavior == "ideal_bidirectional" and self.family != "cmos":
                raise ValueError("An oriented/unknown power MOS cannot authorize ideal CMOS behavior")
        elif self.kind == "bjt":
            if self.polarity not in {"npn", "pnp"} or self.family or self.channel_behavior != "unproved":
                raise ValueError("BJT contracts require NPN/PNP polarity, not a MOS abstraction")
        elif self.polarity or self.family or self.channel_behavior != "unproved":
            raise ValueError("Nontransistor contracts do not carry transistor polarity/channel authority")
        limit_roles = set(self.roles) | ({"body"} if self.kind == "mos" else set())
        if (not isinstance(self.voltage_limits, tuple)
                or any(not isinstance(v, VoltageLimit) or v.positive_role not in limit_roles
                       or v.negative_role not in limit_roles for v in self.voltage_limits)):
            raise ValueError("Voltage limits require declared roles (or effective MOS body) and exact authority")

    @property
    def functional_type(self) -> str:
        if self.kind == "mos":
            return "vdmos" if self.family == "dmos" else {"n": "nmos", "p": "pmos"}.get(self.polarity, "mosfet")
        return self.polarity if self.kind == "bjt" else self.kind


@dataclass(frozen=True)
class TechnologyRegistry:
    name: str
    contracts: tuple[DeviceContract, ...]
    schema_version: int = 1

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version != 1 or not isinstance(self.name, str) or not self.name.strip() or not isinstance(self.contracts, tuple):
            raise ValueError("Technology registry requires schema 1 and an immutable named contract list")
        keys = [(c.identity, c.variant) for c in self.contracts]
        if len(set(keys)) != len(keys):
            raise ValueError("Duplicate technology identity/variant")
        # Named interfaces match by their complete set. Positional interfaces
        # with equal arity need an explicit variant selection, never a guess.
        named = [(c.identity, frozenset(c.pins)) for c in self.contracts]
        if len(set(named)) != len(named):
            raise ValueError("Ambiguous named interface variants")

    def external_subcircuits(self, variants: Mapping[str, str] | None = None) -> dict[str, tuple[str, ...]]:
        """Reuse canonical's existing external signature API, with exact variants."""
        variants = dict(variants or {})
        if set(variants) - {c.identity for c in self.contracts}:
            raise ValueError("Variant selection names an absent identity")
        result = {}
        for identity in dict.fromkeys(c.identity for c in self.contracts):
            found = [c for c in self.contracts if c.identity == identity
                     and (identity not in variants or c.variant == variants[identity])]
            if len(found) != 1:
                raise ValueError(f"Explicit interface variant required for {identity}")
            result[identity] = found[0].pins
        return result

    @property
    def sha256(self) -> str:
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class TechnologyIssue:
    device: str
    code: str
    detail: str


@dataclass(frozen=True)
class TechnologyBinding:
    device: str
    identity: str
    variant: str
    kind: str
    original_type: str
    functional_type: str
    terminals: tuple[TerminalBinding, ...]
    functional_connections: tuple[Connection, ...]
    provenance: str
    effective_body: str | None = None
    body_basis: str | None = None
    voltage_limits: tuple[VoltageLimit, ...] = ()

    @property
    def ancillary(self) -> tuple[TerminalBinding, ...]:
        return tuple(t for t in self.terminals if t.role in _ANCILLARY)


@dataclass(frozen=True)
class TechnologyResolution:
    literal_circuit: Circuit
    functional_circuit: Circuit
    registry: TechnologyRegistry
    bindings: tuple[TechnologyBinding, ...]
    issues: tuple[TechnologyIssue, ...]
    capability_profiles: tuple[DeviceCapabilityProfile, ...]
    literal_sha256: str
    functional_sha256: str
    registry_sha256: str

    def __post_init__(self):
        if (self.literal_sha256 != circuit_digest(self.literal_circuit)
                or self.functional_sha256 != circuit_digest(self.functional_circuit)
                or self.registry_sha256 != self.registry.sha256):
            raise ValueError("Technology resolution does not match its exact circuit/registry snapshots")
        original = tuple(d.name for d in self.literal_circuit.devices)
        if original != tuple(d.name for d in self.functional_circuit.devices):
            raise ValueError("Technology projection must preserve device occurrence identity and order")
        if len(set(original)) != len(original) or len({b.device for b in self.bindings}) != len(self.bindings):
            raise ValueError("Repeated device/binding occurrence")
        if (self.literal_circuit.name != self.functional_circuit.name
                or self.literal_circuit.pins != self.functional_circuit.pins
                or self.literal_circuit.parameter_defaults != self.functional_circuit.parameter_defaults):
            raise ValueError("Technology projection must preserve the circuit boundary")

    def to_dict(self) -> dict:
        return asdict(self)


def load_technology(path: str | Path) -> TechnologyRegistry:
    """Load data-only TOML; reject unknown fields rather than ignore misspellings."""
    data = tomllib.loads(Path(path).read_text())
    if set(data) != {"schema_version", "name", "devices"} or not isinstance(data["devices"], list):
        raise ValueError("Technology TOML requires schema_version, name and [[devices]]")
    required = {"identity", "variant", "kind", "pins", "roles", "provenance"}
    allowed = required | {"polarity", "family", "channel_behavior", "voltage_limits"}
    contracts = []
    for row in data["devices"]:
        if not isinstance(row, dict) or not required <= set(row) or not set(row) <= allowed:
            raise ValueError("Unknown or missing device contract fields")
        if not isinstance(row["pins"], list) or not isinstance(row["roles"], list):
            raise ValueError("Pins and roles must be ordered arrays")
        limits = row.get("voltage_limits", [])
        if (not isinstance(limits, list)
                or any(not isinstance(v, dict) or set(v) != {"positive_role", "negative_role", "minimum", "maximum", "basis"}
                       or not all(isinstance(x, str) for x in v.values()) for v in limits)):
            raise ValueError("Voltage limits require five string fields including minimum/maximum in volts")
        contracts.append(DeviceContract(**{**row, "pins": tuple(row["pins"]), "roles": tuple(row["roles"]),
                                          "voltage_limits": tuple(VoltageLimit(**v) for v in limits)}))
    return TechnologyRegistry(data["name"], tuple(contracts), data["schema_version"])


def _identities(device: Device) -> tuple[str, ...]:
    values = [p.value for p in device.parameters if p.name.casefold() in {"model", "source_type"}]
    if device.black_box is not None:
        values.append(device.black_box.cell)
    return tuple(values or (device.type,))


def _bind(device: Device, contract: DeviceContract) -> dict[str, str] | None:
    pins = {c.pin: c.net for c in device.connections}
    if (len(pins) != len(device.connections) or not all(isinstance(p, str) and p for p in pins)
            or not all(isinstance(n, str) and n for n in pins.values())):
        return None
    if device.black_box is not None and device.black_box.pin_basis == "positional":
        if set(pins) != {f"@{i + 1}" for i in range(len(contract.pins))}:
            return None
        return {p: pins[f"@{i + 1}"] for i, p in enumerate(contract.pins)}
    return pins if set(pins) == set(contract.pins) else None


def resolve_technology(circuit: Circuit, registry: TechnologyRegistry | str | Path, *,
                       variants: Mapping[str, str] | None = None) -> TechnologyResolution:
    """Project exact declared interfaces; unresolved occurrences stay literal.

    ``variants`` selects an exact variant per occurrence name when positional
    calls could otherwise match multiple signatures. It is interface knowledge,
    not an analog bias annotation. No source/model file is opened here.
    """
    registry = registry if isinstance(registry, TechnologyRegistry) else load_technology(registry)
    variants = dict(variants or {})
    if set(variants) - {d.name for d in circuit.devices}:
        raise ValueError("Variant selection names an absent occurrence")
    devices, bindings, issues, profiles = [], [], [], {}
    for device in circuit.devices:
        identities = _identities(device)
        selected = [c for c in registry.contracts if c.identity in identities]
        if not selected:
            devices.append(device)
            if device.name in variants:
                issues.append(TechnologyIssue(device.name, "unknown_identity", "No declared contract for explicit variant selection"))
            continue
        if len(set(identities)) != 1:
            devices.append(device)
            issues.append(TechnologyIssue(device.name, "conflicting_identities", "Model, source type and wrapper identity must agree"))
            continue
        identity_fields = [p.name.casefold() for p in device.parameters if p.name.casefold() in {"model", "source_type"}]
        if len(identity_fields) != len(set(identity_fields)):
            devices.append(device)
            issues.append(TechnologyIssue(device.name, "duplicate_identity_field", "Repeated model/source-type fields are ambiguous"))
            continue
        matches = [(c, _bind(device, c)) for c in selected if device.name not in variants or c.variant == variants[device.name]]
        matches = [(c, pins) for c, pins in matches if pins is not None]
        if len(matches) != 1:
            devices.append(device)
            issues.append(TechnologyIssue(device.name, "ambiguous_interface" if len(matches) > 1 else "interface_mismatch",
                "Exactly one complete declared signature must match; no terminal is shifted, invented or silently dropped"))
            continue
        contract, pins = matches[0]
        native_polarity = {"nmos": "n", "pmos": "p", "npn": "npn", "pnp": "pnp"}.get(device.type)
        native_kind = ({"nmos": "mos", "pmos": "mos", "mosfet": "mos", "vdmos": "mos",
                        "npn": "bjt", "pnp": "bjt", "bjt": "bjt"}.get(device.type)
                       or (device.type if device.type in _CORE else None))
        if (native_polarity is not None and native_polarity != contract.polarity
                or native_kind is not None and native_kind != contract.kind
                or device.type == "vdmos" and contract.family != "dmos"):
            devices.append(device)
            issues.append(TechnologyIssue(device.name, "canonical_type_conflict", "The declared contract contradicts an existing canonical device type"))
            continue
        if any(p.name.casefold() in _RESERVED for p in device.parameters):
            devices.append(device)
            issues.append(TechnologyIssue(device.name, "reserved_metadata_collision", "Technology metadata already exists; use the saved resolution"))
            continue
        physical = tuple(TerminalBinding(p, r, pins[p]) for p, r in zip(contract.pins, contract.roles))
        represented_roles = {t.role for t in physical}
        roles = {t.role: t.net for t in physical if sum(x.role == t.role for x in physical) == 1}
        role_map = dict(_CORE[contract.kind])
        if contract.kind == "mos":
            role_map.update({"pwell": "pw", "nwell": "nw"})
            if contract.family == "dmos":
                role_map.update({"thermal_junction": "tj", "thermal_case": "tc"})
        role_map = {role: pin for role, pin in role_map.items() if role in roles or role == "body"}
        connections = tuple(Connection(pin, roles[role]) for role, pin in role_map.items() if role in roles)
        stripped = sorted(represented_roles - set(role_map))
        parameters = list(device.parameters)
        if not any(p.name.casefold() in {"model", "source_type"} for p in parameters):
            parameters.append(Parameter("source_type", contract.identity))
        parameters.extend((Parameter("technology_contract", contract.identity + ":" + contract.variant),
                           Parameter("technology_family", contract.family or contract.kind)))
        if contract.kind == "mos":
            parameters.append(Parameter("technology_channel_behavior", contract.channel_behavior))
        if stripped:
            parameters.append(Parameter("technology_ancillary_roles", ",".join(stripped)))
        # Model identity is preserved in parameters and binding evidence. MOS
        # wrappers keep named opaque identity; passives enter the existing
        # primitive-role matchers only through this explicit projection.
        black_box = BlackBox(contract.identity, "named") if contract.kind == "mos" and device.black_box is not None else None
        projected = replace(device, type=contract.functional_type, connections=connections,
                            parameters=tuple(parameters), black_box=black_box)
        devices.append(projected)
        body = roles.get("body", roles.get("source")) if contract.kind == "mos" else None
        basis = ("explicit_terminal" if "body" in roles else "implicit_source_tie") if contract.kind == "mos" else None
        bindings.append(TechnologyBinding(device.name, contract.identity, contract.variant, contract.kind,
            device.type, projected.type, physical, connections, contract.provenance, body, basis, contract.voltage_limits))
        if contract.kind == "mos" and contract.polarity in {"n", "p"}:
            profile = DeviceCapabilityProfile(contract.identity + ":" + contract.variant, contract.identity,
                projected.type, contract.polarity, contract.family,
                tuple(TerminalRole(pin, role) for role, pin in role_map.items() if role in roles),
                contract.provenance, contract.channel_behavior,
                tuple(v for v in contract.voltage_limits if {v.positive_role, v.negative_role} <= set(role_map) | {"body"}))
            key = (profile.identity, profile.canonical_type, profile.terminals)
            previous = profiles.get(key)
            if previous is not None:
                if (previous.polarity, previous.family, previous.channel_behavior, previous.voltage_limits) != (profile.polarity, profile.family, profile.channel_behavior, profile.voltage_limits):
                    raise ValueError("Interface variants project conflicting channel authority onto the same functional signature")
                profile = replace(previous, provenance="; ".join(dict.fromkeys((previous.provenance, profile.provenance))))
            profiles[key] = profile
    functional = replace(circuit, devices=tuple(devices))
    return TechnologyResolution(circuit, functional, registry, tuple(bindings), tuple(issues), tuple(profiles.values()),
                                circuit_digest(circuit), circuit_digest(functional), registry.sha256)
