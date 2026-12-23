"""Optional immutable analysis of already prepared canonical circuit scopes.

Preparation and expansion stay with their existing owners. Supplied results
are trusted snapshots: references are checked, but recognition is not rerun to
prove their derivation. The digest binds a saved result to the exact canonical
snapshot; it does not authenticate an externally supplied result or source.
"""
from __future__ import annotations

from dataclasses import MISSING, dataclass, fields, is_dataclass, replace
import json
from pathlib import Path
from types import UnionType
from typing import Iterable, Literal, Mapping, Union, get_args, get_origin, get_type_hints

from spice_canonical.canonical_netlist import Circuit
from netlist_decomposition.engine import BlockTag, run_decomposition
from netlist_decomposition.pipeline import PassResult, replay_passes
from netlist_decomposition.control_drivers import ControlLogicView, bind_control_logic, validate_control_logic
from netlist_decomposition.explanations import RecognitionExplanation, explain_recognition_from_tags
from netlist_decomposition.logic import (HDLExport, LogicExportError, LogicResult, circuit_digest,
                                       export_combinational_verilog, recognize_logic)
from netlist_decomposition.measurements import MeasurementCandidate, measurement_candidates
from netlist_decomposition.power_domains import PowerDomainEvidence, discover_power_domains, validate_power_evidence
from netlist_decomposition.technology import TechnologyResolution, resolve_technology
from netlist_decomposition.digital_frontend import DigitalFrontResult, prepare_digital_front, validate_digital_front
from netlist_decomposition.bias_networks import BiasNetwork, build_bias_network, validate_bias_network


def circuit_nets(circuit: Circuit) -> frozenset[str]:
    return frozenset((*circuit.pins, *(c.net for d in circuit.devices for c in d.connections)))


def _circuit_identity(circuit: Circuit) -> None:
    names = tuple(d.name for d in circuit.devices)
    if len(set(names)) != len(names) or not all(names):
        raise ValueError("Analysis requires unique nonempty device occurrence names")


def _validate_logic(circuit: Circuit, result: LogicResult) -> None:
    names, nets = {d.name for d in circuit.devices}, circuit_nets(circuit)
    if result.circuit != circuit.name or result.pins != circuit.pins:
        raise ValueError("Logic snapshot circuit/pins do not match its scope")
    gate_ids = [gate.id for gate in result.gates]
    if len(set(gate_ids)) != len(gate_ids) or not all(gate_ids):
        raise ValueError("Logic snapshot requires unique nonempty gate IDs")
    for gate in result.gates:
        if not gate.members <= names or not gate.members:
            raise ValueError("Logic snapshot refers to absent gate members")
        if not set((*gate.inputs, *(o.pin for o in gate.outputs), *gate.high_nets, *gate.low_nets,
                    *getattr(gate, "channel_high_nets", ()), *getattr(gate, "channel_low_nets", ()))) <= nets:
            raise ValueError("Logic snapshot refers to absent gate nets")
    if not set(result.remainder) <= names:
        raise ValueError("Logic snapshot refers to absent remainder members")
    for boundary in result.boundaries:
        if boundary.net not in nets or not set(boundary.devices) <= names:
            raise ValueError("Logic snapshot refers to an absent boundary")
    for issue in result.unresolved:
        # Export/cone issues identify recognized gates; primitive/interface
        # issues identify canonical devices. Preserve the producer's namespace.
        issue_names = set(gate_ids) if issue.code in {
            "multiple_logic_drivers", "unproved_power_domain_crossing", "combinational_cycle"
        } else names
        if not set(issue.members) <= issue_names or not set(issue.nets) <= nets:
            raise ValueError("Logic snapshot refers to absent unresolved evidence")


@dataclass(frozen=True)
class LogicView:
    """One independent identity scope, including optional partial HDL."""
    scope: str
    circuit: Circuit
    circuit_sha256: str
    result: LogicResult
    hdl: HDLExport | None = None
    hdl_error: str = ""
    provenance: str = "trusted_supplied_snapshot"
    control_view: ControlLogicView | None = None

    def __post_init__(self) -> None:
        _circuit_identity(self.circuit)
        if not self.scope or self.circuit_sha256 != circuit_digest(self.circuit):
            raise ValueError("Logic view scope/digest does not match its canonical snapshot")
        _validate_logic(self.circuit, self.result)
        if self.control_view is not None:
            validate_control_logic(self.control_view)
            if self.control_view.circuit != self.circuit or self.control_view.result != self.result:
                raise ValueError("Control view does not match its analysis logic scope")
        if self.hdl is not None:
            gate_ids = {gate.id for gate in self.result.gates}
            if (not set((*self.hdl.included_gates, *self.hdl.excluded_gates)) <= gate_ids
                    or not set((*self.hdl.inputs, *self.hdl.outputs)) <= circuit_nets(self.circuit)):
                raise ValueError("HDL snapshot refers to absent gate/net evidence")


@dataclass(frozen=True)
class IdentityCorrespondence:
    """An explicit cross-scope assertion; it never equates electrical nets.

    Many flat devices may correspond to one preserved hierarchical instance.
    ``basis`` identifies the expansion/inspection evidence supplied by caller.
    """
    kind: Literal["device", "net"]
    flat_name: str
    scope: str
    scoped_name: str
    basis: str


@dataclass(frozen=True)
class CircuitAnalysis:
    circuit: Circuit
    circuit_sha256: str
    vdd_nets: tuple[str, ...]
    vss_nets: tuple[str, ...]
    tags: tuple[BlockTag, ...]
    explanations: tuple[RecognitionExplanation, ...]
    measurements: tuple[MeasurementCandidate, ...]
    logic_views: tuple[LogicView, ...] = ()
    correspondence: tuple[IdentityCorrespondence, ...] = ()
    source_evidence_json: str = "{}"
    provenance: tuple[tuple[str, str], ...] = ()
    schema_version: int = 1
    power_evidence: PowerDomainEvidence | None = None
    technology_resolution: TechnologyResolution | None = None
    digital_front: DigitalFrontResult | None = None
    bias_network: BiasNetwork | None = None
    recognition_runs: tuple[PassResult, ...] = ()

    def __post_init__(self) -> None:
        _circuit_identity(self.circuit)
        if self.schema_version != 1 or self.circuit_sha256 != circuit_digest(self.circuit):
            raise ValueError("Analysis schema/digest does not match its canonical snapshot")
        if self.recognition_runs and replay_passes(self.recognition_runs) != self.tags:
            raise ValueError("Recognition pass history differs from the saved findings")
        if self.power_evidence is not None:
            validate_power_evidence(self.circuit, self.power_evidence)
        if self.technology_resolution is not None and self.technology_resolution.functional_circuit != self.circuit:
            raise ValueError("Technology projection differs from the analysis functional circuit")
        if self.digital_front is not None:
            validate_digital_front(self.circuit, self.digital_front)
        if self.bias_network is not None:
            validate_bias_network(self.circuit, self.bias_network)
        if (set(self.vdd_nets) & set(self.vss_nets)
                or not all((*self.vdd_nets, *self.vss_nets))):
            raise ValueError("Analysis high and return rails require disjoint nonempty names")
        names, nets = {d.name for d in self.circuit.devices}, circuit_nets(self.circuit)
        ids = [tag.id for tag in self.tags]
        if len(set(ids)) != len(ids) or not all(ids):
            raise ValueError("Analysis requires unique nonempty tag IDs")
        for tag in self.tags:
            if (not tag.members <= names
                    or any(not set(members) <= names for _, members in tag.roles)
                    or any(net not in nets for _, net in tag.nets)):
                raise ValueError(f"Tag {tag.id} refers to absent circuit members/nets")
            for key, value in tag.properties:
                if key.endswith("_tag") and value not in ids:
                    raise ValueError(f"Tag {tag.id} refers to absent witness {value}")
        for explanation in self.explanations:
            if not set(explanation.members) <= names or not set(explanation.evidence) <= set(ids):
                raise ValueError("Explanation refers to absent members/tags")
        # The measurement producer sorts context-net bindings for its own
        # deterministic projection; ordering is not a changed net identity.
        contexts = {tag.id: replace(tag, nets=tuple(sorted(tag.nets))) for tag in self.tags}
        for option in self.measurements:
            if (not option.members <= names or not set(option.evidence) <= set(ids)
                    or any(net not in nets for _, net in option.bindings)
                    or any(replace(tag, nets=tuple(sorted(tag.nets))) != contexts.get(tag.id)
                           for tag in option.context)):
                raise ValueError("Measurement refers to absent members/nets/tags")
        scopes = {view.scope: view for view in self.logic_views}
        if len(scopes) != len(self.logic_views):
            raise ValueError("Analysis logic scopes must be unique")
        if "flat" in scopes:
            flat = scopes["flat"]
            if (flat.circuit != self.circuit or set(flat.result.vdd_nets) != set(self.vdd_nets)
                    or set(flat.result.vss_nets) != set(self.vss_nets)):
                raise ValueError("Flat logic scope differs from analysis circuit/rail context")
        if len(set(self.correspondence)) != len(self.correspondence):
            raise ValueError("Duplicate explicit identity correspondence")
        for link in self.correspondence:
            if link.scope == "flat" or link.scope not in scopes or not link.basis.strip():
                raise ValueError("Correspondence needs a distinct represented scope and basis")
            target = scopes[link.scope].circuit
            source_names = names if link.kind == "device" else nets
            target_names = {d.name for d in target.devices} if link.kind == "device" else circuit_nets(target)
            if link.kind not in {"device", "net"} or link.flat_name not in source_names or link.scoped_name not in target_names:
                raise ValueError("Correspondence refers to absent scoped identities")
        if not isinstance(json.loads(self.source_evidence_json), dict):
            raise ValueError("Source evidence must be a JSON object")

    @property
    def source_evidence(self) -> dict:
        """Fresh caller-owned projection; mutation cannot change this result."""
        return json.loads(self.source_evidence_json)

    def to_dict(self) -> dict:
        return _encode(self)


def analyze_logic_view(scope: str, circuit: Circuit, *, result: LogicResult | None = None,
                       include_hdl: bool = False, module_name: str = "recognized_logic",
                       control_view: ControlLogicView | None = None,
                       **recognition_options) -> LogicView:
    """Recognize one scope once, or reuse its trusted supplied LogicResult.

    Recognition options are forwarded to the existing logic API. They may not
    accompany a supplied result, whose rail assumptions already live in it.
    """
    if control_view is not None:
        validate_control_logic(control_view)
        if control_view.circuit != circuit or (result is not None and result != control_view.result):
            raise ValueError("Supplied control view differs from its circuit/logic scope")
        result = control_view.result
    if result is not None and recognition_options:
        raise ValueError("Supplied logic already records its recognition context")
    provenance = "trusted_supplied_snapshot" if result is not None else "recognized_in_scope"
    if result is None:
        control_view = bind_control_logic(circuit, **recognition_options)
        result = control_view.result
    hdl, error = None, ""
    if include_hdl:
        try:
            hdl = export_combinational_verilog(result, module_name=module_name)
        except LogicExportError as exc:
            error = str(exc)
    return LogicView(scope, circuit, circuit_digest(circuit), result, hdl, error, provenance, control_view)


def analyze_circuit(circuit: Circuit, *, vdd_nets: Iterable[str] = (),
                    vss_nets: Iterable[str] = (), tags: Iterable[BlockTag] | None = None,
                    logic_result: LogicResult | None = None, hierarchy: Iterable[LogicView] = (),
                    control_view: ControlLogicView | None = None,
                    power_evidence: PowerDomainEvidence | None = None,
                    correspondence: Iterable[IdentityCorrespondence] = (),
                    source_evidence: Mapping | None = None, include_logic: bool = True,
                    include_hdl: bool = False, technology=None, library=(), definitions=(), sequential_library=(),
                    digital_front: DigitalFrontResult | None = None,
                    include_bias: bool = True) -> CircuitAnalysis:
    """Combine existing results over a canonical Circuit; never parse a source.

    Bare supplied tags/logic are explicitly trusted snapshots, not cache keys.
    Their producer must guarantee the exact circuit and declaration context.
    Impossible references are rejected; same-named but semantically stale tags
    cannot be detected without rerunning and are not silently certified here.
    """
    high, low = tuple(sorted(set(vdd_nets))), tuple(sorted(set(vss_nets)))
    resolution = resolve_technology(circuit, technology) if technology is not None else None
    if resolution is not None:
        circuit = resolution.functional_circuit
    library, definitions, sequential_library = tuple(library), tuple(definitions), tuple(sequential_library)
    if digital_front is not None:
        validate_digital_front(circuit, digital_front)
        if library or definitions or sequential_library:
            raise ValueError("Supplied digital front already records its library context")
    elif library or sequential_library:
        digital_front = prepare_digital_front(circuit, library=library, definitions=definitions,
                                             sequential_library=sequential_library, vdd_nets=high, vss_nets=low)
    elif definitions:
        raise ValueError("Digital definitions require library contracts")
    if digital_front is not None:
        if (set(digital_front.complete_logic.vdd_nets) != set(high)
                or set(digital_front.complete_logic.vss_nets) != set(low)):
            raise ValueError("Digital front rail context differs from analysis")
        if logic_result is not None and logic_result != digital_front.complete_logic:
            raise ValueError("Supplied logic differs from digital front evidence")
        if control_view is not None and control_view != digital_front.control_view:
            raise ValueError("Supplied controls differ from digital front evidence")
        if include_logic:
            logic_result, control_view = digital_front.complete_logic, digital_front.control_view
    supplied = tags is not None
    recognition = None if supplied else run_decomposition(circuit, vdd_nets=high, vss_nets=low,
                                                        digital_front=digital_front)
    tags = tuple(tags) if supplied else recognition.tags
    views = tuple(hierarchy)
    if any(view.scope == "flat" for view in views):
        raise ValueError("The flat scope is reserved for the analysis circuit")
    if not include_logic and (logic_result is not None or control_view is not None or include_hdl):
        raise ValueError("Supplied logic/HDL requires include_logic=True")
    if include_logic:
        options = {} if logic_result is not None or control_view is not None else {"vdd_nets": high, "vss_nets": low}
        views = (analyze_logic_view("flat", circuit, result=logic_result,
                                    include_hdl=include_hdl, control_view=control_view, **options), *views)
    return CircuitAnalysis(circuit, circuit_digest(circuit), high, low, tags,
        explain_recognition_from_tags(circuit, tags, vdd_nets=high, vss_nets=low),
        measurement_candidates(tags), views, tuple(correspondence),
        json.dumps(dict(source_evidence or {}), sort_keys=True, allow_nan=False, default=_source_value),
        (("tags", "trusted_supplied_snapshot" if supplied else "decomposed_in_scope"),),
        power_evidence=power_evidence if power_evidence is not None else discover_power_domains(circuit,
            device_profiles=() if resolution is None else resolution.capability_profiles),
        technology_resolution=resolution, digital_front=digital_front,
        bias_network=build_bias_network(circuit, tags, vdd_nets=high, vss_nets=low) if include_bias else None,
        recognition_runs=() if recognition is None else recognition.passes)


def _source_value(value):
    # Canonical's source locations use pathlib.Path. Preserve their spelling as
    # data; do not resolve files, read a source or coerce arbitrary objects.
    if isinstance(value, Path):
        return str(value)
    raise TypeError(f"Source evidence is not JSON-compatible: {type(value).__name__}")


def _encode(value):
    if is_dataclass(value):
        return {field.name: _encode(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, frozenset):
        return sorted(value)
    if isinstance(value, tuple):
        return [_encode(item) for item in value]
    return value


def _restore(annotation, value):
    """Closed, annotation-directed schema; input never selects Python classes."""
    origin, args = get_origin(annotation), get_args(annotation)
    if origin in (Union, UnionType):
        if value is None and type(None) in args:
            return None
        return _restore(next(arg for arg in args if arg is not type(None)), value)
    if origin is Literal:
        if value not in args:
            raise ValueError("Invalid literal in saved analysis")
        return value
    if origin in (tuple, frozenset):
        if not isinstance(value, list):
            raise ValueError("Expected an array in saved analysis")
        if origin is frozenset:
            return frozenset(_restore(args[0], item) for item in value)
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(_restore(args[0], item) for item in value)
        if len(args) != len(value):
            raise ValueError("Invalid tuple length in saved analysis")
        return tuple(_restore(kind, item) for kind, item in zip(args, value))
    if is_dataclass(annotation):
        known = {field.name for field in fields(annotation)}
        required = {field.name for field in fields(annotation)
                    if field.default is MISSING and field.default_factory is MISSING}
        if not isinstance(value, dict) or not set(value) <= known or not required <= set(value):
            raise ValueError("Unexpected fields in saved analysis")
        hints = get_type_hints(annotation)
        return annotation(**{key: _restore(hints[key], item) for key, item in value.items()})
    if type(value) is not annotation:
        raise ValueError("Invalid value type in saved analysis")
    return value


def save_analysis(analysis: CircuitAnalysis, path: str | Path) -> None:
    Path(path).write_text(json.dumps(analysis.to_dict(), indent=2, allow_nan=False) + "\n")


def load_analysis(path: str | Path) -> CircuitAnalysis:
    """Load and validate stored evidence without recognition or source parsing."""
    return _restore(CircuitAnalysis, json.loads(Path(path).read_text()))
