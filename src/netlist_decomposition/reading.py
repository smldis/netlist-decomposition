"""Inspection exports from saved evidence; never reparse or rerun recognition.

The canonical artifact is the complete structural handoff. Readable SPICE is
a derived reading view, with explicit maps, unsupported rows and assumptions.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import json
import re
from typing import Iterable, Literal, Mapping

from spice_canonical.canonical_netlist import (
    CanonicalNetlist, Device, ExtensionScope, ExtensionTable,
)
from spice_canonical.inspect import resolve_call
from netlist_decomposition.analysis import CircuitAnalysis, circuit_nets
from netlist_decomposition.logic import circuit_digest


READING_NAMESPACE = "private.netlist-decomposition"
READING_SCHEMA_VERSION = 1


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def annotate_analysis(analysis: CircuitAnalysis, *,
                      artifact: CanonicalNetlist | None = None) -> CanonicalNetlist:
    """Attach inspection findings to an identical root, preserving other schemas.

    This projection does not reconstruct a CircuitAnalysis. Keep its saved JSON
    for scoped logic, technology, power and other rich query evidence.
    """
    result = artifact if artifact is not None else CanonicalNetlist(analysis.circuit, ())
    result.extensions.validate(result)
    if result.top != analysis.circuit:
        raise ValueError("Analysis and artifact must have the same exact root snapshot")
    result = result.with_namespace(READING_NAMESPACE, READING_SCHEMA_VERSION)
    scope = ExtensionScope("root", analysis.circuit.name)

    def table(name, columns, rows):
        nonlocal result
        result = result.with_table(ExtensionTable(
            READING_NAMESPACE, name, tuple(columns), tuple(tuple(row) for row in rows), scope))

    table("basis", ("key", "value"), (
        ("circuit_sha256", analysis.circuit_sha256),
        ("analysis_schema_version", str(analysis.schema_version)),
        ("purpose", "inspection_projection; retain saved analysis for reconstruction"),
        ("provenance", _json(analysis.provenance)),
        ("vdd_nets", _json(analysis.vdd_nets)),
        ("vss_nets", _json(analysis.vss_nets)),
        ("source_evidence", analysis.source_evidence_json),
        ("producing_pass", "unrecorded; tagging level is not execution history"),
    ))
    tags = sorted(analysis.tags, key=lambda tag: tag.id)
    table("findings", ("id", "kind", "rule", "tagging_level"), (
        (t.id, t.kind, t.rule, "" if t.level is None else str(t.level)) for t in tags))
    table("members", ("finding", "device"), (
        (t.id, name) for t in tags for name in sorted(t.members)))
    table("roles", ("finding", "role", "devices_json"), (
        (t.id, role, _json(names)) for t in tags for role, names in t.roles))
    table("nets", ("finding", "role", "net"), (
        (t.id, role, net) for t in tags for role, net in t.nets))
    table("properties", ("finding", "key", "value"), (
        (t.id, key, value) for t in tags for key, value in t.properties))
    table("explanations", ("occurrence", "explanation_json"), (
        (str(i), _json(e.to_dict())) for i, e in enumerate(analysis.explanations)))
    table("measurements", ("occurrence", "measurement_json"), (
        (str(i), _json(m.to_dict())) for i, m in enumerate(analysis.measurements)))
    result = result.with_column(READING_NAMESPACE, "findings_json", table="DEVICE_TABLE",
        scope=scope, values={d.name: _json([t.id for t in tags if d.name in t.members])
                             for d in analysis.circuit.devices})
    return result


def _findings(artifact: CanonicalNetlist) -> dict:
    """Interpret only this producer's version 1, checking its persisted basis."""
    namespace = next((n for n in artifact.extensions.namespaces
                      if n.name == READING_NAMESPACE), None)
    if namespace is None or namespace.version != READING_SCHEMA_VERSION:
        return {}
    scope = ExtensionScope("root", artifact.top.name)
    schemas = {
        "basis": ("key", "value"), "findings": ("id", "kind", "rule", "tagging_level"),
        "members": ("finding", "device"), "roles": ("finding", "role", "devices_json"),
        "nets": ("finding", "role", "net"), "properties": ("finding", "key", "value"),
        "explanations": ("occurrence", "explanation_json"),
        "measurements": ("occurrence", "measurement_json"),
    }
    tables = {}
    for name, columns in schemas.items():
        table = artifact.extensions.table(READING_NAMESPACE, name, scope)
        if table is None or table.columns != columns:
            raise ValueError(f"Incomplete or malformed reading schema table: {name}")
        tables[name] = [dict(zip(columns, row, strict=True)) for row in table.rows]
    basis = dict((row["key"], row["value"]) for row in tables["basis"])
    if len(basis) != len(tables["basis"]):
        raise ValueError("Duplicate reading basis keys")
    if basis.get("circuit_sha256") != circuit_digest(artifact.top):
        raise ValueError("Persisted findings basis differs from the represented root snapshot")
    ids = [row["id"] for row in tables["findings"]]
    if len(ids) != len(set(ids)) or any(not name for name in ids):
        raise ValueError("Duplicate or empty reading finding IDs")
    devices, nets = {d.name for d in artifact.top.devices}, circuit_nets(artifact.top)
    for name in ("members", "roles", "nets", "properties"):
        for row in tables[name]:
            if row["finding"] not in ids:
                raise ValueError("Reading annotation refers to an absent finding")
            if name == "members" and row["device"] not in devices:
                raise ValueError("Reading annotation refers to an absent device")
            if name == "nets" and row["net"] not in nets:
                raise ValueError("Reading annotation refers to an absent net")
            if name == "roles":
                members = json.loads(row["devices_json"])
                if not isinstance(members, list) or any(n not in devices for n in members):
                    raise ValueError("Reading role refers to absent devices")
    for name, field in (("explanations", "explanation_json"), ("measurements", "measurement_json")):
        for row in tables[name]:
            row[field] = json.loads(row[field])
    return {"basis": basis, **{key: rows for key, rows in tables.items() if key != "basis"}}


@dataclass(frozen=True)
class ParameterBinding:
    name: str
    value: str
    basis: str


@dataclass(frozen=True)
class HumanGroup:
    label: str
    members: tuple[str, ...]
    basis: str


@dataclass(frozen=True)
class ReadingView:
    artifact: CanonicalNetlist
    spice: str
    manifest_json: str

    @property
    def manifest(self) -> dict:
        """Fresh caller-owned identity and evidence projection."""
        return json.loads(self.manifest_json)


_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_.$]*\Z")
_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?[A-Za-z]*\Z")
_SYMBOL = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_PRIMITIVES = {
    "resistor": ("R", ("p", "n"), "value"),
    "capacitor": ("C", ("p", "n"), "value"),
    "inductor": ("L", ("p", "n"), "value"),
    "vsource": ("V", ("p", "n"), "source"),
    "isource": ("I", ("p", "n"), "source"),
    "vcvs": ("E", ("p", "n", "cp", "cn"), "gain"),
    "vccs": ("G", ("p", "n", "cp", "cn"), "gain"),
    "nmos": ("M", ("d", "g", "s", "b"), "model"),
    "pmos": ("M", ("d", "g", "s", "b"), "model"),
    "mosfet": ("M", ("d", "g", "s", "b"), "model"),
    "diode": ("D", ("a", "k"), "model"),
    "jfet": ("J", ("d", "g", "s"), "model"),
}


def _call(device: Device, artifact: CanonicalNetlist):
    call = resolve_call(artifact, device)
    family = _PRIMITIVES.get(device.type.casefold())
    prefix = family[0] if family else "M" if device.type.casefold() == "vdmos" else ""
    local = device.name.rsplit("/", 1)[-1]
    # Expansion labels a native occurrence Xparent/R1. A missing target inferred
    # from the whole path is not cell authority: its native family and local
    # primitive prefix still agree. Explicit/implemented/ambiguous calls win.
    if call.status == "missing" and prefix and local.casefold().startswith(prefix.casefold()):
        call = resolve_call(artifact, replace(device, name=local))
    return call


def _spec(device: Device, artifact: CanonicalNetlist):
    call = _call(device, artifact)
    if call.status == "ambiguous":
        return None
    if call.status == "implemented":
        return "X", call.definition.pins, "cell"
    if call.status in {"opaque", "missing"}:
        # A cell call retains its physical, represented formal/positional order.
        # Functional type normalization must never convert it into a primitive.
        return "X", tuple(c.pin for c in device.connections), "cell"
    if device.type.casefold() == "vdmos":
        pins = tuple(c.pin.casefold() for c in device.connections)
        return "M", (("d", "g", "s", "tj", "tc") if len(pins) == 5
                     else ("d", "g", "s")), "model"
    return _PRIMITIVES.get(device.type.casefold())


def _safe(name: str) -> str:
    token = re.sub(r"[^A-Za-z0-9_.$]", "_", name.rsplit("/", 1)[-1])
    return token if _TOKEN.fullmatch(token) else "n_" + token


def _aliases(names: Iterable[str], supplied: Mapping[str, str], *, prefixes=None) -> dict[str, str]:
    names = sorted(set(names), key=lambda n: (n.casefold(), n))
    if not set(supplied) <= set(names):
        raise ValueError("Alias input refers to an absent occurrence/net")
    result, used = {}, set()

    def valid(original, value):
        if value != "0" and not _TOKEN.fullmatch(value):
            raise ValueError(f"Invalid reading alias: {value!r}")
        if prefixes and not value.casefold().startswith(prefixes[original].casefold()):
            raise ValueError(f"Device alias requires SPICE prefix {prefixes[original]}")
        if not prefixes and ((original == "0") != (value == "0")):
            raise ValueError("Ground identity 0 cannot be renamed or assigned to another net")
        if value.casefold() in used:
            raise ValueError("Reading aliases must be unique ignoring case")
        result[original] = value
        used.add(value.casefold())

    for original in names:
        if original in supplied:
            valid(original, supplied[original])
    # Reserve intact names first so a shortened hierarchical name cannot take one.
    ordered = sorted((n for n in names if n not in result), key=lambda n: (
        not (n == "0" or bool(_TOKEN.fullmatch(n))), n.casefold(), n))
    for original in ordered:
        value = "0" if original == "0" else _safe(original)
        if prefixes and not value.casefold().startswith(prefixes[original].casefold()):
            value = prefixes[original] + "_" + value
        base, suffix = value, 2
        while value.casefold() in used:
            value = f"{base}_{suffix}"
            suffix += 1
        valid(original, value)
    return {name: result[name] for name in names}


def _net_aliases(circuit, supplied):
    # Canonical net identity is case insensitive; preserved spellings are labels.
    # Aliasing each spelling independently would split one represented net.
    representatives = {}
    spellings = (*circuit.pins, *(c.net for d in circuit.devices for c in d.connections))
    for name in spellings:
        representatives.setdefault(name.casefold(), name)
    requested = {}
    for name, alias in supplied.items():
        if name.casefold() not in representatives:
            raise ValueError("Alias input refers to an absent net")
        representative = representatives[name.casefold()]
        if representative in requested and requested[representative] != alias:
            raise ValueError("Conflicting aliases for spellings of the same canonical net")
        requested[representative] = alias
    aliases = _aliases(representatives.values(), requested)
    return {name: aliases[representatives[name.casefold()]] for name in sorted(set(spellings))}


def _symbol(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and ((value[0], value[-1]) in (("{", "}"), ("'", "'"))):
        value = value[1:-1].strip()
    return value.casefold() if _SYMBOL.fullmatch(value) else ""


def _bindings(bindings: Iterable[ParameterBinding]):
    declared = {}
    for binding in bindings:
        if (not _SYMBOL.fullmatch(binding.name) or not binding.basis.strip()
                or binding.name.casefold() in declared):
            raise ValueError("Bindings need unique symbol names and an explicit basis")
        declared[binding.name.casefold()] = binding
    resolved = {}

    def resolve(name, path=()):
        if name in path:
            raise ValueError("Cyclic explicit parameter bindings")
        if name not in declared:
            raise ValueError(f"Unbound reference in explicit bindings: {name}")
        if name not in resolved:
            raw = declared[name].value.strip()
            if _NUMBER.fullmatch(raw):
                resolved[name] = raw
            elif reference := _symbol(raw):
                resolved[name] = resolve(reference, (*path, name))
            else:
                raise ValueError("Bindings accept numeric literals or direct symbol references; no expression evaluation")
        return resolved[name]

    for name in declared:
        resolve(name)
    return declared, resolved


def _value(raw, resolved):
    symbol = _symbol(raw)
    if symbol:
        return (resolved[symbol], (symbol,), False) if symbol in resolved else (raw, (), True)
    used = []

    def substitute(match):
        symbol = _symbol(match.group())
        if symbol in resolved:
            used.append(symbol)
            return resolved[symbol]
        return match.group()

    value = re.sub(r"\{[^{}]*\}|'[^']*'", substitute, raw)
    return value, tuple(used), bool(re.search(r"\{|\}|'", value))


def _serialize(device, alias, nets, resolved, artifact):
    spec = _spec(device, artifact)
    parameters = [{"name": p.name, "raw": p.value, "rendered": p.value,
                   "bindings": [], "unresolved": False} for p in device.parameters]
    if spec is None:
        return "", parameters, f"Unsupported family {device.type}"
    prefix, pins, tail = spec
    pins = tuple(pin.casefold() for pin in pins)
    connections = {c.pin.casefold(): c.net for c in device.connections}
    if len(connections) != len(device.connections) or set(connections) != set(pins):
        return "", parameters, "Incomplete, extra or duplicate terminals"
    call = _call(device, artifact)
    if not connections and call.status in {"opaque", "missing"}:
        return "", parameters, "Opaque cell has no represented terminal interface"
    # Named cell formals may use mixed case; retain their original represented order.
    values = {}
    for p in parameters:
        name = p["name"].casefold()
        if name in values:
            return "", parameters, "Duplicate parameter names"
        if name not in {"model", "source_type", "raw"}:
            p["rendered"], used, p["unresolved"] = _value(p["raw"], resolved)
            p["bindings"] = list(used)
        values[name] = p["rendered"]
    if tail == "cell":
        target = call.target
        if not _TOKEN.fullmatch(target):
            return "", parameters, "Cell identity cannot be represented as one SPICE token"
        words = [target]
    elif tail == "source":
        if "source" in values and ("dc" in values or "ac" in values):
            return "", parameters, "Ambiguous raw source body and DC/AC clauses"
        words = ([values["source"]] if "source" in values else
                 [item for name in ("dc", "ac") if name in values for item in (name.upper(), values[name])])
        if not words:
            return "", parameters, "Missing source body"
    else:
        if tail not in values or not values[tail]:
            return "", parameters, f"Missing {tail}"
        if tail == "model" and not _TOKEN.fullmatch(values[tail]):
            return "", parameters, "Model identity cannot be represented as one SPICE token"
        words = [values[tail]]
    consumed = {"source_type", tail}
    if tail == "source":
        consumed |= {"dc", "ac"}
    if "arguments" in values:
        words.append(values["arguments"])
        consumed.add("arguments")
    for p in parameters:
        if p["name"].casefold() not in consumed:
            if not _TOKEN.fullmatch(p["name"]):
                return "", parameters, "Parameter name cannot be represented as one SPICE token"
            words.append(f"{p['name']}={p['rendered']}")
    if (device.type.casefold() == "vdmos" and len(pins) == 5
            and "thermal" not in values.get("arguments", "").casefold().split()):
        return "", parameters, "Five-terminal VDMOS lacks its thermal flag"
    if any(not w or any(ord(c) < 32 or ord(c) == 127 or
                       (c.isspace() and c != " ") for c in w) for w in words):
        return "", parameters, "Empty or multiline parameter cannot be serialized"
    return " ".join((alias, *(nets[connections[p]] for p in pins), *words)), parameters, ""


def render_reading(source: CircuitAnalysis | CanonicalNetlist, *,
                   detail: Literal["full", "compact"] = "full",
                   net_aliases: Mapping[str, str] | None = None,
                   device_aliases: Mapping[str, str] | None = None,
                   bindings: Iterable[ParameterBinding] = (),
                   groups: Iterable[HumanGroup] = ()) -> ReadingView:
    """Produce canonical findings, readable SPICE and a reversible manifest.

    Every root occurrence appears once, including explicit comments for unsupported
    devices. Unknown schemas are preserved without interpretation. No default is
    silently bound, no simulator directives/model bodies are reconstructed.
    """
    if detail not in {"full", "compact"}:
        raise ValueError("Reading detail must be full or compact")
    artifact = annotate_analysis(source) if isinstance(source, CircuitAnalysis) else source
    artifact.extensions.validate(artifact)
    findings = _findings(artifact)
    circuit = artifact.top
    devices = sorted(circuit.devices, key=lambda d: (d.name.casefold(), d.name))
    names = {d.name for d in devices}
    if len({name.casefold() for name in names}) != len(devices):
        raise ValueError("Reading requires unique occurrence identities")
    groups = tuple(groups)
    labels = [g.label for g in groups]
    if len(labels) != len(set(labels)):
        raise ValueError("Human group labels must be unique")
    for group in groups:
        if (not group.label.strip() or not group.basis.strip() or not group.members
                or not set(group.members) <= names or len(set(group.members)) != len(group.members)):
            raise ValueError("Human groups need unique represented members and an explicit basis")
    declared, resolved = _bindings(bindings)
    nets = _net_aliases(circuit, net_aliases or {})
    aliases = _aliases(names, device_aliases or {}, prefixes={
        d.name: (_spec(d, artifact)[0] if _spec(d, artifact) else "X") for d in devices})
    group_rows = [{"label": g.label, "members": list(g.members), "basis": g.basis,
                   "provenance": "human_supplied; not pipeline recognition"} for g in groups]
    membership = {name: [row["finding"] for row in findings.get("members", ())
                         if row["device"] == name] for name in names}
    lines = ["* Reading view; original simulator deck remains authoritative.",
             "* Model/library bodies, simulator directives and execution context are omitted.",
             "* Cell terminal order is represented order; unavailable definitions remain opaque.",
             "* No recognition or parameter-expression evaluation performed.",
             "* circuit_sha256=" + circuit_digest(circuit),
             "* net aliases " + _json(nets)]
    opaque = [{"name": n.name, "version": n.version} for n in artifact.extensions.namespaces
              if n.name != READING_NAMESPACE or n.version != READING_SCHEMA_VERSION]
    if opaque:
        lines.append("* Preserved uninterpreted namespaces " + _json(opaque))
    if findings:
        lines.append("* Findings overlap; measurement options retain unresolved prerequisites in canonical tables and manifest.")
    for group in group_rows:
        lines.append("* Human grouping " + _json(group))
    for binding in declared.values():
        lines.append("* Explicit binding " + _json({"name": binding.name, "raw": binding.value,
            "value": resolved[binding.name.casefold()], "basis": binding.basis}))
    if detail == "full":
        for name, data in findings.items():
            if name == "basis":
                lines.append("* basis " + _json({k: v for k, v in data.items() if k != "source_evidence"}))
            else:
                for row in data:
                    lines.append("* " + name + " " + _json(row))
    header_name = _safe(circuit.name)
    lines.append(".subckt " + " ".join((header_name, *(nets[p] for p in circuit.pins))))
    if circuit.parameter_defaults:
        lines.append("* Unbound represented defaults " + _json([
            {"name": p.name, "raw": p.value} for p in circuit.parameter_defaults]))
    occurrences = []
    for device in devices:
        line, parameters, issue = _serialize(device, aliases[device.name], nets, resolved, artifact)
        call = _call(device, artifact)
        row = {"original": device.name, "alias": aliases[device.name], "type": device.type,
               "terminals": [{"pin": c.pin, "net": c.net, "alias": nets[c.net]}
                             for c in device.connections],
               "black_box": None if device.black_box is None else {
                   "cell": device.black_box.cell, "pin_basis": device.black_box.pin_basis},
               "call": {"status": call.status, "target": call.target},
               "parameters": parameters, "findings": membership[device.name],
               "human_groups": [g.label for g in groups if device.name in g.members],
               "serialization_issue": issue, "line": line}
        occurrences.append(row)
        lines.append("* occurrence " + _json({key: row[key] for key in
                    ("original", "alias", "findings", "human_groups")}))
        for p in parameters:
            if p["raw"] != p["rendered"] or p["unresolved"]:
                lines.append("* parameter " + _json(p))
        lines.append(line if not issue else "* UNSERIALIZED " + _json(row))
    lines.append(".ends " + header_name)
    manifest = {"schema_version": 1, "purpose": "inspection; not simulator qualification",
                "circuit_sha256": circuit_digest(circuit), "circuit": circuit.name,
                "circuit_alias": header_name, "ports": list(circuit.pins),
                "defaults": [{"name": p.name, "raw": p.value} for p in circuit.parameter_defaults],
                "detail": detail, "net_aliases": nets, "device_aliases": aliases,
                "occurrences": occurrences, "findings": findings, "human_groups": group_rows,
                "bindings": [{"name": b.name, "raw": b.value, "resolved": resolved[n],
                              "basis": b.basis} for n, b in declared.items()],
                "uninterpreted_namespaces": opaque,
                "serialized_all_root_devices": all(not row["serialization_issue"] for row in occurrences),
                "omissions": ["model/library bodies", "simulator directives and execution context",
                              "subcircuit definition bodies in the SPICE reading view",
                              "rich analysis query evidence outside this inspection schema"]}
    return ReadingView(artifact, "\n".join(lines) + "\n", _json(manifest))
