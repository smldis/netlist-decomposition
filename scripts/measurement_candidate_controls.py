"""Standalone authored controls for reviewable measurement-option selection.

Fabricated BlockTags exercise the selection boundary independently of ongoing
recognition changes. No circuit parsing, simulation, network or pytest is used.
"""

from __future__ import annotations

import argparse
from dataclasses import FrozenInstanceError, replace
import hashlib
import json
from pathlib import Path
import sys

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))

from netlist_decomposition.engine import BlockTag  # noqa: E402
from netlist_decomposition.measurements import MeasurementCandidate, measurement_candidates  # noqa: E402


def tag(kind, nets, identity=None, properties=()):
    return BlockTag(identity or f"{kind}:1", kind, frozenset({"M1", "M2", "ML", "MT"}),
                    (), tuple(nets), tuple(properties), "Authored selection fixture", 4)


def encoded(tags):
    return json.dumps([c.to_dict() for c in measurement_candidates(tags)], sort_keys=True)


def run():
    checks = []

    def check(name, passed):
        checks.append({"name": name, "passed": bool(passed)})

    bindings = (("in_1", "left"), ("in_2", "right"), ("out_1", "branch_a"), ("out_2", "branch_b"))
    stage = tag("amplification_stage", bindings, "amplification_stage:17")
    options = measurement_candidates((stage,))
    check("differential_options", {c.measurement for c in options}
          == {"dc_transfer", "small_signal_differential_response"})
    check("both_outputs_and_original_polarity_labels_survive", len(options) == 2
          and all(dict(c.bindings) == dict(bindings) for c in options))
    check("output_choice_remains_unresolved", bool(options)
          and all(any("Output selection or combination and polarity" in u for u in c.unresolved) for c in options))
    check("original_evidence_ids_only", bool(options)
          and all(c.evidence == (stage.id,) and c.basis == stage.kind for c in options))

    inferred_nets = bindings + (("current_input_1", "tail"), ("control_1_1", "clock"),
                               ("current_input_2", "external_feed"), ("control_2_1", "floating_control"))
    inferred = tag("amplification_stage_candidate", inferred_nets, properties=(
        ("recognition", "automatic_current_path"), ("operation", "unresolved")))
    candidates = measurement_candidates((inferred,))
    check("inferred_basis_and_all_feed_control_bindings_survive", len(candidates) == 2
          and all(c.basis == inferred.kind and dict(c.bindings) == dict(inferred_nets) for c in candidates))
    check("drives_and_operating_mode_remain_required", bool(candidates) and all(
        all(any(term in u for u in c.unresolved) for term in
            ("operating mode", "operating point", "waveforms", "Load", "acceptance criteria")) for c in candidates))
    check("same_options_for_comparator_named_nets", {c.measurement for c in candidates}
          == {c.measurement for c in options})

    single_nets = (("in_1", "upstream_output"), ("out_1", "downstream_output"))
    single = replace(stage, id="amplification_stage:23", nets=single_nets)
    single_options = measurement_candidates((single,))
    check("single_input_stage_has_transfer_not_differential_options", len(single_options) == 2
          and {c.measurement for c in single_options} == {"dc_transfer", "small_signal_transfer_response"})
    check("single_input_stage_preserves_evidence_and_bindings", bool(single_options) and all(
        c.evidence == (single.id,) and c.basis == single.kind and dict(c.bindings) == dict(single_nets)
        for c in single_options))
    path_nets = single_nets + (("mirror_reference", "reference_drain"), ("mirror_input", "upstream_output"),
                              ("mirror_output", "branch_output"), ("control_1_1", "clock"),
                              ("current_input_1", "path_return"), ("out_2", "alternate_output"))
    single_candidate = tag("amplification_stage_candidate", path_nets, "amplification_stage_candidate:9",
                           (("operation", "unresolved"), ("recognition", "mirror_signal_path")))
    path_options = measurement_candidates((single_candidate,))
    check("single_input_candidate_keeps_every_mirror_path_control_and_output", len(path_options) == 2
          and all(c.basis == single_candidate.kind and c.evidence == (single_candidate.id,)
                  and dict(c.bindings) == dict(path_nets) for c in path_options))
    check("single_input_candidate_preserves_mode_polarity_gain_and_path_uncertainty", bool(path_options) and all(
        all(any(term in u for u in c.unresolved) for term in
            ("operating mode", "polarity and gain remain unresolved", "mirror or direct signal paths"))
        for c in path_options))
    same_interface_candidate = replace(single_candidate, nets=single_nets)
    check("same_single_input_interface_does_not_collapse_exact_and_candidate_basis",
          len(measurement_candidates((single, same_interface_candidate))) == 4)

    mirror_nets = (("bias", "reference"), ("common_source", "supply"), ("output", "branch"))
    mirror = tag("current_mirror_block", mirror_nets)
    possible_mirror = tag("current_mirror_block_candidate", mirror_nets, properties=(("operation", "unresolved"),))
    mirrors = measurement_candidates((mirror, possible_mirror))
    check("mirror_exact_and_candidate_evidence_remain_distinct", len(mirrors) == 2
          and {c.basis for c in mirrors} == {mirror.kind, possible_mirror.kind}
          and all(c.measurement == "current_transfer_compliance" and dict(c.bindings) == dict(mirror_nets)
                  and c.evidence == (f"{c.basis}:1",) for c in mirrors))
    check("mirror_compliance_and_current_values_unresolved", bool(mirrors) and all(
        any("compliance definition" in u for u in c.unresolved)
        and any("no fixed-current assumption" in u for u in c.unresolved) for c in mirrors))

    follower = tag("source_follower_stage", (("input", "drive"), ("output", "out"), ("rail", "vdd")))
    buffers = measurement_candidates((follower,))
    check("buffer_transfer_preserves_rail_and_requires_load", len(buffers) == 1
          and buffers[0].measurement == "buffer_transfer" and dict(buffers[0].bindings) == dict(follower.nets)
          and any("Load" in u for u in buffers[0].unresolved))
    regulator_names = {"load_regulation", "line_regulation", "dropout_voltage", "load_step_response", "loop_response"}
    regulator_nets = (("supply", "vin"), ("output", "vout"), ("feedback", "vout"),
                      ("reference", "vref"), ("control", "pass_gate"), ("return", "0"),
                      ("control_1_1", "unresolved_bias"), ("current_input_1", "tail"))
    regulator = tag("regulator_loop_candidate", regulator_nets, properties=(("operation", "unresolved"),))
    regulator_options = measurement_candidates((regulator,))
    check("direct_feedback_candidate_offers_five_review_options", len(regulator_options) == 5
          and {c.measurement for c in regulator_options} == regulator_names)
    check("regulator_candidate_preserves_all_bindings_and_original_evidence", bool(regulator_options) and all(
        c.basis == regulator.kind and c.evidence == (regulator.id,) and dict(c.bindings) == dict(regulator_nets)
        for c in regulator_options))
    divider = replace(regulator, id="regulator_loop_candidate:2",
                      nets=tuple((name, "divided_output" if name == "feedback" else net) for name, net in regulator_nets))
    check("resistive_feedback_interface_remains_distinct", len(measurement_candidates((divider,))) == 5
          and all(dict(c.bindings)["feedback"] == "divided_output" for c in measurement_candidates((divider,))))
    rail_references = [replace(regulator, id=f"regulator_loop_candidate:rail_{rail}",
                               nets=tuple((name, rail if name == "reference" else net) for name, net in regulator_nets))
                       for rail in ("vin", "0")]
    check("rail_referenced_targets_preserve_bindings_without_selecting_level", all(
        len(measurement_candidates((r,))) == 5 and all(dict(c.bindings) == dict(r.nets)
                                                    for c in measurement_candidates((r,))) for r in rail_references))
    check("regulator_function_sign_stability_sweep_loading_and_criteria_unresolved", bool(regulator_options) and all(
        all(any(term in u for u in c.unresolved) for term in
            ("Intended regulator function", "Feedback sign", "operating mode", "stability remain unresolved",
             "bias and reference behavior under supply sweeps", "capacitance, ESR", "settling windows", "acceptance criteria"))
        for c in regulator_options))
    loop_options = [c for c in regulator_options if c.measurement == "loop_response"]
    check("loop_response_requires_reviewed_injection_without_automatic_cut", len(loop_options) == 1
          and any("Reviewed loop-injection" in u and "DC operating point" in u and "no automatic loop cut" in u
                  for u in loop_options[0].unresolved))
    required = ("supply", "output", "feedback", "reference", "control", "return")
    malformed = [replace(regulator, nets=tuple((name, net) for name, net in regulator_nets if name != missing))
                 for missing in required]
    malformed += [replace(regulator, nets=tuple((name, "" if name == empty else net) for name, net in regulator_nets))
                  for empty in required]
    malformed += [replace(regulator, nets=tuple((name, "vout" if name == collapsed else net) for name, net in regulator_nets))
                  for collapsed in ("supply", "reference", "control", "return")]
    malformed += [replace(regulator, nets=tuple((name, bad if name == "feedback" else net) for name, net in regulator_nets))
                  for bad in ("vin", "vref", "pass_gate", "0")]
    malformed += [replace(regulator, nets=tuple((name, dict(regulator_nets)[other] if name == role else net)
                                               for name, net in regulator_nets))
                  for role, other in (("supply", "return"), ("control", "supply"),
                                      ("control", "return"), ("control", "reference"))]
    malformed.append(replace(regulator, nets=regulator_nets + (("supply", "contradictory_supply"),)))
    check("regulator_malformed_missing_empty_conflicting_or_collapsed_interfaces_abstain",
          not measurement_candidates(malformed))
    pass_only = replace(regulator, kind="pass_device_candidate", id="pass_device_candidate:1")
    check("pass_device_alone_never_promoted_to_regulator_measurement", not measurement_candidates((pass_only,)))
    check("pass_and_open_amplifier_do_not_fabricate_a_loop", all(
        c.measurement not in regulator_names for c in measurement_candidates((pass_only, stage))))
    loop_duplicate = replace(regulator, id="regulator_loop_candidate:3", nets=tuple(reversed(regulator_nets)))
    merged_loops = measurement_candidates((regulator, loop_duplicate, regulator))
    check("regulator_duplicates_merge_only_original_evidence", len(merged_loops) == 5
          and all(c.evidence == (regulator.id, loop_duplicate.id) for c in merged_loops))
    unsupported = tuple(tag(kind, inferred_nets) for kind in (
        "differential_pair", "tail_current_path", "normal_transistor", "load_capacitor", "cross_coupled_pair"))
    check("unsupported_structures_do_not_fabricate_benches", not measurement_candidates(unsupported))
    incomplete = (replace(stage, nets=bindings[1:]), replace(stage, nets=bindings[:2]),
                  replace(mirror, nets=mirror_nets[:2]), replace(follower, nets=(("input", "drive"),)),
                  replace(single, nets=(("in_1", "drive"),)),
                  replace(single, nets=(("in_1", "drive"), ("out_2", "alternate"))),
                  replace(single, nets=single_nets + (("in_2", ""),)),
                  replace(single, nets=single_nets + (("in_2", "upstream_output"),)))
    check("incomplete_interfaces_abstain", not measurement_candidates(incomplete))
    check("empty_input_abstains", not measurement_candidates(()))
    duplicate = replace(stage, id="amplification_stage:21", nets=tuple(reversed(bindings)))
    combined = measurement_candidates((duplicate, stage, stage))
    check("duplicates_merge_without_duplicate_or_invented_evidence", len(combined) == 2
          and all(c.evidence == (stage.id, duplicate.id) for c in combined))
    mixed = (stage, inferred, mirror, possible_mirror, follower, duplicate, single, single_candidate)
    permuted = tuple(replace(t, nets=tuple(reversed(t.nets))) for t in reversed(mixed))
    check("ordering_and_json_projection_deterministic", encoded(mixed + (regulator, divider))
          == encoded((replace(divider, nets=tuple(reversed(divider.nets))), regulator) + permuted))
    check("no_ldo_dropout_or_stability_option_without_roles", all(
        c.measurement not in regulator_names
        for c in measurement_candidates(mixed)))
    immutable = False
    try:
        options[0].measurement = "unsupported"
    except FrozenInstanceError:
        immutable = True
    check("records_are_frozen", immutable)
    projection = options[0].to_dict()
    projection["bindings"].clear()
    check("serialized_projection_does_not_mutate_record", bool(options[0].bindings))

    # Context fixtures intentionally contain devices outside the option's
    # members. The consumer must preserve those facts without taking ownership.
    def control(stage_id, identity, net="bias"):
        return BlockTag(identity, "stage_control_context", frozenset({"ML"}),
                        (("controlled_devices", ("ML",)), ("diode_connected_devices", ()),
                         ("attached_devices", ("ML", "Xdrive")),
                         ("unresolved_neighbors", ("Xdrive",))),
                        (("control", net),),
                        (("stage_tag", stage_id), ("scope", "port"),
                         ("connection", "connected"), ("rail", "none"),
                         ("operation", "unresolved")), "Authored literal context", 5)

    stage_control = control(stage.id, "stage_control_context:1")
    stage_rail = BlockTag("control_rail_connection:1", "control_rail_connection", frozenset({"Mswitch"}),
                         (("device", ("Mswitch",)),),
                         (("control", "bias"), ("rail", "vdd"), ("gate", "mode")),
                         (("stage_tag", stage.id), ("control_context_tag", stage_control.id),
                          ("control_terminal", "d"), ("rail_terminal", "s"),
                          ("rail_kind", "high"), ("operation", "unresolved")),
                         "Authored channel incidence", 5)
    inferred_control = control(inferred.id, "stage_control_context:2", "clock")
    single_control = control(single.id, "stage_control_context:3", "load_bias")
    path_control = control(single_candidate.id, "stage_control_context:4", "mirror_gate")
    unrelated_control = control("amplification_stage:unrelated", "stage_control_context:5", "bias")
    diode_control = replace(stage_control, id="stage_control_context:6",
                            nets=(("control", "branch_a"),),
                            roles=(("controlled_devices", ("ML",)), ("diode_connected_devices", ("ML",)),
                                   ("attached_devices", ("ML",)), ("unresolved_neighbors", ())))
    represented = BlockTag("unresolved_device_context:1", "unresolved_device_context", frozenset({"Xdrive"}),
                           (("device", ("Xdrive",)),), (("a", "bias"), ("b", "vdd")),
                           (("scope", "circuit"), ("location", "represented"), ("device_type", "unresolved"),
                            ("cell", "unknown_cell"), ("association_basis", "shared_nonrail_incidence"),
                            ("stage_1_tag", stage.id)), "Authored boundary context", 5)
    unlocated = replace(represented, id="unresolved_device_context:2", members=frozenset({"Xunknown"}),
                        roles=(("device", ("Xunknown",)),), nets=(),
                        properties=(("scope", "circuit"), ("location", "unlocated"),
                                    ("device_type", "unresolved"), ("cell", "unknown_cell")))
    rail_only = replace(represented, id="unresolved_device_context:3", nets=(("p", "vdd"), ("n", "0")),
                        properties=(("scope", "circuit"), ("location", "represented"),
                                    ("device_type", "unresolved")))
    unrelated_boundary = replace(represented, id="unresolved_device_context:4",
                                 properties=tuple((key, "amplification_stage:unrelated" if key == "stage_1_tag" else value)
                                                  for key, value in represented.properties))
    contexts = (stage_control, stage_rail, inferred_control, single_control, path_control,
                unrelated_control, diode_control, represented, unlocated, rail_only, unrelated_boundary)

    def context_ids(option):
        return {context.id for context in option.context}

    contextual = measurement_candidates((stage,) + contexts)
    expected_context = {stage_control.id, stage_rail.id, diode_control.id, represented.id, unlocated.id}
    check("stage_selects_only_explicitly_related_and_unlocated_context", len(contextual) == 2
          and all(context_ids(c) == expected_context for c in contextual))
    check("context_does_not_change_measurement_basis_evidence_members_or_bindings", all(
        (after.measurement, after.basis, after.evidence, after.members, after.bindings)
        == (before.measurement, before.basis, before.evidence, before.members, before.bindings)
        for before, after in zip(options, contextual, strict=True)))
    check("context_requirements_append_without_losing_original_requirements", all(
        after.unresolved[:len(before.unresolved)] == before.unresolved
        for before, after in zip(options, contextual, strict=True)))
    check("represented_control_drive_and_state_remain_unresolved", all(
        any("Drive values and operating states" in u and "do not establish control purpose" in u for u in c.unresolved)
        for c in contextual))
    check("represented_unknown_behavior_and_unlocated_global_uncertainty_are_distinct", all(
        any("incident to selected stage nets" in u for u in c.unresolved)
        and any("circuit-wide uncertainty" in u and "connection to this measurement is unknown" in u for u in c.unresolved)
        for c in contextual))
    check("self_diode_and_output_coincidence_context_are_not_discarded", all(
        any(t.id == diode_control.id and t.roles == diode_control.roles
            and t.nets == diode_control.nets for t in c.context) for c in contextual))
    check("context_references_preserve_original_stage_and_context_ids", all(
        any(t.id == stage_rail.id and dict(t.properties)["stage_tag"] == stage.id
            and dict(t.properties)["control_context_tag"] == stage_control.id for t in c.context)
        for c in contextual))
    check("candidate_stage_selects_own_context_without_family_filter", all(
        context_ids(c) == {inferred_control.id, unlocated.id}
        for c in measurement_candidates((inferred,) + contexts)))
    stage_with_ancestor_metadata = replace(single, properties=(("driver_tag", stage.id),))
    check("ordinary_single_stage_options_do_not_inherit_ancestor_context", all(
        context_ids(c) == {single_control.id, unlocated.id}
        for c in measurement_candidates((stage_with_ancestor_metadata,) + contexts)))
    check("unrelated_context_does_not_attach_by_control_net_spelling", all(
        unrelated_control.id not in context_ids(c) for c in contextual))
    check("rail_only_and_unrelated_represented_devices_have_no_local_ownership", all(
        not context_ids(c) & {rail_only.id, unrelated_boundary.id} for c in contextual))
    misleading_refs = replace(represented, id="unresolved_device_context:5", properties=(
        ("scope", "circuit"), ("location", "represented"),
        ("stage_hint_tag", stage.id), ("stage_path_1_tag", stage.id)))
    check("represented_boundary_requires_numeric_stage_reference", all(
        not c.context for c in measurement_candidates((stage, misleading_refs))))
    wrong_scope = replace(unlocated, properties=(("scope", "stage"), ("location", "unlocated")))
    check("unlocated_uncertainty_requires_circuit_scope", all(
        not c.context for c in measurement_candidates((stage, wrong_scope))))
    check("context_only_input_never_creates_measurement_options", not measurement_candidates(contexts))
    check("unlocated_context_does_not_repair_incomplete_interface", not measurement_candidates(incomplete + (unlocated,)))
    other_options = measurement_candidates((mirror, possible_mirror, follower) + contexts)
    check("mirror_and_follower_options_receive_only_unlocated_global_context", len(other_options) == 3
          and all(context_ids(c) == {unlocated.id} for c in other_options))
    check("unlocated_context_never_enlarges_mirror_or_follower_members", all(
        "Xunknown" not in c.members and unlocated.id not in c.evidence for c in other_options))

    loop_with_refs = replace(regulator, properties=regulator.properties + (
        ("root_stage_tag", stage.id), ("stage_path_1_tag", stage.id),
        ("stage_path_2_tag", single.id), ("driver_tag", single_candidate.id),
        ("stage_path_hint_tag", "amplification_stage:unrelated")))
    contextual_loops = measurement_candidates((loop_with_refs,) + contexts)
    loop_context = expected_context | {single_control.id, path_control.id}
    check("regulator_uses_root_driver_and_every_numeric_route_stage", len(contextual_loops) == 5
          and all(context_ids(c) == loop_context for c in contextual_loops))
    check("regulator_context_does_not_change_original_loop_bindings_or_evidence", all(
        c.bindings == tuple(sorted(regulator_nets)) and c.evidence == (regulator.id,)
        and c.members == regulator.members for c in contextual_loops))
    alternate_loop = replace(loop_duplicate, properties=(("root_stage_tag", inferred.id),))
    merged_context_loops = measurement_candidates((loop_with_refs, alternate_loop) + contexts)
    check("equivalent_loop_origins_union_context_for_alternative_stage_paths", len(merged_context_loops) == 5
          and all(context_ids(c) == loop_context | {inferred_control.id}
                  and c.evidence == (regulator.id, alternate_loop.id) for c in merged_context_loops))
    duplicate_control = control(duplicate.id, "stage_control_context:7", "alternative_bias")
    check("equivalent_stage_origins_union_their_explicit_context", all(
        context_ids(c) == {stage_control.id, duplicate_control.id}
        and c.evidence == (stage.id, duplicate.id)
        for c in measurement_candidates((stage, duplicate, stage_control, duplicate_control))))
    check("duplicate_context_ids_are_retained_once", all(
        len(c.context) == len(context_ids(c)) == len(expected_context)
        for c in measurement_candidates((stage,) + contexts + contexts)))
    full_input = mixed + (loop_with_refs, divider) + contexts
    reversed_input = tuple(replace(t, nets=tuple(reversed(t.nets))) for t in reversed(full_input))
    check("context_and_measurement_projection_ignore_tag_and_net_tuple_order", encoded(full_input) == encoded(reversed_input))
    check("generator_input_preserves_context_and_origin_options", encoded(iter(full_input)) == encoded(full_input))
    check("all_existing_interfaces_and_bases_survive_context_addition", {
        (c.measurement, c.basis, c.evidence, c.members, c.bindings)
        for c in measurement_candidates(mixed + (loop_with_refs, divider))
    } == {
        (c.measurement, c.basis, c.evidence, c.members, c.bindings)
        for c in measurement_candidates(full_input)
    })
    first_contextual = contextual[0]
    fresh_projection = first_contextual.to_dict()
    expected_projection = first_contextual.to_dict()
    serialized_rail = next(t for t in fresh_projection["context"] if t["id"] == stage_rail.id)
    check("context_serialization_preserves_all_block_tag_fields", serialized_rail == {
        "id": stage_rail.id, "kind": stage_rail.kind, "members": sorted(stage_rail.members),
        "roles": [[role, list(devices)] for role, devices in stage_rail.roles],
        "nets": [list(net) for net in sorted(stage_rail.nets)],
        "properties": [list(prop) for prop in stage_rail.properties],
        "rule": stage_rail.rule, "level": stage_rail.level,
    })
    serialized_rail["members"].clear()
    serialized_rail["roles"][0][1].append("invented")
    serialized_rail["nets"][0][1] = "invented"
    serialized_rail["properties"][0][1] = "invented"
    fresh_projection["context"].clear()
    check("nested_context_serialization_is_fresh_and_cannot_mutate_record",
          first_contextual.to_dict() == expected_projection and stage_rail.roles == (("device", ("Mswitch",)),))
    frozen_context = []
    for obj, attr, value in ((first_contextual, "context", ()), (first_contextual.context[0], "nets", ())):
        try:
            setattr(obj, attr, value)
            frozen_context.append(False)
        except FrozenInstanceError:
            frozen_context.append(True)
    check("context_tuple_and_contained_tags_are_immutable", all(frozen_context)
          and isinstance(first_contextual.context, tuple))
    legacy = MeasurementCandidate("example", "example", (), frozenset(), (), ())
    check("six_argument_constructor_remains_compatible_with_empty_context", legacy.context == ()
          and legacy.to_dict()["context"] == [])
    sources = [Path(__file__), UNIT / "src/netlist_decomposition/measurements.py",
               UNIT / "src/netlist_decomposition/engine.py"]
    return {"scope": "Authored selection controls over BlockTag fixtures; no bench execution or qualification",
            "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
            "examples": [c.to_dict() for c in measurement_candidates(full_input)], "checks": checks,
            "passed": sum(c["passed"] for c in checks), "total": len(checks)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"{result['passed']}/{result['total']} measurement-selection controls pass; {args.output}")
    return 0 if result["passed"] == result["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
