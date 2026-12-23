"""Reviewable measurement options from one circuit's structural tags.

Options preserve recognized interfaces and unresolved engineering choices.
They are neither executable benches nor electrical or application-class claims.
The caller supplies existing tags, without adding manual bias-role information.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace

from netlist_decomposition.engine import BlockTag


@dataclass(frozen=True)
class MeasurementCandidate:
    """A possible measurement and the evidence/context needed to review it.

    ``basis`` is the originating tag kind, preserving candidate versus stronger
    structural recognition. ``evidence`` contains only supplied tag IDs, scoped
    to the input decomposition result. Bindings retain the tag's net-role names;
    their order does not select excitation polarity or an output combination.
    ``context`` retains additional supplied tags without adding their devices to
    measurement ownership or their IDs to the originating ``evidence``. Circuit
    uncertainty is distinguished from facts attached to selected stages.
    """

    measurement: str
    basis: str
    evidence: tuple[str, ...]
    members: frozenset[str]
    bindings: tuple[tuple[str, str], ...]
    unresolved: tuple[str, ...]
    context: tuple[BlockTag, ...] = ()

    def to_dict(self) -> dict[str, object]:
        """Return a deterministic JSON-compatible projection with fresh lists."""
        return {
            "measurement": self.measurement,
            "basis": self.basis,
            "evidence": list(self.evidence),
            "members": sorted(self.members),
            "bindings": [list(binding) for binding in self.bindings],
            "unresolved": list(self.unresolved),
            "context": [{
                "id": tag.id,
                "kind": tag.kind,
                "members": sorted(tag.members),
                "roles": [[role, list(devices)] for role, devices in tag.roles],
                "nets": [list(net) for net in tag.nets],
                "properties": [list(prop) for prop in tag.properties],
                "rule": tag.rule,
                "level": tag.level,
            } for tag in self.context],
        }


_COMMON = (
    "Intended measurement purpose and operating mode.",
    "Valid operating point, device regions, models, corner and temperature.",
    "Supply values and input/control drive values, source impedances and waveforms.",
    "Load and external feedback context.",
    "Measurement ranges, numerical resolution and acceptance criteria.",
)
_DIFFERENTIAL = (
    "Input common-mode level and differential excitation definition.",
    "Output selection or combination and polarity remain unresolved.",
)
_SINGLE_INPUT = (
    "Input excitation definition and reference.",
    "Output selection or combination, transfer polarity and gain remain unresolved.",
)
_REGULATOR = _COMMON + (
    "Intended regulator function remains unconfirmed by structural feedback alone.",
    "Feedback sign, operating mode and loop stability remain unresolved.",
    "Input-supply, load, bias and reference behavior under supply sweeps.",
    "Output-load capacitance, ESR and connection parasitics.",
    "Initial conditions, settling windows and measurement/acceptance criteria.",
)
_REGULATOR_OPTIONS = (
    ("load_regulation", (
        "Load-current sweep limits, current direction, fixed input/reference conditions and output-change normalization.",)),
    ("line_regulation", (
        "Input-supply sweep limits/rate, fixed load, reference/bias dependencies and line-regulation normalization.",)),
    ("dropout_voltage", (
        "Fixed load, supply sweep direction/range, reference/bias response and output-departure criterion defining dropout voltage.",)),
    ("load_step_response", (
        "Initial/final load currents, edge times, sampling window and recovery definition after settling.",)),
    ("loop_response", (
        "Reviewed loop-injection location and method preserving the DC operating point and loading; no automatic loop cut.",
        "Frequency range, excitation magnitude, linearization validity, response sign and crossover interpretation.",)),
)


def _options(tag: BlockTag) -> tuple[tuple[str, tuple[str, ...]], ...]:
    nets = dict(tag.nets)
    if tag.kind == "voltage_controlled_transfer":
        required = ("in_1", "in_2", "out_1", "out_2")
        if (any(not nets.get(role) for role in required)
                or nets["in_1"] == nets["in_2"] or nets["out_1"] == nets["out_2"]):
            return ()
        return (("controlled_source_response", _COMMON + (
            "Output quantity is determined by the native source type: voltage for VCVS, current for VCCS.",
            "Literal gain coefficient, units, dependencies and validity of its intended transfer interpretation.",
            "Differential control/output polarity, external load, reference and transfer normalization.",
            "This source interface does not establish a transistor amplifier, bandwidth or sampled/state behavior.")),)
    if tag.kind == "regulator_loop_candidate":
        required = ("supply", "output", "feedback", "reference", "control", "return")
        if any(not nets.get(role) or len({net for name, net in tag.nets if name == role}) != 1
               for role in required):
            return ()
        supply, output, feedback, reference, control, return_net = (nets[role] for role in required)
        # Direct feedback may share the output, and the reference may be a rail.
        # These interface guards do not infer target levels or operating intent.
        if (supply == return_net or output in {supply, return_net, control, reference}
                or control in {supply, return_net, feedback, reference}
                or feedback in {reference, supply, return_net}):
            return ()
        return tuple((measurement, _REGULATOR + context) for measurement, context in _REGULATOR_OPTIONS)
    if tag.kind in {"amplification_stage", "amplification_stage_candidate"}:
        if not nets.get("in_1"):
            return ()
        differential = "in_2" in nets
        if differential:
            if (not nets["in_2"] or nets["in_1"] == nets["in_2"]
                    or not any(net for role, net in tag.nets if role.startswith("out_"))):
                return ()
            context = _COMMON + _DIFFERENTIAL
            response = "small_signal_differential_response"
        else:
            if not nets.get("out_1"):
                return ()
            context = _COMMON + _SINGLE_INPUT
            response = "small_signal_transfer_response"
        if tag.kind == "amplification_stage_candidate":
            context += ("Validity of inferred current-feed and load roles in the intended operating mode.",)
            if not differential:
                context += ("Validity of inferred mirror or direct signal paths in the intended operating mode.",)
        return (
            ("dc_transfer", context + (
                "Applicability of a static sweep, operating phase, sweep variable and settling conditions.",)),
            (response, context + (
                "Operating phase, frequency range, excitation magnitude and validity of time-invariant small-signal linearization.",)),
        )
    if tag.kind == "source_follower_stage" and nets.get("input") and nets.get("output"):
        return (("buffer_transfer", _COMMON + (
            "Input drive range and output tracking definition; no unity-gain assumption.",)),)
    if tag.kind in {"current_mirror_block", "current_mirror_block_candidate"} and all(
        nets.get(role) for role in ("bias", "common_source", "output")
    ):
        return (("current_transfer_compliance", _COMMON + (
            "Reference-branch current/voltage drive and branch-current measurement signs.",
            "Output-voltage sweep, compliance definition and required transfer ratio/error.",
            "Validity of current transfer in the intended operating mode; no fixed-current assumption.",
        )),)
    return ()


def _numbered_reference(key: str, prefix: str) -> bool:
    return (key.startswith(prefix) and key.endswith("_tag")
            and key[len(prefix):-4].isdigit())


def _selected_stages(tag: BlockTag) -> set[str]:
    if tag.kind in {"amplification_stage", "amplification_stage_candidate"}:
        return {tag.id}
    if tag.kind == "regulator_loop_candidate":
        return {value for key, value in tag.properties
                if key in {"root_stage_tag", "driver_tag"}
                or _numbered_reference(key, "stage_path_")}
    return set()


def _measurement_context(contexts: tuple[BlockTag, ...], stage_ids: set[str]):
    selected = []
    for tag in contexts:
        props = dict(tag.properties)
        if tag.kind in {"stage_control_context", "control_rail_connection"}:
            if props.get("stage_tag") in stage_ids:
                selected.append(tag)
        elif tag.kind == "unresolved_device_context" and props.get("scope") == "circuit":
            if props.get("location") == "unlocated" or (
                props.get("location") == "represented"
                and any(value in stage_ids for key, value in tag.properties
                        if _numbered_reference(key, "stage_"))
            ):
                selected.append(tag)
    unresolved = []
    if any(tag.kind in {"stage_control_context", "control_rail_connection"} for tag in selected):
        unresolved.append("Drive values and operating states of represented stage gate connections remain unresolved; rail connections do not establish control purpose.")
    if any(tag.kind == "unresolved_device_context" and dict(tag.properties).get("location") == "represented"
           for tag in selected):
        unresolved.append("Electrical/model behavior of unresolved devices incident to selected stage nets remains unknown.")
    if any(tag.kind == "unresolved_device_context" and dict(tag.properties).get("location") == "unlocated"
           for tag in selected):
        unresolved.append("Unlocated unresolved devices remain circuit-wide uncertainty; their connection to this measurement is unknown.")
    return tuple(selected), tuple(unresolved)


def measurement_candidates(tags: Iterable[BlockTag]) -> tuple[MeasurementCandidate, ...]:
    """Suggest options while preserving ambiguity and missing operating context.

    Differential and single-input amplification stages, source-follower stages,
    current mirrors, native voltage-controlled transfers and regulator-loop
    candidates are supported. A transfer retains its two control/output pairs
    and distinguishes voltage from current response without solving its gain.
    A single-input
    stage requires ``in_1``
    and ``out_1`` with no ``in_2`` role. Incomplete interfaces and other tag kinds
    yield no options. Every supplied net binding survives, including multiple
    outputs, current inputs, mirror paths and controls. Regulator options require
    a ``regulator_loop_candidate`` with supply/output/feedback/reference/control/
    return bindings. Direct feedback may share the output, and the reference may
    be rail-connected; other required interfaces must remain distinct. A
    pass-device tag or open amplifier alone supplies no regulator option. Loop-response review does
    not choose an injection strategy or establish stability.

    Duplicate kind/member/net sets contribute their original evidence IDs to
    one option per measurement. Exact and candidate tag kinds remain distinct.
    Additional context is selected by explicit stage references. Ordinary stage
    options use only their originating stages; regulator options use their
    referenced root, driver and route stages. Represented unresolved devices
    require a matching stage association. Unlocated circuit-scoped unresolved
    devices accompany every option as global uncertainty, including mirror and
    follower options. Context alone creates no measurement or local ownership.
    Context IDs remain in the context records. Ordering is deterministic,
    independent of input tag and net-tuple order; context net tuples are sorted
    without changing their facts. Tag IDs belong to one decomposition result.
    """
    tags = tuple(tags)
    context_kinds = {"stage_control_context", "control_rail_connection", "unresolved_device_context"}
    contexts = {tag.id: replace(tag, nets=tuple(sorted(tag.nets)))
                for tag in tags if tag.kind in context_kinds}
    ordered_contexts = tuple(contexts[key] for key in sorted(contexts))
    grouped: dict[tuple, tuple[set[str], tuple[str, ...], set[str]]] = {}
    for tag in tags:
        for measurement, unresolved in _options(tag):
            key = (measurement, tag.kind, tuple(sorted(tag.members)), tuple(sorted(set(tag.nets))))
            ids, _, stage_ids = grouped.setdefault(key, (set(), unresolved, set()))
            ids.add(tag.id)
            stage_ids.update(_selected_stages(tag))
    result = []
    for (measurement, basis, members, bindings), (ids, unresolved, stage_ids) in sorted(grouped.items()):
        context, additional = _measurement_context(ordered_contexts, stage_ids)
        result.append(MeasurementCandidate(measurement, basis, tuple(sorted(ids)), frozenset(members),
                                           bindings, unresolved + additional, context))
    return tuple(result)
