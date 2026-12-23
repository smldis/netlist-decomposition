"""Ordered recognition passes over canonical connectivity and overlapping findings.

Pass prerequisites mean completed computations, including computations that found
nothing. Taxonomy levels are a separate axis. No scheduler, source rewriting or
electrical qualification is implied by this compiler-style pass manager.
"""
from __future__ import annotations

from dataclasses import dataclass, fields, is_dataclass, replace
from importlib import import_module
from typing import Literal, Sequence

from .engine import (
    COMPOSITION_PASSES, DEFAULT_RULES, BlockIndex, BlockTag, CircuitGraph,
    DecompositionEngine, PassRunner, Rule,
)


@dataclass(frozen=True)
class RecognitionPass:
    name: str
    phase: str
    requires: tuple[str, ...]
    run: PassRunner
    implementation: str
    effect: Literal["add", "rewrite"] = "add"
    completes: tuple[int, ...] = ()


@dataclass(frozen=True)
class TagUpdate:
    before: BlockTag
    after: BlockTag


@dataclass(frozen=True)
class PassResult:
    """Exact changes, including removed evidence, rather than a match count."""
    name: str
    phase: str
    requires: tuple[str, ...]
    implementation: str
    effect: Literal["add", "rewrite"]
    completes: tuple[int, ...]
    added: tuple[BlockTag, ...]
    removed: tuple[BlockTag, ...]
    updated: tuple[TagUpdate, ...]


def replay_passes(runs: Sequence[PassResult]) -> tuple[BlockTag, ...]:
    """Reconstruct a finding snapshot without running recognition or parsing."""
    tags: dict[str, BlockTag] = {}
    for step in runs:
        for tag in step.removed:
            if tags.pop(tag.id, None) != tag:
                raise ValueError(f"Invalid removed finding in pass {step.name!r}")
        for update in step.updated:
            if update.before.id != update.after.id or tags.get(update.before.id) != update.before:
                raise ValueError(f"Invalid updated finding in pass {step.name!r}")
            tags[update.after.id] = update.after
        for tag in step.added:
            if tag.id in tags:
                raise ValueError(f"Duplicate finding in pass {step.name!r}")
            tags[tag.id] = tag
    return tuple(tags.values())


@dataclass(frozen=True)
class PipelineResult:
    """Immutable pass history plus complete and taxonomy-filtered finding views."""
    circuit: str
    circuit_sha256: str
    vdd_nets: tuple[str, ...]
    vss_nets: tuple[str, ...]
    all_tags: tuple[BlockTag, ...]
    passes: tuple[PassResult, ...]
    completed_levels: tuple[int, ...]
    max_level: int
    stopped_after: str | None = None

    @property
    def tags(self) -> tuple[BlockTag, ...]:
        return tuple(t for t in self.all_tags if t.level is None or t.level <= self.max_level)

    def tags_after(self, name: str) -> tuple[BlockTag, ...]:
        """Full intermediate snapshot, including kinds hidden by max_level."""
        for i, step in enumerate(self.passes):
            if step.name == name:
                return replay_passes(self.passes[:i + 1])
        raise ValueError(f"Pass {name!r} was not run")

    def to_dict(self) -> dict:
        """A JSON-compatible inspection artifact; no executable pass callbacks."""
        return _encode(self)


def _encode(value):
    if is_dataclass(value):
        return {field.name: _encode(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, frozenset):
        return sorted(value)
    if isinstance(value, tuple):
        return [_encode(item) for item in value]
    return value


def _resolver(module: str, function: str, **options) -> PassRunner:
    # Targets are fixed Python declarations below, never loaded from user data.
    def run(graph, blocks, rules):
        getattr(import_module(f"netlist_decomposition.{module}"), function)(graph, blocks, **options)
    return run


def _rules(levels: tuple[int, ...]) -> PassRunner:
    def run(graph, blocks, rules):
        selected = tuple(rule for rule in rules if getattr(rule, "level", 2) in levels)
        DecompositionEngine(selected).extend_index(graph, blocks)
    return run


def _digital_boundaries(graph, blocks, rules):
    if getattr(graph, "digital_front", None) is not None:
        from .digital_frontend import digital_front_candidates
        for candidate in digital_front_candidates(graph.digital_front):
            blocks.add(candidate, rule="Reviewed digital library boundary")


def _mirror_pruning(graph, blocks, rules):
    from .bias import prune_irrelevant
    prune_irrelevant(blocks)


def _step(name, phase, previous, module, function, *, completes=(), **options):
    return RecognitionPass(name, phase, (previous,), _resolver(module, function, **options),
                           f"{module}.{function}", completes=completes)


# Preserve the former resolver order, including the pre-pruning input geometry.
# Dependencies are ordering constraints, not a claim that findings must exist.
RECOGNITION_PASSES: tuple[RecognitionPass, ...] = (
    RecognitionPass("digital_boundaries", "classify", (), _digital_boundaries,
                    "digital_frontend.digital_front_candidates"),
    RecognitionPass("transistor_rules", "classify", ("digital_boundaries",), _rules((1,)),
                    "DecompositionEngine.extend_index"),
    _step("bipolar_classification", "classify", "transistor_rules", "bipolar",
          "resolve_bipolar_structures", kinds=("bipolar_diode",), completes=(1,)),
    RecognitionPass("structural_rules", "structure", ("bipolar_classification",), _rules((2,)),
                    "DecompositionEngine.extend_index"),
    _step("mirror_blocks", "structure", "structural_rules", "bias", "resolve_bias_blocks"),
    _step("input_geometry", "structure", "mirror_blocks", "hl2", "resolve_hl2_blocks"),
    RecognitionPass("mirror_pruning", "structure", ("input_geometry",), _mirror_pruning,
                    "bias.prune_irrelevant", effect="rewrite"),
    _step("mirror_candidates", "structure", "mirror_pruning", "bias", "resolve_mirror_candidates"),
    _step("mirror_bias", "structure", "mirror_candidates", "mirror_bias", "resolve_mirror_biases"),
    _step("mirror_bias_propagation", "structure", "mirror_bias", "mirror_bias", "resolve_mirror_bias_propagation"),
    _step("passive_paths", "structure", "mirror_bias_propagation", "passives", "resolve_passive_paths"),
    _step("resistive_inputs", "structure", "passive_paths", "resistive", "resolve_resistor_coupled_inputs"),
    _step("feedback_geometry", "structure", "resistive_inputs", "feedback", "resolve_feedback_geometry"),
    _step("switching_geometry", "structure", "feedback_geometry", "switching", "resolve_switching_geometry"),
    _step("logic_structure", "structure", "switching_geometry", "logic", "resolve_logic_blocks"),
    _step("bipolar_structure", "structure", "logic_structure", "bipolar", "resolve_bipolar_structures",
          kinds=("bipolar_mirror_geometry", "bipolar_shared_emitter_pair"), completes=(2,)),
    RecognitionPass("stage_rules", "stages", ("bipolar_structure",), _rules((3, 4)),
                    "DecompositionEngine.extend_index"),
    _step("stage_core", "stages", "stage_rules", "stages", "resolve_stage_core"),
    _step("supported_stages", "stages", "stage_core", "stages", "resolve_supported_stages"),
    _step("signal_paths", "stages", "supported_stages", "signal_paths", "resolve_signal_paths"),
    _step("stage_resistors", "stages", "signal_paths", "stages", "resolve_stage_resistor_attachments"),
    _step("output_relations", "stages", "stage_resistors", "regulators", "resolve_output_relations"),
    _step("control_context", "stages", "output_relations", "context", "resolve_control_context"),
    _step("controlled_sources", "stages", "control_context", "controlled_sources", "resolve_controlled_sources"),
    _step("feedback_relations", "stages", "controlled_sources", "feedback", "resolve_feedback_relations"),
    _step("switching_relations", "stages", "feedback_relations", "switching", "resolve_switching_relations"),
    _step("current_transfer", "stages", "switching_relations", "current_transfer", "resolve_current_transfer_relations"),
    _step("compound_bias", "stages", "current_transfer", "compound_bias", "resolve_compound_bias"),
    _step("output_composition", "stages", "compound_bias", "output_composition", "resolve_output_compositions",
          completes=(3, 4)),
)


def validate_passes(passes: Sequence[RecognitionPass]) -> None:
    """Reject a broken order before running any recognizer."""
    seen: set[str] = set()
    completed: set[int] = set()
    phases = {p.name: p.number for p in COMPOSITION_PASSES}
    previous_phase = 0
    for step in passes:
        if not step.name or step.name in seen:
            raise ValueError(f"Duplicate or empty pass name: {step.name!r}")
        if step.phase not in phases or phases[step.phase] < previous_phase:
            raise ValueError(f"Invalid composition phase for pass {step.name!r}")
        if missing := set(step.requires) - seen:
            raise ValueError(f"Pass {step.name!r} requires earlier passes: {sorted(missing)}")
        if step.effect not in {"add", "rewrite"}:
            raise ValueError(f"Invalid effect for pass {step.name!r}")
        phase_levels = next(p.completes for p in COMPOSITION_PASSES if p.name == step.phase)
        if not set(step.completes) <= set(phase_levels) or completed.intersection(step.completes):
            raise ValueError(f"Invalid level completion for pass {step.name!r}")
        seen.add(step.name)
        completed.update(step.completes)
        previous_phase = phases[step.phase]


def _check_changes(step, before, after, completed):
    old, new = {t.id: t for t in before}, {t.id: t for t in after}
    if len(new) != len(after):
        raise ValueError(f"Pass {step.name!r} produced duplicate finding IDs")
    added = tuple(t for t in after if t.id not in old)
    removed = tuple(t for t in before if t.id not in new)
    updated = tuple(TagUpdate(t, new[t.id]) for t in before if t.id in new and t != new[t.id])
    if step.effect == "add" and (removed or updated):
        raise ValueError(f"Additive pass {step.name!r} rewrote existing findings")
    # A completed level can only acquire property enrichment, never new roles,
    # nodes, devices, IDs or classifications. Other levels remain open.
    if (any(t.level in completed for t in (*added, *removed)) or any(
        (u.before.level in completed or u.after.level in completed)
        and replace(u.before, properties=()) != replace(u.after, properties=()) for u in updated
    )):
        raise ValueError(f"Pass {step.name!r} changed a completed taxonomy level")
    # Existing positions are stable; consumers can reconstruct every snapshot.
    if tuple(t.id for t in after if t.id in old) != tuple(t.id for t in before if t.id in new):
        raise ValueError(f"Pass {step.name!r} reordered existing findings")
    return PassResult(step.name, step.phase, step.requires, step.implementation, step.effect,
                      step.completes, added, removed, updated)


def run_passes(graph: CircuitGraph, rules: Sequence[Rule] = DEFAULT_RULES, *,
               passes: Sequence[RecognitionPass] = RECOGNITION_PASSES,
               max_level: int = 4, stop_after: str | None = None) -> PipelineResult:
    """Run a fresh explicit plan. Stop points produce partial evidence, not a verdict.

    The graph is caller-prepared. Use run_decomposition for technology/library
    preparation. Failure returns no partial success result; discard this run's
    local index. Passes never receive a previous run's mutable finding state.
    """
    passes = tuple(passes)
    validate_passes(passes)
    phases = {p.name: p.completes for p in COMPOSITION_PASSES}
    selected = tuple(p for p in passes if any(level <= max_level for level in phases[p.phase]))
    if stop_after is not None:
        position = next((i for i, p in enumerate(selected) if p.name == stop_after), None)
        if position is None:
            raise ValueError(f"Stop pass {stop_after!r} is absent from the selected plan")
        selected = selected[:position + 1]
    blocks, completed, runs = BlockIndex(), set(), []
    circuit = graph.circuit
    for step in selected:
        before = blocks.as_tuple()
        step.run(graph, blocks, rules)
        if graph.circuit != circuit:
            raise ValueError(f"Pass {step.name!r} replaced canonical connectivity")
        runs.append(_check_changes(step, before, blocks.as_tuple(), completed))
        completed.update(step.completes)
    from .logic import circuit_digest
    return PipelineResult(circuit.name, circuit_digest(circuit), tuple(sorted(graph.vdd_nets)),
                          tuple(sorted(graph.vss_nets)), blocks.as_tuple(), tuple(runs),
                          tuple(sorted(completed)), max_level, stop_after)


def run_composition_phase(name: str, graph: CircuitGraph, blocks: BlockIndex, rules: Sequence[Rule]) -> None:
    """Compatibility entry point: caller owns earlier phases and mutable state."""
    for step in RECOGNITION_PASSES:
        if step.phase == name:
            step.run(graph, blocks, rules)
