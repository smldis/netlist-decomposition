"""Structural functional-block tagging for canonical circuit netlists."""

from netlist_decomposition.engine import (
    COMPOSITION_PASSES,
    DEFAULT_RULES,
    HL1_DIODE,
    HL1_NORMAL,
    KIND_LEVELS,
    BlockCandidate,
    BlockIndex,
    BlockTag,
    CircuitGraph,
    CompositionPass,
    DecompositionEngine,
    FunctionRule,
    Rule,
    decompose,
    run_decomposition,
    suppress_false_stacks,
    transistor_stack_rule,
)
from netlist_decomposition.pipeline import (
    RECOGNITION_PASSES, RecognitionPass, PassResult, TagUpdate, PipelineResult,
    replay_passes, run_passes, validate_passes,
)
from netlist_decomposition.measurements import MeasurementCandidate, measurement_candidates
from netlist_decomposition.explanations import (
    RecognitionExplanation, explain_pair, explain_recognition,
    explain_pair_from_tags, explain_recognition_from_tags,
)
from netlist_decomposition.logic import (
    HDLExport, LogicBoundary, LogicCellContract, LogicDependency, LogicExportError,
    LogicGate, LogicInputLoad, LogicIssue, LogicOutput, LogicResult,
    channel_supply_nets, evaluate_logic, export_combinational_verilog, recognize_logic, verify_logic_cell,
)
from netlist_decomposition.analysis import (
    CircuitAnalysis, IdentityCorrespondence, LogicView, analyze_circuit,
    analyze_logic_view, load_analysis, save_analysis,
)
from netlist_decomposition.reading import (
    HumanGroup, ParameterBinding, ReadingView, annotate_analysis, render_reading,
)
from netlist_decomposition.canonical_reading import (
    CanonicalReading, render_canonical_reading, validate_canonical_reading,
)
from netlist_decomposition.relation_queries import (
    ConditionalSwitch, PathQuery, RelationEdge, RelationPath, relation_edges,
    relations, switch_connectivity, typed_paths,
)
from netlist_decomposition.library_profiles import (
    CellInterface, LibraryProfile, ProfileSource, build_library_profile,
    build_sky130_profile, load_library_profile,
)
from netlist_decomposition.control_drivers import (
    ChannelModel, ClampQuery, ConditionalRailClamp, ControlDriver, ControlLogicView,
    DriverBoundary, TerminalAttachment, bind_control_logic, conditional_rail_clamps,
    explain_control_driver, logic_prerequisite_audit, validate_control_logic,
)
from netlist_decomposition.device_capabilities import (
    DeviceCapability, DeviceCapabilityProfile, TerminalBinding, TerminalRole,
    VoltageLimit, device_capabilities,
)
from netlist_decomposition.mos_interfaces import MosTerminals, resolve_mos_terminals
from netlist_decomposition.power_domains import (
    ChannelReferencePath, InterfacePowerBinding, PowerDomainEvidence,
    PowerInterface, PowerIssue, PowerPortPair, SupplyPairEvidence,
    VoltageConstraint, discover_power_domains, power_interface_from_logic_contract,
    validate_power_evidence,
)
from netlist_decomposition.level_transfer import (
    BranchPath, ComplementaryControls, CrossCoupledCore, LevelTransferExplanation,
    RecurrenceBranches, explain_level_transfer,
)
from netlist_decomposition.control_effects import (
    AffectedStructure, ClampEffect, ControlEffects, SwitchEffect, explain_control_effects,
)
from netlist_decomposition.technology import (
    DeviceContract, TechnologyRegistry, TechnologyBinding, TechnologyIssue,
    TechnologyResolution, load_technology, resolve_technology,
)
from netlist_decomposition.bipolar import (
    BipolarTerminals, BipolarStructure, resolve_bipolar_terminals, bipolar_structures,
)
from netlist_decomposition.bias_networks import (
    DC_DEPENDENCIES, BiasDependency, BiasGateConsumer, BiasBoundary,
    BiasReferenceGroup, BiasComponent, BiasNetwork, BiasPath, BiasTrace,
    SharedBiasRoot, BiasProvenance, build_bias_network, validate_bias_network,
    trace_bias, shared_bias_roots, explain_bias,
)
from netlist_decomposition.stage_graph import (
    StageNode, CouplingStep, StageEdge, GraphIssue, StageGraph,
    ControlLoopCandidate, LoopQuery, CommonModeControl, StagePath, StagePathQuery,
    build_stage_graph, control_loop_candidates, common_mode_controls, directed_stage_paths,
)
from netlist_decomposition.domain_qualification import (
    RelativeVoltage, DeviceLimitCheck, DeviceDomainQualification, DomainQualification,
    relative_voltage, qualify_device_domains,
)
from netlist_decomposition.domain_transfer import (
    TransferRequirement, LevelTransferContract, TransferCheck, TransferIssue,
    QualifiedTransfer, DomainTransferQuery, qualify_domain_transfers,
    evaluate_domain_transfer, build_sky130_transfer_contract,
)
from netlist_decomposition.digital_frontend import (
    DigitalCellBoundary, DigitalFrontResult, prepare_digital_front, validate_digital_front,
)
from netlist_decomposition.modes import (
    ModeGuard, ModeChannel, ModeConnection, ModeOverlap, ModeCapacitor,
    AnalogMode, ModeAnalysis, mode_views,
)
from netlist_decomposition.sequential import (
    SequentialCellContract, SequentialCell, SequentialResult, StateTransition,
    SequentialHDL, step_sequential, recognize_sequential, export_sequential_verilog,
    build_sky130_sequential_library,
)

__all__ = [
    "RECOGNITION_PASSES", "RecognitionPass", "PassResult", "TagUpdate", "PipelineResult",
    "run_decomposition", "run_passes", "replay_passes", "validate_passes",
    "CanonicalReading", "render_canonical_reading", "validate_canonical_reading",
    "HumanGroup", "ParameterBinding", "ReadingView", "annotate_analysis", "render_reading",
    "LogicInputLoad", "DeviceContract", "TechnologyRegistry", "TechnologyBinding",
    "TechnologyIssue", "TechnologyResolution", "load_technology", "resolve_technology",
    "BipolarTerminals", "BipolarStructure", "resolve_bipolar_terminals", "bipolar_structures",
    "DC_DEPENDENCIES", "BiasDependency", "BiasGateConsumer", "BiasBoundary",
    "BiasReferenceGroup", "BiasComponent", "BiasNetwork", "BiasPath", "BiasTrace",
    "SharedBiasRoot", "BiasProvenance", "build_bias_network", "validate_bias_network",
    "trace_bias", "shared_bias_roots", "explain_bias",
    "StageNode", "CouplingStep", "StageEdge", "GraphIssue", "StageGraph",
    "ControlLoopCandidate", "LoopQuery", "CommonModeControl", "StagePath", "StagePathQuery",
    "build_stage_graph", "control_loop_candidates", "common_mode_controls", "directed_stage_paths",
    "RelativeVoltage", "DeviceLimitCheck", "DeviceDomainQualification", "DomainQualification",
    "relative_voltage", "qualify_device_domains", "DigitalCellBoundary", "DigitalFrontResult",
    "prepare_digital_front", "validate_digital_front", "ModeGuard", "ModeChannel",
    "ModeConnection", "ModeOverlap", "ModeCapacitor", "AnalogMode", "ModeAnalysis", "mode_views",
    "SequentialCellContract", "SequentialCell", "SequentialResult", "StateTransition",
    "SequentialHDL", "step_sequential", "recognize_sequential", "export_sequential_verilog",
    "build_sky130_sequential_library",
    "TransferRequirement", "LevelTransferContract", "TransferCheck", "TransferIssue",
    "QualifiedTransfer", "DomainTransferQuery", "qualify_domain_transfers",
    "evaluate_domain_transfer", "build_sky130_transfer_contract",
    "MosTerminals", "resolve_mos_terminals",
    "DeviceCapability", "DeviceCapabilityProfile", "TerminalBinding", "TerminalRole",
    "VoltageLimit", "device_capabilities", "ChannelReferencePath", "InterfacePowerBinding",
    "PowerDomainEvidence", "PowerInterface", "PowerIssue", "PowerPortPair",
    "SupplyPairEvidence", "VoltageConstraint", "discover_power_domains",
    "power_interface_from_logic_contract", "validate_power_evidence",
    "BranchPath", "ComplementaryControls", "CrossCoupledCore", "LevelTransferExplanation",
    "RecurrenceBranches", "explain_level_transfer", "AffectedStructure", "ClampEffect",
    "ControlEffects", "SwitchEffect", "explain_control_effects",
    "CircuitAnalysis", "IdentityCorrespondence", "LogicView", "analyze_circuit",
    "analyze_logic_view", "load_analysis", "save_analysis",
    "ConditionalSwitch", "PathQuery", "RelationEdge", "RelationPath",
    "relation_edges", "relations", "switch_connectivity", "typed_paths",
    "CellInterface", "LibraryProfile", "ProfileSource", "build_library_profile",
    "build_sky130_profile", "load_library_profile", "ChannelModel", "ClampQuery",
    "ConditionalRailClamp", "ControlDriver", "ControlLogicView", "DriverBoundary",
    "TerminalAttachment", "bind_control_logic", "conditional_rail_clamps",
    "explain_control_driver", "logic_prerequisite_audit", "validate_control_logic",
    "channel_supply_nets", "explain_pair_from_tags", "explain_recognition_from_tags",
    "COMPOSITION_PASSES",
    "DEFAULT_RULES",
    "HL1_DIODE",
    "HL1_NORMAL",
    "KIND_LEVELS",
    "MeasurementCandidate",
    "RecognitionExplanation",
    "explain_pair",
    "explain_recognition",
    "HDLExport",
    "LogicBoundary",
    "LogicCellContract",
    "LogicDependency",
    "LogicExportError",
    "LogicGate",
    "LogicIssue",
    "LogicOutput",
    "LogicResult",
    "evaluate_logic",
    "export_combinational_verilog",
    "recognize_logic",
    "verify_logic_cell",
    "measurement_candidates",
    "BlockCandidate",
    "BlockIndex",
    "BlockTag",
    "CircuitGraph",
    "CompositionPass",
    "DecompositionEngine",
    "FunctionRule",
    "Rule",
    "decompose",
    "suppress_false_stacks",
    "transistor_stack_rule",
]
