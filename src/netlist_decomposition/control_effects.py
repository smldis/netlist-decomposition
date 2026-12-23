"""Join existing conditional channels to literal recognized-structure interfaces.

This consumer adds traceability, not a new shutdown rule. Clamp conditions use
the existing driver/model qualification; transmission-channel queries retain
their explicitly weaker ideal-switch assumptions. Neither establishes voltage,
gain, power sequencing or whole-block enable/disable.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import product
from typing import Iterable, Mapping

from .analysis import CircuitAnalysis
from .control_drivers import (
    ChannelModel, ClampQuery, ConditionalRailClamp, ControlLogicView,
    conditional_rail_clamps, explain_control_driver, validate_control_logic,
)
from .level_transfer import _json_value
from .logic import circuit_digest
from .relation_queries import ConditionalSwitch, switch_connectivity


@dataclass(frozen=True)
class AffectedStructure:
    tag: str
    kind: str
    bindings: tuple[tuple[str, str], ...]
    terminals: tuple[tuple[str, str, str], ...]
    claim: str = "literal_interface_or_member_attachment_only"


@dataclass(frozen=True)
class ClampEffect:
    clamp: ConditionalRailClamp
    state: str
    compatible_rows: tuple[int, ...]
    structures: tuple[AffectedStructure, ...]


@dataclass(frozen=True)
class SwitchEffect:
    switch: ConditionalSwitch
    structures: tuple[AffectedStructure, ...]


@dataclass(frozen=True)
class ControlEffects:
    circuit: str
    circuit_sha256: str
    controls: tuple[tuple[str, int], ...]
    clamps: tuple[ClampEffect, ...]
    switches: tuple[SwitchEffect, ...]
    clamp_evidence: ClampQuery | None
    issues: tuple[str, ...]
    unresolved: tuple[str, ...] = (
        "A conditional channel attachment does not force any analog node voltage or turn off a recognized structure.",
        "Opposing channels, diode connections, current sources and other loads remain connected.",
        "Switch queries assume ideal binary channels; their model/power qualification is weaker than the separately qualified clamp query.",
        "Supplied controls are explicit query conditions; clock complementarity and internal control values are not guessed.",
    )

    def to_dict(self) -> dict:
        return _json_value(self)


def _structures(analysis: CircuitAnalysis, nets: frozenset[str], *, omit: str = "") -> tuple[AffectedStructure, ...]:
    attachments = tuple((pin.net, device.name, pin.pin) for device in analysis.circuit.devices
                        for pin in device.connections if pin.net in nets)
    result = []
    for tag in analysis.tags:
        if tag.id == omit:
            continue
        bindings = tuple(binding for binding in tag.nets if binding[1] in nets)
        terminals = tuple(item for item in attachments if item[1] in tag.members)
        if bindings or terminals:
            result.append(AffectedStructure(tag.id, tag.kind, bindings, terminals))
    return tuple(result)


def _conditioned_rows(view, driver, values):
    # Honor supplied values on intermediate/target driver nets too. Silently
    # ignoring drive=0 beside A=B=1 would report a contradictory clamp state.
    cone_nets = {output.pin for gate in driver.gates for output in gate.outputs}
    conditions = []
    for net in sorted(set(values) & cone_nets):
        condition = explain_control_driver(view, net)
        if condition.status == "proved_from_binary_ports":
            conditions.append((condition, values[net]))
    inputs = tuple(sorted(set(driver.inputs).union(*(set(condition.inputs) for condition, _ in conditions))))
    if len(inputs) > 12:
        raise ValueError("Conditioned driver exceeds the exhaustive twelve-input bound")

    def index(function, assignment):
        row = 0
        for net in function.inputs:
            row = (row << 1) | assignment[net]
        return row

    rows = set()
    for bits in product((0, 1), repeat=len(inputs)):
        assignment = dict(zip(inputs, bits))
        if any(net in values and values[net] != bit for net, bit in assignment.items()):
            continue
        if any(condition.table[index(condition, assignment)] != value for condition, value in conditions):
            continue
        rows.add(index(driver, assignment))
    if not rows:
        raise ValueError("Supplied controls contradict the proved clamp-driver functions")
    return tuple(sorted(rows))


def explain_control_effects(analysis: CircuitAnalysis, *, controls: Mapping[str, int] | None = None,
                            channel_models: Iterable[ChannelModel] = (),
                            control_view: ControlLogicView | None = None) -> ControlEffects:
    """Answer what conditional channels touch which recognized analog interfaces.

    Uses the analysis's exact flat bound control view, or an explicitly supplied
    matching view. Without one, switch geometry remains useful and the missing
    clamp evidence is reported. Partial control assignments cofactor the proved
    clamp table; e.g. A=0 determines an AND-driven clamp open for either B value.
    Affected structures retain literal terminal/role witnesses, not behavioral
    consequences. No decomposition or Boolean recognition is rerun.
    """
    if analysis.circuit_sha256 != circuit_digest(analysis.circuit):
        raise ValueError("Analysis circuit changed after binding")
    values = dict(controls or {})
    # Reuse its identity, binary-value and rail-contradiction validation even
    # when this circuit has no parallel-channel tags.
    switches = switch_connectivity(analysis, controls=values)
    if control_view is None:
        control_view = next((view.control_view for view in analysis.logic_views
                             if view.scope == "flat" and view.control_view is not None), None)
    issues, effects, query = [], [], None
    if control_view is None:
        issues.append("no_bound_flat_control_evidence")
    else:
        validate_control_logic(control_view)
        if (control_view.circuit != analysis.circuit
                or set(control_view.result.vdd_nets) != set(analysis.vdd_nets)
                or set(control_view.result.vss_nets) != set(analysis.vss_nets)):
            raise ValueError("Control view differs from the analysis circuit or rail context")
        query = conditional_rail_clamps(control_view, channel_models=channel_models,
                                        technology_resolution=analysis.technology_resolution)
        for clamp in query.clamps:
            rows = _conditioned_rows(control_view, clamp.driver, values)
            outcomes = {clamp.active_table[index] for index in rows}
            state = "conducting" if outcomes == {1} else "open" if outcomes == {0} else "unknown"
            effects.append(ClampEffect(clamp, state, rows, _structures(analysis, frozenset({clamp.node}))))
    return ControlEffects(analysis.circuit.name, analysis.circuit_sha256, tuple(sorted(values.items())),
        tuple(effects), tuple(SwitchEffect(switch, _structures(analysis, frozenset(switch.endpoints), omit=switch.tag))
                              for switch in switches), query, tuple(issues))
