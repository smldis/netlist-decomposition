"""Canonical reader inputs from saved decomposition tags and known occurrences.

This adapter preserves the source hierarchy. It neither guesses hierarchy from
names nor reruns recognition. Reader findings belong to the consuming LLM.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass, replace
import hashlib
import json
import re
from typing import Literal, Mapping
from urllib.parse import quote

from spice_canonical.canonical_netlist import (
    CanonicalNetlist, Connection, ExtensionScope, ExtensionTable,
)
from spice_canonical.inspect import definition, expand, net_incidence
from spice_canonical.extensions import core_digest
from .analysis import CircuitAnalysis
from .power_domains import _number, _source_values


NDECOMP_NAMESPACE = "private.ndecomp"
NDECOMP_SCHEMA_VERSION = 1
_TAG_COLUMNS = ("ref", "id", "kind", "rule", "tagging_level", "members_json",
                "roles_json", "nets_json", "properties_json")
_PROTECTED = frozenset({"model", "source_type", "l", "w", "m", "mult", "nf",
                        "value", "source", "gain", "control"})


def _json(value):
    def encode(item):
        if isinstance(item, frozenset):
            return sorted(item)
        raise TypeError(f"Unsupported reading evidence value: {type(item).__name__}")
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), default=encode)


def _hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _core_hash(artifact):
    # Hash the represented snapshot, independently of file spelling/layout.
    return core_digest(artifact)


def _legacy_core_hash(artifact):
    """Frozen v1 text-hash compatibility; never used to emit a file.

    The historical canonical helpers retain their old escaping and table
    spelling for annotation-host compatibility. Keep this isolated from the
    current writer: calling render() here would invalidate pre-format evidence.
    """
    from spice_canonical.canonical_netlist import (
        _cell, _render_defaults, _render_assignments, _render_circuit_tables,
    )
    sections = []
    top = artifact.top
    if (top.devices or top.name != "TOP" or top.pins or top.parameter_defaults
            or top.parameter_assignments):
        sections.append(
            f"TOP_LEVEL {_cell(top.name)}\n"
            + ("pin\n" + "\n".join(map(_cell, top.pins)) + "\n" if top.pins else "")
            + "\n" + _render_defaults(top) + _render_assignments(top) + _render_circuit_tables(top))
    for circuit in artifact.subcircuits:
        sections.append("\n".join([f"SUBCKT {_cell(circuit.name)}", "pin", *map(_cell, circuit.pins)])
            + "\n\n" + _render_defaults(circuit) + _render_assignments(circuit)
            + _render_circuit_tables(circuit))
    if artifact.diagnostics:
        sections.append("\n".join([
            "DIAGNOSTICS", "source | line | message",
            *(" | ".join((_cell(str(d.source)) if d.source is not None else "",
                          str(d.line), _cell(d.message))) for d in artifact.diagnostics),
        ]))
    return _hash("\n\n".join(sections) + ("\n" if sections else ""))


def _evidence_hash(artifact):
    return _hash(_json([(t.name, t.columns, t.rows) for t in artifact.extensions.tables
                       if t.namespace == NDECOMP_NAMESPACE and t.name != "basis"]))


def _path(parts):
    return "/".join(quote(p, safe="") for p in parts)


@dataclass(frozen=True)
class CanonicalReading:
    artifact: CanonicalNetlist
    manifest_json: str

    @property
    def manifest(self) -> dict:
        return json.loads(self.manifest_json)


@dataclass(frozen=True)
class _Host:
    scope: ExtensionScope
    name: str
    occurrence: str


def _correspondence(artifact, selected_scope, *, max_objects=100000):
    """Use canonical's actual call bindings; encoded names are outputs only."""
    root = (artifact.top if artifact.top.name.casefold() == selected_scope.casefold()
            else definition(artifact, selected_scope))
    scopes = {(): root}
    view = expand(artifact, root, max_objects=max_objects)
    if view.truncated:
        raise ValueError("Canonical reading occurrence expansion is incomplete")
    device_hosts, net_hosts, scope_occurrences, leaves = {}, defaultdict(set), defaultdict(set), []

    def scope_for(circuit):
        return ExtensionScope("root" if circuit is artifact.top else "definition", circuit.name)

    def host_net(circuit, local, prefix, resolved):
        # Canonical incidence owns first-seen spelling, including case variants.
        spelling = next(n.name for n in net_incidence(circuit)
                        if n.name.casefold() == local.casefold())
        net_hosts[resolved].add(_Host(scope_for(circuit), spelling, _path(prefix)))

    scope_occurrences[scope_for(root)].add("")
    for pin in root.pins:
        host_net(root, pin, (), _path((pin.casefold(),)))
    for occurrence in view.occurrences:
        prefix = occurrence.path[:-1]
        owner = scopes[prefix]
        scope_occurrences[scope_for(owner)].add(_path(prefix))
        for original, (pin, key) in zip(occurrence.device.connections,
                                       occurrence.connections, strict=True):
            if original.pin != pin:
                raise ValueError("Occurrence terminal order differs from source")
            host_net(owner, original.net, prefix, _path((*key[0], key[1])))
        if occurrence.status == "expanded":
            scopes[occurrence.path] = occurrence.definition
            scope_occurrences[scope_for(occurrence.definition)].add(_path(occurrence.path))
            for pin, key in occurrence.connections:
                host_net(occurrence.definition, pin, occurrence.path, _path((*key[0], key[1])))
            continue
        name = _path(occurrence.path)
        if name in device_hosts:
            raise ValueError("Duplicate expanded device identity")
        device_hosts[name] = _Host(scope_for(owner), occurrence.device.name, _path(prefix))
        leaves.append(replace(occurrence.device, name=name, connections=tuple(
            Connection(pin, _path((*key[0], key[1]))) for pin, key in occurrence.connections)))
    return root, tuple(leaves), device_hosts, net_hosts, scope_occurrences


def _inline_values(records, device_hosts, net_hosts, scope_occurrences, device_nets):
    devices, nets = defaultdict(set), defaultdict(set)

    def add(target, host, reference, role=""):
        # A definition reused by several calls cannot acquire an unconditional
        # instance-specific role. Explicit @paths qualify those references.
        suffix = ("@" + (host.occurrence or ".")
                  if len(scope_occurrences[host.scope]) > 1 else "")
        token = reference + ("." + quote(role, safe="_") if role else "") + suffix
        target[(host.scope, host.name)].add(token)

    for record in records:
        roles = defaultdict(set)
        for role, members in record["roles"]:
            for member in members:
                roles[member].add(role)
        for member in set(record["members"]) | set(roles):
            for role in sorted(roles[member]) or ("",):
                add(devices, device_hosts[member], record["ref"], role)
        for role, net in record["nets"]:
            witnesses = {device_hosts[m].occurrence for m in set(record["members"]) | set(roles)
                         if net in device_nets[m]}
            for host in net_hosts.get(net, ()):
                # A shared rail can occur in hundreds of sibling instances.
                # Place a tag's net role only in its witnessing branch and
                # ancestors, never on every sibling sharing that potential.
                if any(not host.occurrence or prefix == host.occurrence
                       or prefix.startswith(host.occurrence + "/") for prefix in witnesses):
                    add(nets, host, record["ref"], role)
    return {k: "; ".join(sorted(v)) for k, v in devices.items()}, {
        k: "; ".join(sorted(v)) for k, v in nets.items()}


def _filter_parameters(artifact, policy):
    """Exact-cell reader projection with audited raw-field omission.

    Symbolic omission requires explicit opt-in; expressions are never evaluated.
    Dependencies of retained fields protect names to a fixed point. Unit nf may
    be omitted conditionally, while non-unit or unresolved nf remains protected.
    """
    if not isinstance(policy, dict) or set(policy) - {
        "namespace", "schema_version", "id", "purpose", "default_action", "cell_match",
        "parameter_match", "protected_parameters", "rules", "guards", "catalog_refs",
    }:
        raise ValueError("Unknown parameter-filter policy fields")
    required = {"namespace": NDECOMP_NAMESPACE, "schema_version": 1,
                "purpose": "structural_reading_only", "default_action": "keep",
                "cell_match": "case_insensitive_exact_black_box_identity",
                "parameter_match": "case_insensitive"}
    if (any(policy.get(k) != v for k, v in required.items())
            or type(policy.get("schema_version")) is not int
            or not isinstance(policy.get("id"), str) or not policy["id"]):
        raise ValueError("Unsupported parameter-filter policy contract")
    guards = policy.get("guards", {})
    expected_guards = {
        "preserve_all_connections_and_interfaces": True,
        "preserve_model_and_cell_identity": True,
        "keep_unknown_cells_and_parameters": True,
        "retain_referenced_parameters": True,
        "ambiguous_dependency_or_duplicate_names": "keep_entire_occurrence",
        "apply_after_recognition": "annotations_must_be_reauthored_with_source_and_projection_basis",
        "original_artifact": "retain_outside_subject_prompt",
    }
    if guards != expected_guards:
        raise ValueError("Unsupported parameter-filter guards")
    def strings(values):
        if not isinstance(values, (list, tuple)) or any(not isinstance(s, str) or not s for s in values):
            raise ValueError("Parameter-filter names must be nonempty strings in an array")
        return values

    protected = _PROTECTED | {s.casefold() for s in strings(policy.get("protected_parameters", ()))}
    rules = {}
    policy_rules = policy.get("rules", ())
    if not isinstance(policy_rules, (list, tuple)):
        raise ValueError("Parameter-filter rules must be an array")
    rule_ids = set()
    for rule in policy_rules:
        if (not isinstance(rule, dict)
                or not {"id", "cells", "omit_parameters"} <= set(rule)
                or set(rule) - {"id", "cells", "omit_parameters", "omit_symbolic_values", "omit_if_numeric"}
                or not isinstance(rule["id"], str) or not rule["id"] or rule["id"] in rule_ids):
            raise ValueError("Malformed parameter-filter rule")
        rule_ids.add(rule["id"])
        omit = {s.casefold() for s in strings(rule["omit_parameters"])}
        if omit & protected:
            raise ValueError("Parameter filter attempts to omit protected authority")
        symbolic = rule.get("omit_symbolic_values", False)
        conditions = rule.get("omit_if_numeric", {})
        if type(symbolic) is not bool or not isinstance(conditions, dict):
            raise ValueError("Malformed conditional/symbolic parameter omission")
        conditional = {}
        for name, value in conditions.items():
            if (not isinstance(name, str) or not name or not isinstance(value, str)
                    or _number(value) is None or name.casefold() in conditional
                    or name.casefold() in omit):
                raise ValueError("Conditional omission requires unique names and literal numeric strings")
            key = name.casefold()
            # nf=1 is an explicit reader-only exception, not permission to
            # discard finger count generally or override caller protection.
            explicit_protection = {s.casefold() for s in policy.get("protected_parameters", ())}
            if key in protected and not (key == "nf" and _number(value) == 1
                                         and key not in explicit_protection):
                raise ValueError("Parameter filter attempts to omit protected authority")
            conditional[key] = _number(value)
        for cell in strings(rule["cells"]):
            if cell.casefold() in rules:
                raise ValueError("Overlapping parameter-filter cells")
            rules[cell.casefold()] = (rule["id"], omit, conditional, symbolic)
    circuits = (artifact.top, *artifact.subcircuits)
    omissions, retained = [], []
    candidates = {}
    for ci, circuit in enumerate(circuits):
        for di, device in enumerate(circuit.devices):
            params = device.parameters
            names = [p.name.casefold() for p in params]
            cell = device.black_box.cell.casefold() if device.black_box else None
            rule = rules.get(cell)
            if not rule:
                continue
            sources = {p.value.casefold() for p in params if p.name.casefold() == "source_type"}
            ambiguous = (len(names) != len(set(names)) or bool(sources - {cell})
                         or (not rule[3] and any(_number(p.value) is None for p in params
                             if p.name.casefold() not in {"model", "source_type"})))
            if ambiguous:
                retained.append({"scope": circuit.name, "device": device.name,
                                 "reason": "symbolic_or_ambiguous_parameters; kept entire occurrence"})
                continue
            for pi, field in enumerate(params):
                key = field.name.casefold()
                if key in rule[1] or (key in rule[2] and _number(field.value) == rule[2][key]):
                    candidates[(ci, di, pi)] = field

    # References among fields removed together need not retain those fields.
    # Restoring one dependent field can expose another dependency, hence repeat.
    while candidates:
        referenced = set()
        for ci, circuit in enumerate(circuits):
            fields = (*circuit.parameter_defaults, *circuit.parameter_assignments,
                      *(p for di, d in enumerate(circuit.devices) for pi, p in enumerate(d.parameters)
                        if (ci, di, pi) not in candidates
                        and p.name.casefold() not in {"model", "source_type"}))
            for field in fields:
                if _number(field.value) is None:
                    referenced.update(s.casefold() for s in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", field.value))
        blocked = [key for key, field in candidates.items() if field.name.casefold() in referenced]
        if not blocked:
            break
        for key in blocked:
            del candidates[key]

    def filtered(ci, circuit):
        devices = []
        for di, device in enumerate(circuit.devices):
            params = device.parameters
            cell = device.black_box.cell.casefold() if device.black_box else None
            rule = rules.get(cell)
            if rule:
                removed = tuple(p for pi, p in enumerate(params) if (ci, di, pi) in candidates)
                if removed:
                    omissions.append({"scope": circuit.name, "device": device.name, "rule": rule[0],
                                      "parameters": [asdict(p) for p in removed]})
                    params = tuple(p for pi, p in enumerate(params) if (ci, di, pi) not in candidates)
            devices.append(replace(device, parameters=params))
        return replace(circuit, devices=tuple(devices))

    projected = tuple(filtered(ci, c) for ci, c in enumerate(circuits))
    if omissions and artifact.extensions:
        raise ValueError("Parameter filtering needs an explicitly core-only source; foreign annotations cannot be reauthored")
    result = replace(artifact, top=projected[0], subcircuits=projected[1:])
    return result, omissions, retained


def _ideal_resistance(device):
    if (device.type != "resistor" or device.black_box is not None
            or len(device.connections) != 2 or {c.pin for c in device.connections} != {"p", "n"}):
        return None
    fields = {p.name.casefold(): p.value for p in device.parameters}
    if (len(fields) != len(device.parameters) or set(fields) - {"value", "m"}
            or _number(fields.get("m", "1")) != 1):
        return None
    return _number(fields.get("value", ""))


def _supplements(analysis, references, *, deductions=False):
    """Optional information intervention, separate from tag layout."""
    from .stage_graph import build_stage_graph
    devices = {d.name: d for d in analysis.circuit.devices}
    constraints, links, graph_status = [], [], []
    for device in analysis.circuit.devices:
        terminals = {c.pin: c.net for c in device.connections}
        if len(device.connections) != 2 or set(terminals) != {"p", "n"}:
            continue
        if _ideal_resistance(device) == 0:
            constraints.append({"kind": "zero_resistance_voltage_equality", "device": device.name,
                                "terminals": terminals, "modes": ["dc", "ac"],
                                "condition": "ideal primitive R=0 law; simulator acceptance is unverified"})
        values = _source_values(device)
        if values:
            modes = [m for m, v in (("dc", values[0]), ("ac", values[1])) if v == 0]
            if modes:
                constraints.append({"kind": "zero_source_voltage_equality", "device": device.name,
                                    "terminals": terminals, "modes": modes,
                                    "condition": "represented independent source law in stated analysis mode"})
    for mode in ("dc", "ac"):
        graph = build_stage_graph(analysis, analysis_mode=mode)
        nodes = {n.id: n for n in graph.nodes}
        for edge in graph.edges:
            record = asdict(edge)
            record.update(source=references[edge.source], target=references[edge.target], mode=mode)
            record["source_terminals"] = sorted({f"{name}.{c.pin}" for name in nodes[edge.source].members
                                                   for c in devices[name].connections if c.net == edge.output_net})
            record["target_terminals"] = sorted({f"{name}.{c.pin}" for name in nodes[edge.target].members
                                                   for c in devices[name].connections if c.net == edge.input_net})
            record["claim"] = "output-to-input/control attachment; transfer sign and operation unresolved"
            links.append(record)
        graph_status.append({"mode": mode, "truncated": graph.truncated,
                             "issues": [asdict(i) for i in graph.issues],
                             "max_passive_hops": graph.max_passive_hops, "max_edges": graph.max_edges,
                             "assumptions": graph.assumptions})
    ratios = []
    if deductions:
        for tag in analysis.tags:
            if tag.kind != "resistive_divider_candidate":
                continue
            roles, nets = dict(tag.roles), dict(tag.nets)
            upper, lower = roles.get("upper_resistor", ()), roles.get("lower_resistor", ())
            if len(upper) != 1 or len(lower) != 1 or set(nets) != {"input", "tap", "return"}:
                continue
            up, down = devices[upper[0]], devices[lower[0]]
            ru, rl = _ideal_resistance(up), _ideal_resistance(down)
            if (ru is None or rl is None or ru <= 0 or rl <= 0
                    or {c.net for c in up.connections} != {nets["input"], nets["tap"]}
                    or {c.net for c in down.connections} != {nets["tap"], nets["return"]}):
                continue
            ratio = rl / (ru + rl)
            ratios.append({"tag": references[tag.id], "kind": "conditional_unloaded_divider_ratio",
                           "nets": nets, "witnesses": [upper[0], lower[0]], "ratio": str(ratio),
                           "equation": "V(tap)-V(return)=ratio*(V(input)-V(return))",
                           "conditions": ["ideal positive linear resistor values as supplied",
                                          "zero external current at tap; not established by topology"],
                           "unresolved": "actual loading, regulation and setpoint; no parameter-expression evaluation"})
    return {"interface_links": links, "voltage_constraints": constraints,
            "stage_graph_status": graph_status, "conditional_deductions": ratios,
            "bias_boundaries": ([asdict(b) for b in analysis.bias_network.boundaries]
                                if analysis.bias_network is not None else None),
            "local_amplification_tag_count": sum(t.kind in {"amplification_stage", "amplification_stage_candidate"}
                                                  for t in analysis.tags),
            "stage_count_basis": "local overlapping recognizer tags; physical grouping and serial depth unestablished"}


def render_canonical_reading(analysis: CircuitAnalysis, *, artifact: CanonicalNetlist | None = None,
                             selected_scope: str | None = None,
                             layout: Literal["inline", "separate", "core"] = "inline",
                             parameter_filter: Mapping | None = None,
                             include_relations: bool = False,
                             include_deductions: bool = False) -> CanonicalReading:
    """Preserve hierarchical core and project saved tags into generic namespace.

    Inline and separate share every tag/evidence record. Optional parameter
    omission and relations/deductions are declared information interventions.
    Without an artifact the saved flat snapshot is explicitly the source.
    """
    if layout not in {"inline", "separate", "core"}:
        raise ValueError("Canonical reading layout must be inline, separate or core")
    if layout == "core" and (parameter_filter or include_relations or include_deductions):
        raise ValueError("Core baseline cannot silently include information interventions")
    original = artifact if artifact is not None else CanonicalNetlist(analysis.circuit, ())
    original.extensions.validate(original)
    if any(n.name == NDECOMP_NAMESPACE for n in original.extensions.namespaces):
        raise ValueError("Source already has ndecomp annotations; remove them explicitly before reauthoring")
    selected_scope = selected_scope or analysis.circuit.name
    if artifact is None:
        # Saved flat occurrence names may contain literal '/': do not expand or
        # encode these a second time, and do not infer their original hierarchy.
        root, leaves = original.top, original.top.devices
        scope = ExtensionScope("root", root.name)
        hosts = {d.name: _Host(scope, d.name, "") for d in leaves}
        net_hosts = {n.name: {_Host(scope, n.name, "")} for n in net_incidence(root)}
        occurrences = {scope: {""}}
        identity_basis = "saved flat snapshot; hierarchy not reconstructed"
    else:
        root, leaves, hosts, net_hosts, occurrences = _correspondence(original, selected_scope)
        identity_basis = "canonical expansion with actual call bindings; hierarchical source retained"
    if (leaves != analysis.circuit.devices
            or tuple(p.casefold() for p in root.pins) != tuple(p.casefold() for p in analysis.circuit.pins)
            or root.parameter_defaults != analysis.circuit.parameter_defaults
            or root.parameter_assignments != analysis.circuit.parameter_assignments):
        raise ValueError("Saved analysis differs from the selected canonical occurrence snapshot")
    records = []
    for i, tag in enumerate(sorted(analysis.tags, key=lambda t: t.id), 1):
        reference = f"t{i}" + ("?" if "candidate" in tag.kind else "")
        records.append({"ref": reference, "id": tag.id, "kind": tag.kind, "rule": tag.rule,
                        "tagging_level": "" if tag.level is None else str(tag.level),
                        "members": sorted(tag.members), "roles": tag.roles,
                        "nets": tag.nets, "properties": tag.properties})
    if any(member not in hosts for r in records for _, members in r["roles"] for member in members):
        raise ValueError("Decomposition role has no source occurrence anchor")
    source_hash = _core_hash(original)
    result, omissions, retained = original, [], []
    if parameter_filter is not None:
        result, omissions, retained = _filter_parameters(original, dict(parameter_filter))
    projected_hash = _core_hash(result)
    tag_hash = _hash(_json(records))
    manifest = {"schema": "canonical-reader-input/v1", "layout": layout,
                "core_hash_scheme": "canonical-snapshot/v1",
                "source_core_sha256": source_hash, "projected_core_sha256": projected_hash,
                "analysis_circuit_sha256": analysis.circuit_sha256, "tags_sha256": tag_hash,
                "selected_scope": selected_scope, "identity_basis": identity_basis,
                "tag_count": len(records), "parameter_omissions": omissions,
                "parameter_filter_retained": retained,
                "occurrence_anchors": [{"device": name, "source_scope": h.scope.name,
                                        "source_device": h.name, "instance_path": h.occurrence}
                                       for name, h in hosts.items()],
                "hierarchy_choice": "open design question; source hierarchy retained for this implementation"}
    if layout == "core":
        return CanonicalReading(result, _json(manifest))
    result = result.with_namespace(NDECOMP_NAMESPACE, NDECOMP_SCHEMA_VERSION)

    def table(name, columns, rows):
        nonlocal result
        result = result.with_table(ExtensionTable(NDECOMP_NAMESPACE, name, tuple(columns),
                                   tuple(tuple(row) for row in rows)))

    basis = {k: str(manifest[k]) for k in ("core_hash_scheme", "source_core_sha256", "projected_core_sha256",
             "analysis_circuit_sha256", "tags_sha256", "selected_scope", "identity_basis", "layout")}
    basis.update(vdd_nets=_json(analysis.vdd_nets), vss_nets=_json(analysis.vss_nets),
                 provenance=_json(analysis.provenance), source_evidence=analysis.source_evidence_json,
                 terminology="decomposition tags: algorithmic output; reader findings: consuming LLM output",
                 references="tN? marks candidate tag, not uncertain wiring; @path limits a role to an instance of a reused definition",
                 correctness="non-candidate tags assert bounded exact predicates; incorrect predicates are bugs; electrical operation remains conditional",
                 counting="overlapping tags are not physical partitions; local stage counts differ from serial depth",
                 parameters="raw declarations/defaults/overrides stay in their scopes; no inheritance or expression evaluation",
                 reading_order="source order; follow declared ports and tag interfaces without treating row order as causality")
    table("basis", ("key", "value"), basis.items())
    table("tags", _TAG_COLUMNS, (
        tuple(r[k] for k in _TAG_COLUMNS[:5]) + tuple(_json(r[k]) for k in ("members", "roles", "nets", "properties"))
        for r in records))
    members = {m for r in records for m in r["members"]}
    coverage = {"tagged_devices": len(members), "total_leaf_devices": len(leaves),
                "devices_without_tags": sorted(set(hosts) - members),
                "opaque_or_unresolved_occurrences": [d.name for d in leaves if d.black_box or d.type == "unresolved"],
                "tag_selection": "all saved tags; no cap or confidence filter",
                "recognition_budget_status": "unrecorded in saved tags; not inferred from missing matches",
                "missing_recognition": "does not prove missing hardware",
                "unestablished": ["operating point", "feedback sign", "stability", "dropout", "load range"]}
    table("coverage", ("key", "value_json"), ((k, _json(v)) for k, v in coverage.items()))
    if parameter_filter is not None:
        table("parameter_filter", ("policy_json",), ((_json(parameter_filter),),))
        grouped = defaultdict(list)
        for item in omissions:
            grouped[(item["scope"], item["rule"], tuple(p["name"] for p in item["parameters"]))].append(item["device"])
        table("parameter_omissions", ("scope", "rule", "devices_json", "parameters_json"),
              ((scope, rule, _json(names), _json(params)) for (scope, rule, params), names in grouped.items()))
    if include_relations or include_deductions:
        supplement = _supplements(analysis, {r["id"]: r["ref"] for r in records}, deductions=include_deductions)
        table("relations", ("key", "value_json"), ((k, _json(v)) for k, v in supplement.items()))
        manifest["information_intervention"] = {"relations": True, "deductions": include_deductions}
    if layout == "inline":
        device_values, net_values = _inline_values(records, hosts, net_hosts, occurrences,
            {d.name: {c.net for c in d.connections} for d in leaves})
        for scope in occurrences:
            for name, values in (("DEVICE_TABLE", device_values), ("NET_INCIDENT_TABLE", net_values)):
                result = result.with_column(NDECOMP_NAMESPACE, "tags", table=name, scope=scope,
                    values={local: text for (owner, local), text in values.items() if owner == scope})
    basis["evidence_sha256"] = _evidence_hash(result)
    table("basis", ("key", "value"), basis.items())
    manifest["coverage"] = coverage
    return CanonicalReading(result, _json(manifest))


def validate_canonical_reading(artifact: CanonicalNetlist) -> dict:
    """Check v1 basis, occurrence references and exact inline/table agreement.

    This establishes correspondence, never the semantic correctness of tags.
    Unknown namespaces are preserved by canonical, not interpreted here.
    """
    artifact.extensions.validate(artifact)
    namespace = next((n for n in artifact.extensions.namespaces if n.name == NDECOMP_NAMESPACE), None)
    if namespace is None or namespace.version != NDECOMP_SCHEMA_VERSION:
        raise ValueError("No supported ndecomp reading schema")
    basis_table = artifact.extensions.table(NDECOMP_NAMESPACE, "basis")
    tag_table = artifact.extensions.table(NDECOMP_NAMESPACE, "tags")
    if (basis_table is None or basis_table.columns != ("key", "value")
            or tag_table is None or tag_table.columns != _TAG_COLUMNS):
        raise ValueError("Incomplete ndecomp reading schema")
    basis = dict(basis_table.rows)
    scheme = basis.get("core_hash_scheme")
    if scheme is None:
        projected_hash = _legacy_core_hash(artifact)
    elif scheme == "canonical-snapshot/v1":
        projected_hash = _core_hash(artifact)
    else:
        raise ValueError("Unknown canonical reader core hash scheme")
    if len(basis) != len(basis_table.rows) or basis.get("projected_core_sha256") != projected_hash:
        raise ValueError("Canonical reader input basis mismatch")
    if basis.get("evidence_sha256") != _evidence_hash(artifact):
        raise ValueError("Canonical reading shared evidence digest mismatch")
    if basis.get("layout") not in {"inline", "separate"}:
        raise ValueError("Unknown ndecomp reading layout")
    if basis.get("identity_basis") == "saved flat snapshot; hierarchy not reconstructed":
        root = artifact.top
        leaves = root.devices
        scope = ExtensionScope("root", root.name)
        hosts = {d.name: _Host(scope, d.name, "") for d in root.devices}
        net_hosts = {n.name: {_Host(scope, n.name, "")} for n in net_incidence(root)}
        occurrences = {scope: {""}}
    else:
        _, leaves, hosts, net_hosts, occurrences = _correspondence(artifact, basis["selected_scope"])
    records, refs, ids = [], set(), set()
    for row in tag_table.rows:
        values = dict(zip(_TAG_COLUMNS, row, strict=True))
        record = {k: values[k] for k in _TAG_COLUMNS[:5]}
        for key in ("members", "roles", "nets", "properties"):
            record[key] = json.loads(values[key + "_json"])
        ref = record["ref"]
        if (not re.fullmatch(r"t[1-9][0-9]*\??", ref) or ref in refs or not record["id"]
                or record["id"] in ids or ref.endswith("?") != ("candidate" in record["kind"])):
            raise ValueError("Invalid or duplicate decomposition tag reference")
        if (any(m not in hosts for m in record["members"])
                or any(m not in hosts for _, members in record["roles"] for m in members)
                or any(n not in net_hosts for _, n in record["nets"])):
            raise ValueError("Decomposition tag refers to an absent occurrence or net")
        refs.add(ref)
        ids.add(record["id"])
        records.append(record)
    if _hash(_json(records)) != basis.get("tags_sha256"):
        raise ValueError("Decomposition tag evidence digest mismatch")
    devices, nets = _inline_values(records, hosts, net_hosts, occurrences,
        {d.name: {c.net for c in d.connections} for d in leaves})
    expected = {}
    if basis["layout"] == "inline":
        for scope in occurrences:
            for table, values in (("DEVICE_TABLE", devices), ("NET_INCIDENT_TABLE", nets)):
                circuit = (artifact.top if scope.kind == "root" else definition(artifact, scope.name))
                keys = ([d.name for d in circuit.devices] if table == "DEVICE_TABLE"
                        else [n.name for n in net_incidence(circuit)])
                expected[(scope, table)] = {k.casefold(): values.get((scope, k), "") for k in keys}
    actual = {}
    for column in artifact.extensions.columns:
        qualified = NDECOMP_NAMESPACE + ":tags"
        if qualified in column.columns:
            index = column.columns.index(qualified)
            actual[(column.scope, column.table)] = {
                key: row[index] for key, row in zip(column.row_order, column.rows, strict=True)}
    if actual != expected:
        raise ValueError("Inline decomposition references differ from shared tag evidence")
    return {"tag_count": len(records), "layout": basis["layout"],
            "projected_core_sha256": basis["projected_core_sha256"], "tags_sha256": basis["tags_sha256"]}
