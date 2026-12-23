"""Machine-readable functional-block dependency catalog.

Hierarchy levels are tagging sets (the taxonomy in Abel et al. Figure 15),
whereas composition passes describe recognition order (Section 7).  The catalog
keeps those axes separate and is the source for the generated Markdown table.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from netlist_decomposition.engine import COMPOSITION_PASSES, KIND_LEVELS
from netlist_decomposition.pipeline import RECOGNITION_PASSES, validate_passes


EXTERNAL_INPUTS = {
    "canonical_device": "Canonical devices and their named terminal nets",
    "canonical_ports": "Declared circuit pins; no inferred direction or electrical role",
    "declared_supply_nets": "Caller-declared VDD and VSS net sets",
    "reviewed_library_contract": "Exact digital-library occurrence interface and reviewed function authority",
}


@dataclass(frozen=True)
class Dependency:
    kind: str
    use: str


@dataclass(frozen=True)
class BlockRuleDependency:
    """One producer, assigned to a composition pass and tagging-set kind."""

    rule: str
    produces: str
    composition_pass: str
    implementation: str
    dependencies: tuple[Dependency, ...]
    status: str = "exact"


def _rule(
    rule: str,
    produces: str,
    composition_pass: str,
    implementation: str,
    *dependencies: tuple[str, str],
    status: str = "exact",
) -> BlockRuleDependency:
    return BlockRuleDependency(
        rule,
        produces,
        composition_pass,
        implementation,
        tuple(Dependency(*item) for item in dependencies),
        status,
    )


BLOCK_RULE_DEPENDENCIES = (
    _rule("Native voltage-controlled source interface", "voltage_controlled_transfer", "stages",
          "controlled_sources.resolve_controlled_sources",
          ("canonical_device", "exact VCVS/VCCS control/output pairs and literal gain; known zero excluded"),
          status="extension"),
    _rule("Reviewed digital library boundary", "known_digital_cell", "classify",
          "digital_frontend.digital_front_candidates", ("reviewed_library_contract", "preidentify exact cells before transistor matching"),
          ("canonical_device", "preserve all occurrence ports as an analog boundary"), status="extension"),
    _rule("Bipolar local terminal geometry", "bipolar_diode", "classify",
          "bipolar.resolve_bipolar_structures", ("canonical_device", "known polarity and exact collector/base tie"), status="extension"),
    _rule("Bipolar local terminal geometry", "bipolar_mirror_geometry", "structure",
          "bipolar.resolve_bipolar_structures", ("canonical_device", "same-polarity base/emitter sharing and diode reference"), status="extension"),
    _rule("Bipolar local terminal geometry", "bipolar_shared_emitter_pair", "structure",
          "bipolar.resolve_bipolar_structures", ("canonical_device", "normal same-polarity devices, distinct bases/collectors and shared nonrail emitter"),
          ("declared_supply_nets", "exclude shared emitter on a rail"), status="extension"),
    _rule("Compound reference and branch-control geometry", "coupled_gate_source_reference", "stages",
          "compound_bias.resolve_compound_bias", ("current_mirror_block", "reference/output relationship when strict"),
          ("current_mirror_block_candidate", "reference/output relationship when structurally supported"),
          ("canonical_device", "exact diode and consumer terminal attachments"), status="extension"),
    _rule("Compound reference and branch-control geometry", "multi_reference_controlled_stacks", "stages",
          "compound_bias.resolve_compound_bias", ("transistor_stack", "paired two-device branches"),
          ("canonical_device", "three exact diode reference connections"), status="extension"),
    _rule("Analog output feed and driver incidence", "complementary_source_output_pair", "stages",
          "output_composition.resolve_output_compositions", ("transistor_stack", "opposite-polarity common-source outputs and oriented drain paths"),
          ("declared_supply_nets", "exact upper drain endpoints"), status="extension"),
    _rule("Analog output feed and driver incidence", "source_output_gate_feed", "stages",
          "output_composition.resolve_output_compositions", ("complementary_source_output_pair", "exact controlled member gate"),
          ("canonical_device", "separate resistor and capacitor attachments"), status="extension"),
    _rule("Analog output feed and driver incidence", "paired_source_output_network", "stages",
          "output_composition.resolve_output_compositions", ("complementary_source_output_pair", "two disjoint output cores"),
          ("source_output_gate_feed", "corresponding gate feed interfaces"), status="extension"),
    _rule(
        "Analog output feed and driver incidence", "source_output_feedback_feed", "stages",
        "output_composition.resolve_output_compositions",
        ("source_output_local_feedback", "exact local source-output feedback core"),
        ("transistor_stack", "disjoint oriented opposite-polarity rail-to-feedback-node feed"),
        ("current_mirror_branch", "complete feed-segment evidence when present"),
        ("current_mirror_block", "complete feed-segment evidence when present"),
        ("current_mirror_block_candidate", "literal feed-segment evidence when present"),
        status="extension",
    ),
    _rule(
        "Analog output feed and driver incidence", "dual_control_output_pair", "stages",
        "output_composition.resolve_output_compositions",
        ("canonical_device", "opposite normal MOS, common nonrail drain, distinct nonrail gates"),
        ("declared_supply_nets", "opposite unambiguous channel source rails"), status="extension",
    ),
    _rule(
        "Analog output feed and driver incidence", "output_pair_stage_connection", "stages",
        "output_composition.resolve_output_compositions",
        ("dual_control_output_pair", "exact branch control gate"),
        ("amplification_stage", "literal represented stage output when present"),
        ("amplification_stage_candidate", "literal supported stage output when present"), status="extension",
    ),
    _rule(
        "Analog output feed and driver incidence", "stage_driven_output_pair", "stages",
        "output_composition.resolve_output_compositions",
        ("dual_control_output_pair", "same pair and common output"),
        ("output_pair_stage_connection", "complete two-control provenance without independent-drive claim"),
        status="extension",
    ),
    _rule(
        "Oriented current-transfer branch", "current_transfer_branch", "stages",
        "current_transfer.resolve_current_transfer_relations",
        ("resistor_coupled_input", "one exact input drain and source branch"),
        ("canonical_device", "same-polarity upper pair with shared source on that drain"),
        ("declared_supply_nets", "current junction is nonrail"), status="extension",
    ),
    _rule(
        "Resistor-coupled current-transfer composition", "resistor_coupled_current_transfer", "stages",
        "current_transfer.resolve_current_transfer_relations",
        ("current_transfer_branch", "two disjoint corresponding branches"),
        ("resistor_coupled_input_path", "complete branch-specific feeds disjoint from both cores and each other"),
        status="extension",
    ),
    _rule(
        "Current-transfer resistor attachment", "current_transfer_resistor_attachment", "stages",
        "current_transfer.resolve_current_transfer_relations",
        ("current_transfer_branch", "each upper drain remains separately identified"),
        ("rail_connected_resistor", "literal primitive resistor orientation and rail class"), status="extension",
    ),
    _rule(
        "Primitive resistor to declared rail", "rail_connected_resistor", "structure",
        "passives.resolve_passive_paths",
        ("canonical_device", "complete primitive resistor terminals"),
        ("declared_supply_nets", "exact rail endpoint and classification"), status="extension",
    ),
    _rule(
        "Resistor-coupled input geometry", "resistor_coupled_input", "structure",
        "resistive.resolve_resistor_coupled_inputs",
        ("canonical_device", "normal same-polarity input devices and one literal source resistor"),
        ("declared_supply_nets", "exclude rail-connected sources"), status="extension",
    ),
    _rule(
        "Resistor-coupled branch feed", "resistor_coupled_input_path", "structure",
        "resistive.resolve_resistor_coupled_inputs",
        ("resistor_coupled_input", "separate source interface for each input device"),
        ("transistor_stack", "complete oriented feed path"),
        ("canonical_device", "optional primitive current source"),
        ("canonical_ports", "actual boundary terminal"), status="extension",
    ),
    _rule(
        "Complete resistor/MOS load stage", "amplification_stage_candidate", "stages",
        "stages._resistor_supported_stages",
        ("differential_input", "supported transconductance geometry"),
        ("tail_current_path", "complete disjoint feeds"),
        ("rail_connected_resistor", "per-output resistor witnesses"),
        ("transistor_stack", "optional per-output MOS load witnesses"), status="candidate",
    ),
    _rule(
        "Literal stage resistor attachment", "stage_resistor_attachment", "stages",
        "stages._stage_resistor_attachments",
        ("rail_connected_resistor", "retain literal attachment without extending stage ownership"),
        ("amplification_stage", "formal output interface"),
        ("amplification_stage_candidate", "conditional output interface"), status="extension",
    ),
    _rule(
        "Two-resistor combining subnetwork", "resistive_combining_network", "structure",
        "feedback.resolve_feedback_geometry",
        ("canonical_device", "two primitive resistors with distinct endpoints and shared junction"),
        ("declared_supply_nets", "all three nets are nonrail"),
        ("canonical_ports", "junction scope"), status="extension",
    ),
    _rule(
        "Source-output local feedback", "source_output_local_feedback", "structure",
        "feedback.resolve_feedback_geometry",
        ("canonical_device", "two normal MOS with literal source-output and drain-to-gate return"),
        ("declared_supply_nets", "polarity-matching feedback-device return"), status="extension",
    ),
    _rule(
        "Resistive network input attachment", "resistive_input_connection", "stages",
        "feedback.resolve_feedback_relations",
        ("resistive_combining_network", "junction witness"),
        ("amplification_stage", "represented input gate"),
        ("amplification_stage_candidate", "represented input gate"), status="extension",
    ),
    _rule(
        "Capacitor-mediated stage attachment", "capacitor_signal_connection", "stages",
        "feedback.resolve_feedback_relations",
        ("canonical_device", "literal primitive capacitor"),
        ("amplification_stage", "disjoint producer/consumer interfaces"),
        ("amplification_stage_candidate", "disjoint producer/consumer interfaces"), status="extension",
    ),
    _rule(
        "Complementary parallel MOS channels", "complementary_switch_channel", "structure",
        "switching.resolve_switching_geometry",
        ("canonical_device", "opposite-polarity normal devices with identical unordered channel endpoints"), status="extension",
    ),
    _rule(
        "Switch-channel capacitor attachment", "switched_capacitor_attachment", "structure",
        "switching.resolve_switching_geometry",
        ("complementary_switch_channel", "channel endpoint and controls"),
        ("canonical_device", "primitive capacitor terminal incidence"), status="extension",
    ),
    _rule(
        "Rail-fed CMOS signal geometry", "rail_fed_cmos_pair", "structure",
        "switching.resolve_switching_geometry",
        ("canonical_device", "normal complementary common-gate/common-drain devices and oriented feeds"),
        ("declared_supply_nets", "complete high and return paths"), status="extension",
    ),
    _rule(
        "CMOS signal cycle", "cmos_signal_cycle", "stages",
        "switching.resolve_switching_relations",
        ("rail_fed_cmos_pair", "simple directed cycle of disjoint signal cores"), status="extension",
    ),
    _rule(
        "Static CMOS Boolean relation", "logic_gate", "structure",
        "logic.resolve_logic_blocks",
        ("canonical_device", "complete complementary switch networks; exhaustive binary truth qualification"),
        ("declared_supply_nets", "power and well context for digital abstraction"), status="extension",
    ),
    _rule(
        "Represented stage gate context", "stage_control_context", "stages",
        "context.resolve_control_context",
        ("amplification_stage", "member gates outside declared signal inputs"),
        ("amplification_stage_candidate", "conditional member gates with unchanged stage identity"),
        ("canonical_device", "literal gate, diode and neighboring device incidence"),
        ("canonical_ports", "port versus undeclared scope"),
        ("declared_supply_nets", "rail binding without inferring fixed bias"),
        status="extension",
    ),
    _rule(
        "Literal control-to-rail MOS connection", "control_rail_connection", "stages",
        "context.resolve_control_context",
        ("stage_control_context", "controlled net and stage association"),
        ("canonical_device", "complete MOS drain/source path and gate binding"),
        ("declared_supply_nets", "literal rail endpoint, not a shutdown-state claim"),
        status="extension",
    ),
    _rule(
        "Unresolved represented-device context", "unresolved_device_context", "stages",
        "context.resolve_control_context",
        ("canonical_device", "unsupported cell or unresolved primitive; preserve missing terminals"),
        ("amplification_stage", "optional shared nonrail incidence, never ownership"),
        ("amplification_stage_candidate", "optional shared nonrail incidence"),
        ("declared_supply_nets", "exclude rail-only association"),
        status="extension",
    ),
    _rule(
        "Isolated primitive series RC", "series_rc", "structure",
        "passives.resolve_passive_paths",
        ("canonical_device", "one resistor and capacitor with an isolated common junction"),
        ("canonical_ports", "exclude exposed intermediate junctions"),
        ("declared_supply_nets", "exclude rail junctions"),
        status="extension",
    ),
    _rule(
        "Primitive two-resistor path", "resistive_divider_candidate", "structure",
        "passives.resolve_passive_paths",
        ("canonical_device", "two resistors and represented tap loading"),
        ("canonical_ports", "preserve tap scope"),
        ("declared_supply_nets", "identify return without interpreting resistor values"),
        status="candidate",
    ),
    _rule(
        "Amplifier-driven supply transistor", "driven_rail_mos", "stages",
        "regulators._driven_mos",
        ("normal_transistor", "PMOS common-source or NMOS source-follower orientation"),
        ("declared_supply_nets", "high-supply connection"),
        ("amplification_stage", "output drives the transistor gate"),
        ("amplification_stage_candidate", "conditional output drives the transistor gate"),
        status="extension",
    ),
    _rule(
        "Feedback-supported pass candidate", "pass_device_candidate", "stages",
        "regulators._feedback_loops",
        ("driven_rail_mos", "separate output transistor and driver witness"),
        ("resistive_divider_candidate", "optional literal divider feedback"),
        ("amplification_stage", "differential root and complete route members"),
        ("amplification_stage_candidate", "conditional differential root and route members"),
        ("stage_signal_connection", "revalidate bindings, disjointness and secondary controls"),
        ("declared_supply_nets", "physically supported return binding"),
        status="candidate",
    ),
    _rule(
        "Conditional regulator feedback loop", "regulator_loop_candidate", "stages",
        "regulators._feedback_loops",
        ("pass_device_candidate", "feedback-supported pass device and interfaces"),
        ("stage_signal_connection", "renewed whole-route checks and stage witnesses"),
        ("resistive_divider_candidate", "optional feedback resistor membership and loading"),
        ("canonical_device", "literal output load attachments retained as context"),
        status="candidate",
    ),
    _rule(
        "Conditional interstage series-RC compensation", "compensation_network_candidate", "stages",
        "regulators._compensation_context",
        ("series_rc", "isolated primitive path"),
        ("amplification_stage", "stage output endpoints"),
        ("amplification_stage_candidate", "conditional output endpoints"),
        ("stage_signal_connection", "renewed complete route between endpoints"),
        status="candidate",
    ),
    _rule(
        "Normal transistor (Eq. 7)", "normal_transistor", "classify",
        "engine._hl1_transistors",
        ("canonical_device", "classify distinct drain, gate, and source nets"),
    ),
    _rule(
        "Diode transistor (Eq. 8)", "diode_transistor", "classify",
        "engine._hl1_transistors",
        ("canonical_device", "classify the drain-gate self-connection"),
    ),
    _rule(
        "Transistor stack (Eq. 9)", "transistor_stack", "structure",
        "engine.transistor_stack_rule",
        ("normal_transistor", "eligible stack member"),
        ("diode_transistor", "eligible stack member"),
    ),
    _rule(
        "Differential-pair candidate", "differential_pair_candidate", "structure",
        "engine._differential_pairs",
        ("canonical_device", "shared normal input geometry; complete distinct terminals and no cross gate/drain connections"),
        ("declared_supply_nets", "reject shared sources already identified as supply rails"),
        status="candidate",
    ),
    _rule(
        "CMOS inverter candidate", "cmos_inverter", "structure",
        "engine._cmos_inverters",
        ("canonical_device", "legacy common-gate/common-drain match"),
        status="candidate",
    ),
    _rule(
        "Voltage bias (Algorithm 1)", "voltage_bias", "structure",
        "bias.resolve_bias_blocks",
        ("transistor_stack", "candidate voltage-producing stack"),
        ("current_mirror_branch", "same-pass fixed-point partner"),
    ),
    _rule(
        "Current mirror branch (Algorithm 1)", "current_mirror_branch", "structure",
        "bias.resolve_bias_blocks",
        ("transistor_stack", "candidate current-producing stack"),
        ("voltage_bias", "same-pass fixed-point partner"),
    ),
    _rule(
        "Current mirror block (Eq. 12)", "current_mirror_block", "structure",
        "bias.resolve_bias_blocks",
        ("voltage_bias", "reference branch"),
        ("current_mirror_branch", "one output branch"),
    ),
    _rule(
        "Current mirror bias reference isolation", "current_mirror_bias", "structure",
        "mirror_bias.resolve_mirror_biases",
        ("current_mirror_block", "all outputs sharing the ordered reference, input and source; input region must reach none"),
        ("current_mirror_block_candidate", "include connectivity-only sibling outputs before qualifying a reference group"),
        ("canonical_device", "complete reference terminal closure; only MOS gate fanout may leave"),
        ("canonical_ports", "only an actual diode-input port may supply external polarization"),
        ("declared_supply_nets", "stop closure at supplies; require a supplied return"),
    ),
    _rule(
        "Current mirror bias propagation", "current_mirror_bias", "structure",
        "mirror_bias.resolve_mirror_bias_propagation",
        ("current_mirror_bias", "earlier qualified output must equal the reference input; seeded fixed point retains parents and origins"),
        ("current_mirror_block", "qualify each missing structural witness without replacing direct records"),
        ("current_mirror_block_candidate", "all sibling outputs remain forbidden throughout the complete input region"),
        ("canonical_device", "reuse full terminal closure, including R/C and body/well attachments; no new cut points"),
        ("canonical_ports", "inherit only specific external diode ports from matching upstream qualifications"),
        ("declared_supply_nets", "supply contacts remain cut points, never propagation edges"),
        status="extension",
    ),
    _rule(
        "Differential pair (Eq. 13)", "differential_pair", "structure",
        "hl2._differential_pairs",
        ("normal_transistor", "two source-coupled input devices"),
        ("current_mirror_branch", "tail-bias connection"),
        ("declared_supply_nets", "shared input geometry rejects a source already identified as a rail"),
    ),
    _rule(
        "Shared-source cross-coupled pair", "cross_coupled_pair", "structure",
        "hl2._cross_coupled_pairs",
        ("normal_transistor", "same-polarity pair with reciprocal gate/drain connections"),
        status="extension",
    ),
    _rule(
        "Automatic tail-current path", "tail_current_path", "structure",
        "hl2._tail_current_paths",
        ("normal_transistor", "source-coupled input geometry without requiring recognized bias"),
        ("transistor_stack", "optional same-polarity current-carrying path"),
        ("canonical_device", "ideal current sources and control-net incidence"),
        ("canonical_ports", "actual boundary terminals and control scope"),
        ("declared_supply_nets", "exclude direct supply attachments"),
        status="extension",
    ),
    _rule(
        "Automatically supported differential input", "differential_input", "structure",
        "hl2._differential_inputs",
        ("normal_transistor", "normal, same-polarity input geometry"),
        ("tail_current_path", "automatically discovered current attachment"),
        status="extension",
    ),
    _rule(
        "Mirror connectivity candidate", "current_mirror_block_candidate", "structure",
        "bias.resolve_mirror_candidates",
        ("transistor_stack", "Eq. 12 connectivity without the Algorithm 1 bias veto"),
        ("current_mirror_block", "suppress candidates already covered by stronger recognition"),
        status="candidate",
    ),
    _rule(
        "Gate-connected couple (Eq. 14)", "gate_connected_couple", "structure",
        "hl2._cascode_pairs",
        ("normal_transistor", "gate-connected upper devices"),
        ("differential_pair", "emitted as a cascode-pair constituent"),
    ),
    _rule(
        "Cascode differential pair (Eq. 15-17)", "cascode_differential_pair",
        "structure", "hl2._cascode_pairs",
        ("differential_pair", "lower differential pair"),
        ("gate_connected_couple", "upper gate-connected couple"),
    ),
    _rule(
        "Analog inverter (Eq. 18)", "analog_inverter", "structure",
        "hl2._analog_inverters",
        ("transistor_stack", "opposite-polarity all-normal halves"),
        ("differential_pair", "exclude false pair-crossing stacks"),
        ("differential_input", "exclude supported input devices from false inverter stacks"),
        ("declared_supply_nets", "verify each stack source rail"),
    ),
    _rule(
        "Source follower", "source_follower", "structure",
        "hl2._source_followers",
        ("normal_transistor", "common-drain signal device"),
        ("current_mirror_branch", "output-node bias"),
        ("differential_input", "exclude supported input devices"),
        ("declared_supply_nets", "verify the two rail connections"),
        status="extension",
    ),
    _rule(
        "Non-inverting transconductance (Eq. 20-22)", "transconductance", "stages",
        "stages._transconductances",
        ("differential_pair", "simple, complementary, or CMFB unit"),
        ("cascode_differential_pair", "optional cascoded unit"),
    ),
    _rule(
        "Stage composition from automatic current paths", "amplification_stage_candidate", "stages",
        "stages._supported_stages",
        ("differential_input", "supported simple, cascoded, combined or independently fed parallel input geometry"),
        ("tail_current_path", "all current endpoints and control evidence retained"),
        ("transistor_stack", "shared load matcher excluding other signal inputs"),
        ("declared_supply_nets", "load return context"),
        ("amplification_stage", "suppress interpretations already covered by paper stages"),
        status="candidate",
    ),
    _rule(
        "Local later-stage signal paths", "amplification_stage_candidate", "stages",
        "signal_paths.resolve_signal_paths",
        ("transistor_stack", "rail-return signal and ordered feed paths"),
        ("current_mirror_branch", "complete feed or contiguous feed segment evidence"),
        ("current_mirror_block", "mirror bridge or output-feed segment evidence"),
        ("current_mirror_block_candidate", "weaker mirror bridge or feed evidence retained"),
        ("differential_input", "exclude input members from false signal stacks"),
        ("amplification_stage", "differential roots, existing later stages and subset exclusions"),
        ("amplification_stage_candidate", "automatic differential roots and later local paths"),
        ("declared_supply_nets", "source return context"),
        status="candidate",
    ),
    _rule(
        "Local stage signal attachments", "stage_signal_connection", "stages",
        "signal_paths.resolve_signal_paths",
        ("amplification_stage", "device-disjoint producer/consumer interfaces"),
        ("amplification_stage_candidate", "reachable local producer/consumer interfaces"),
        status="extension",
    ),
    _rule(
        "Inverting transconductance (Eq. 23)", "transconductance", "stages",
        "stages._inverting_stages",
        ("analog_inverter", "select the signal-side stack"),
        ("amplification_stage", "preceding-stage output drives its gate"),
        ("current_mirror_branch", "opposite inverter half biases the output"),
    ),
    _rule(
        "Load (Algorithm 3)", "load", "stages", "stages._load",
        ("transconductance", "defines searched output nets"),
        ("differential_input", "exclude another supported input unit from the load"),
        ("transistor_stack", "load-part candidates"),
        ("declared_supply_nets", "recognize rail-connected load parts"),
    ),
    _rule(
        "Current-output stage bias (Eq. 28-29)", "stage_bias", "stages",
        "stages._stage_bias",
        ("transconductance", "defines the biased source nets"),
        ("current_mirror_branch", "current-output bias branches"),
    ),
    _rule(
        "Voltage-output stage bias (Eq. 27)", "stage_bias", "stages",
        "stages._symmetric_stage",
        ("transconductance", "defines the biased output"),
        ("voltage_bias", "single voltage-output bias"),
        ("amplification_stage", "resolved inside the stage loop"),
    ),
    _rule(
        "Follower voltage-output stage bias", "stage_bias", "stages",
        "stages._follower_stages",
        ("source_follower", "defines the buffered output net"),
        ("current_mirror_branch", "voltage-output bias branch"),
        status="extension",
    ),
    _rule(
        "Source-follower stage", "source_follower_stage", "stages",
        "stages._follower_stages",
        ("source_follower", "voltage-buffer signal block"),
        ("stage_bias", "voltage-output stage bias"),
        status="extension",
    ),
    _rule(
        "Non-inverting amplification stage (Eq. 30-33)", "amplification_stage",
        "stages", "stages._noninverting_stages",
        ("transconductance", "non-inverting signal block"),
        ("load", "current-to-voltage load"),
        ("stage_bias", "current-output stage bias"),
    ),
    _rule(
        "Current-biased inverting stage (Eq. 34-35)", "amplification_stage",
        "stages", "stages._inverting_stages",
        ("analog_inverter", "candidate stage structure"),
        ("amplification_stage", "preceding stage and fixed-point chain"),
        ("transconductance", "inverting signal block emitted in-loop"),
        ("stage_bias", "current-output bias emitted in-loop"),
    ),
    _rule(
        "Symmetrical-OTA inverting stage (Eq. 36)", "amplification_stage",
        "stages", "stages._symmetric_stage",
        ("amplification_stage", "known first and current-biased stages"),
        ("transistor_stack", "fresh all-normal signal stack"),
        ("voltage_bias", "load and voltage-output bias structures"),
        ("transconductance", "inverting signal block emitted in-loop"),
        ("stage_bias", "voltage-output bias emitted in-loop"),
    ),
    _rule(
        "Circuit bias (Eq. 37)", "circuit_bias", "stages", "stages._circuit_bias",
        ("voltage_bias", "unclaimed voltage-bias branches"),
        ("current_mirror_branch", "unclaimed current-bias branches"),
        ("amplification_stage", "exclude stage-owned biases"),
        ("source_follower_stage", "exclude follower-owned biases"),
    ),
    _rule(
        "Compensation capacitor (Eq. 38)", "compensation_capacitor", "stages",
        "stages._capacitors",
        ("canonical_device", "capacitor terminals"),
        ("amplification_stage", "two distinct stage outputs"),
    ),
    _rule(
        "Load capacitor (Eq. 39)", "load_capacitor", "stages",
        "stages._capacitors",
        ("canonical_device", "capacitor terminals"),
        ("amplification_stage", "highest-stage output"),
        ("declared_supply_nets", "ground terminal"),
    ),
)


def pass_metadata() -> dict[str, tuple[int, tuple[int, ...]]]:
    return {
        item.name: (item.number, item.completes) for item in COMPOSITION_PASSES
    }


def produced_passes(
    rules: Iterable[BlockRuleDependency] = BLOCK_RULE_DEPENDENCIES,
) -> dict[str, frozenset[int]]:
    passes = pass_metadata()
    result: dict[str, set[int]] = {}
    for rule in rules:
        result.setdefault(rule.produces, set()).add(passes[rule.composition_pass][0])
    return {kind: frozenset(numbers) for kind, numbers in result.items()}


def taxonomy_scope(dependency: str, produced: str) -> str:
    if dependency in EXTERNAL_INPUTS:
        return "external input"
    source, target = KIND_LEVELS[dependency], KIND_LEVELS[produced]
    return "same HL" if source == target else f"HL{source} → HL{target}"


def execution_scope(
    dependency: str,
    target_pass: int,
    kind_passes: dict[str, frozenset[int]],
) -> str:
    if dependency in EXTERNAL_INPUTS:
        return "external input"
    sources = kind_passes[dependency]
    if target_pass in sources:
        return "same pass"
    earlier = max(number for number in sources if number < target_pass)
    return f"pass {earlier} → {target_pass}"


def render_dependency_table(
    rules: Iterable[BlockRuleDependency] = BLOCK_RULE_DEPENDENCIES,
) -> str:
    rules = tuple(rules)
    validate_passes(RECOGNITION_PASSES)
    passes = pass_metadata()
    kind_passes = produced_passes(rules)
    lines = [
        "# Functional Decomposition Rule Dependencies",
        "",
        "<!-- Generated by scripts/generate_decomposition_dependencies.py; do not edit by hand. -->",
        "",
        "```{note}",
        "**This page is generated. Do not edit it by hand.**  It is rendered from",
        "`netlist_decomposition.dependencies` by",
        "`scripts/generate_decomposition_dependencies.py`; a hand edit is silently",
        "reverted by the next regeneration and fails",
        "`python scripts/generate_decomposition_dependencies.py --check`.  To change",
        "what it says, change the catalog in the source module.",
        "```",
        "",
        "This is the Markdown-table counterpart of Figure 15 in Abel et al. (2021).",
        "Hierarchy level is block taxonomy; composition pass is recognition order.",
        "A same-pass cycle records the bidirectional/fixed-point dependencies that",
        "prevent the paper's dependency graph from being a simple DAG.",
        "",
        "| Tag HL | Pass | Pass completes | Produced block | Recognition rule | Depends on | Taxonomy edge | Execution edge | Use | Status | Implementation |",
        "|---:|---:|---|---|---|---|---|---|---|---|---|",
    ]
    ordered = sorted(
        rules,
        key=lambda item: (
            passes[item.composition_pass][0], KIND_LEVELS[item.produces],
            item.produces, item.rule,
        ),
    )
    for rule in ordered:
        pass_number, completes = passes[rule.composition_pass]
        for dependency in rule.dependencies:
            lines.append(
                "| " + " | ".join((
                    str(KIND_LEVELS[rule.produces]),
                    str(pass_number),
                    ", ".join(f"HL{level}" for level in completes),
                    f"`{rule.produces}`",
                    rule.rule,
                    f"`{dependency.kind}`",
                    taxonomy_scope(dependency.kind, rule.produces),
                    execution_scope(dependency.kind, pass_number, kind_passes),
                    dependency.use,
                    rule.status,
                    f"`{rule.implementation}`",
                )) + " |"
            )
    lines += [
        "", "## Composition passes", "",
        "| Pass | Name | Completes tagging sets |", "|---:|---|---|",
        *(
            f"| {item.number} | `{item.name}` | "
            + ", ".join(f"HL{level}" for level in item.completes) + " |"
            for item in COMPOSITION_PASSES
        ),
        "", "## Executable recognition passes", "",
        "The three composition phases group the explicit executable schedule below.",
        "Prerequisites require a completed computation, even when it produces no findings.",
        "They preserve resolver ordering; the rule table above describes finding dependencies.",
        "`add` retains existing findings; `rewrite` permits recorded removal or enrichment.",
        "Completion freezes taxonomy membership, independently of pass position.",
        "See [pipeline execution and evidence](pipeline.md) for intermediate snapshots and stop points.",
        "", "| Step | Phase | Requires | Effect | Completes | Implementation |",
        "|---|---|---|---|---|---|",
        *(
            f"| `{item.name}` | `{item.phase}` | "
            + ", ".join(f"`{name}`" for name in item.requires)
            + f" | {item.effect} | "
            + ", ".join(f"HL{level}" for level in item.completes)
            + f" | `{item.implementation}` |"
            for item in RECOGNITION_PASSES
        ),
        "", "## External inputs", "", "| Input | Meaning |", "|---|---|",
        *(f"| `{name}` | {meaning} |" for name, meaning in EXTERNAL_INPUTS.items()),
        "",
    ]
    return "\n".join(lines)


def default_output_path() -> Path:
    return (
        Path(__file__).resolve().parents[2]
        / "docs"
        / "rule-dependencies.md"
    )
