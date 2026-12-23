"""Owner-run checks of pass ordering, evidence history and prior recognition."""
from dataclasses import replace
import json

import pytest

from spice_canonical import canonical_netlist
from netlist_decomposition import (
    COMPOSITION_PASSES, DEFAULT_RULES, RECOGNITION_PASSES, BlockCandidate,
    BlockIndex, CircuitGraph, RecognitionPass, analyze_circuit,
    decompose, load_analysis, replay_passes, run_decomposition, run_passes,
    save_analysis, validate_passes,
)
from netlist_decomposition.engine import DecompositionEngine


SOURCE = """.model N nmos
.model P pmos
.subckt ota vdd vss ip im out
RREF vdd bias 100k
MREF bias bias vss vss N
MTAIL tail bias vss vss N
MIN1 outn ip tail vss N
MIN2 outp im tail vss N
MLP1 outn outn vdd vdd P
MLP2 outp outn vdd vdd P
MP2 out outp vdd vdd P
MN2 out bias vss vss N
CC outp out 1p
CL out vss 2p
.ends ota
"""
RAILS = dict(vdd_nets=("vdd",), vss_nets=("vss",))


def circuit():
    return canonical_netlist.from_text(SOURCE).subcircuits[0]


def legacy_recognition(c, max_level):
    """Frozen resolver order from before the explicit pass-manager refactor.

    Deliberately does not use COMPOSITION_PASSES or the new schedule. This is a
    regression oracle for exact tag IDs, ordering, roles, properties and rules.
    """
    from netlist_decomposition import (
        bias, bipolar, compound_bias, controlled_sources, current_transfer,
        feedback, hl2, logic, mirror_bias, output_composition, passives,
        resistive, stages, switching,
    )
    graph, blocks = CircuitGraph(c, **RAILS), BlockIndex()
    for levels in ((1,), (2,), (3, 4)):
        if all(level > max_level for level in levels):
            continue
        DecompositionEngine(tuple(r for r in DEFAULT_RULES if r.level in levels)).extend_index(graph, blocks)
        if levels == (1,):
            bipolar.resolve_bipolar_structures(graph, blocks, kinds=("bipolar_diode",))
        elif levels == (2,):
            bias.resolve_bias_blocks(graph, blocks)
            hl2.resolve_hl2_blocks(graph, blocks)
            bias.prune_irrelevant(blocks)
            bias.resolve_mirror_candidates(graph, blocks)
            mirror_bias.resolve_mirror_biases(graph, blocks)
            passives.resolve_passive_paths(graph, blocks)
            resistive.resolve_resistor_coupled_inputs(graph, blocks)
            feedback.resolve_feedback_geometry(graph, blocks)
            switching.resolve_switching_geometry(graph, blocks)
            logic.resolve_logic_blocks(graph, blocks)
            bipolar.resolve_bipolar_structures(graph, blocks,
                kinds=("bipolar_mirror_geometry", "bipolar_shared_emitter_pair"))
        else:
            # Keep the former stage substep sequence explicit as well.
            from netlist_decomposition import context, regulators, signal_paths
            pairs = hl2.pair_views(blocks)
            units = hl2.unit_views(blocks, pairs)
            tcs = stages._transconductances(blocks, pairs, units)
            stacks = stages._stack_views(graph, blocks)
            currents = blocks.of_kind("current_mirror_branch")
            supported = hl2.pair_views(blocks, "differential_input")
            other_inputs = frozenset().union(*(p.members for p in supported))
            for tc in tcs:
                stages._load(graph, blocks, stacks, tc, other_inputs)
                stages._stage_bias(blocks, currents, tc)
            stages._follower_stages(graph, blocks, currents)
            found = []
            stages._noninverting_stages(blocks, found)
            stages._inverting_stages(graph, blocks, found)
            stages._circuit_bias(blocks, found)
            stages._capacitors(graph, blocks, found)
            stages._supported_stages(graph, blocks, stacks)
            stages._resistor_supported_stages(graph, blocks, stacks)
            signal_paths.resolve_signal_paths(graph, blocks)
            stages._stage_resistor_attachments(blocks)
            regulators.resolve_output_relations(graph, blocks)
            context.resolve_control_context(graph, blocks)
            controlled_sources.resolve_controlled_sources(graph, blocks)
            feedback.resolve_feedback_relations(graph, blocks)
            switching.resolve_switching_relations(graph, blocks)
            current_transfer.resolve_current_transfer_relations(graph, blocks)
            compound_bias.resolve_compound_bias(graph, blocks)
            output_composition.resolve_output_compositions(graph, blocks)
    return tuple(t for t in blocks if t.level is None or t.level <= max_level)


@pytest.mark.parametrize("level", (1, 2, 3, 4))
def test_exact_prior_findings_and_intermediate_replay(level):
    c = circuit()
    result = run_decomposition(c, max_level=level, **RAILS)
    assert result.tags == legacy_recognition(c, level)
    assert result.tags == decompose(c, max_level=level, **RAILS)
    assert replay_passes(result.passes) == result.all_tags
    assert result.tags_after(result.passes[-1].name) == result.all_tags
    assert c == circuit()
    assert json.loads(json.dumps(result.to_dict()))["max_level"] == level


def test_explicit_stop_preserves_partial_completion_and_unexamined_stages():
    c = circuit()
    partial = run_decomposition(c, stop_after="mirror_bias", **RAILS)
    full = run_decomposition(c, **RAILS)
    assert partial.all_tags == full.tags_after("mirror_bias")
    assert partial.completed_levels == (1,)
    assert partial.passes[-1].name == "mirror_bias"
    assert any(t.kind == "current_mirror_bias" for t in partial.tags)
    assert not any(t.kind == "amplification_stage" for t in partial.tags)
    with pytest.raises(ValueError, match="was not run"):
        partial.tags_after("stage_core")
    with pytest.raises(ValueError, match="absent"):
        run_decomposition(c, max_level=1, stop_after="mirror_bias", **RAILS)


def test_taxonomy_view_keeps_complete_stage_computation():
    result = run_decomposition(circuit(), max_level=3, **RAILS)
    assert result.completed_levels == (1, 2, 3, 4)
    assert any(t.level == 4 for t in result.all_tags)
    assert all(t.level is None or t.level <= 3 for t in result.tags)


def test_bad_plan_fails_before_any_callback():
    called = []
    probe = RecognitionPass("probe", "classify", ("missing",),
                            lambda *args: called.append(True), "test.probe")
    with pytest.raises(ValueError, match="requires earlier"):
        run_passes(CircuitGraph(circuit()), passes=(probe,))
    assert called == []
    with pytest.raises(ValueError, match="Duplicate"):
        validate_passes((replace(probe, requires=()), replace(probe, requires=())))
    schedule = list(RECOGNITION_PASSES)
    i = next(i for i, p in enumerate(schedule) if p.name == "mirror_pruning")
    schedule[i], schedule[i + 1] = schedule[i + 1], schedule[i]
    with pytest.raises(ValueError, match="requires earlier"):
        validate_passes(schedule)


def test_no_findings_still_records_completed_computations():
    c = replace(circuit(), devices=())
    result = run_decomposition(c, **RAILS)
    assert not result.tags
    assert tuple(r.name for r in result.passes) == tuple(p.name for p in RECOGNITION_PASSES)
    assert result.completed_levels == (1, 2, 3, 4)


def test_pruning_keeps_removed_evidence_and_exact_prior_snapshot():
    from netlist_decomposition.bias import prune_irrelevant
    def emit(graph, blocks, rules):
        for names in (("MREF",), ("MREF", "MTAIL")):
            blocks.add(BlockCandidate("voltage_bias", frozenset(names)), rule="fixture")
    seed = RecognitionPass("seed", "structure", (), emit, "fixture.seed")
    prune = RecognitionPass("prune", "structure", ("seed",),
                            lambda graph, blocks, rules: prune_irrelevant(blocks),
                            "bias.prune_irrelevant", effect="rewrite", completes=(2,))
    result = run_passes(CircuitGraph(circuit()), passes=(seed, prune))
    assert len(result.tags_after("seed")) == 2
    assert len(result.all_tags) == len(result.passes[-1].removed) == 1
    assert result.passes[-1].removed[0].members == frozenset({"MREF"})
    assert replay_passes(result.passes) == result.all_tags
    with pytest.raises(ValueError, match="Additive"):
        run_passes(CircuitGraph(circuit()), passes=(seed, replace(prune, effect="add")))


def test_completed_level_cannot_gain_findings_in_a_later_pass():
    seed = RecognitionPass("freeze", "classify", (), lambda *args: None,
                           "fixture.freeze", completes=(1,))
    def emit(graph, blocks, rules):
        blocks.add(BlockCandidate("normal_transistor", frozenset({"MTAIL"})), rule="fixture")
    bad = RecognitionPass("late", "structure", ("freeze",), emit, "fixture.late")
    with pytest.raises(ValueError, match="completed taxonomy"):
        run_passes(CircuitGraph(circuit()), passes=(seed, bad))


def test_legacy_composition_entry_points_use_the_same_schedule():
    c = circuit()
    graph, blocks = CircuitGraph(c, **RAILS), BlockIndex()
    for phase in COMPOSITION_PASSES:
        phase.run(graph, blocks, DEFAULT_RULES)
    assert blocks.as_tuple() == run_decomposition(c, **RAILS).all_tags


def test_analysis_saves_pass_history_without_inventing_it_for_supplied_tags(tmp_path):
    c = circuit()
    fresh = analyze_circuit(c, include_logic=False, **RAILS)
    assert replay_passes(fresh.recognition_runs) == fresh.tags
    target = tmp_path / "analysis.json"
    save_analysis(fresh, target)
    assert load_analysis(target) == fresh
    supplied = analyze_circuit(c, tags=fresh.tags, include_logic=False, **RAILS)
    assert supplied.tags == fresh.tags
    assert supplied.recognition_runs == ()
    payload = json.loads(target.read_text())
    payload.pop("recognition_runs")
    target.write_text(json.dumps(payload))
    assert load_analysis(target).recognition_runs == ()
    with pytest.raises(ValueError, match="history differs"):
        replace(fresh, tags=fresh.tags[:-1])
