"""Explain differential-input promotion using actual predicates and emitted tags.

This is a bounded evidence explanation, not a second recognizer or a negative
claim about every possible circuit interpretation. A missing composed stage
means no current rule emitted that composition; it does not prove no amplifier.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Iterable

from spice_canonical.canonical_netlist import Circuit
from netlist_decomposition import mos
from netlist_decomposition.engine import BlockTag, CircuitGraph, decompose


@dataclass(frozen=True)
class RecognitionExplanation:
    members: tuple[str, str]
    status: str
    reasons: tuple[str, ...]
    evidence: tuple[str, ...]
    geometry_issues: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {key: list(value) if isinstance(value, tuple) else value
                for key, value in asdict(self).items()}


def _stage_contains_input_pair(stage: BlockTag, pair: frozenset[str],
                               tags: tuple[BlockTag, ...]) -> bool:
    """Match an actual input unit, including formal stages' indirect witness.

    Compound transconductances can contain several different pairings of the
    same devices. Their ordered input bindings identify the chosen composition;
    a member subset alone cannot establish that the queried pair belongs to it.
    """
    inputs = stage.devices_for("inputs")
    witnesses = (inputs,) if inputs else tuple(
        tag.devices_for("inputs") for tag in tags
        if tag.kind == "transconductance"
        and tag.members == frozenset(stage.devices_for("transconductance"))
        and tuple(item for item in tag.nets if item[0].startswith("in_"))
        == tuple(item for item in stage.nets if item[0].startswith("in_")))
    return any(frozenset(names[i:i + 2]) == pair
               for names in witnesses for i in range(0, len(names) - 1, 2))


def _explain(graph: CircuitGraph, tags: tuple[BlockTag, ...], first: str,
             second: str) -> RecognitionExplanation:
    if first == second or first not in graph.devices or second not in graph.devices:
        raise ValueError("select two distinct represented device names")
    pair = frozenset((first, second))
    issues = mos.differential_input_issues(
        graph.devices[first], graph.devices[second], supply_nets=graph.supply_nets)
    coupled = tuple(tag for tag in tags if tag.kind == "resistor_coupled_input"
                    and frozenset(tag.devices_for("inputs")) == pair)
    if issues:
        if coupled:
            return RecognitionExplanation((first, second), "resistor_coupled_input",
                ("literal_source_resistor_recognized", "ordinary_shared_source_pair_not_applicable"),
                tuple(tag.id for tag in coupled), issues)
        return RecognitionExplanation((first, second), "geometry_rejected", issues, (), issues)
    inputs = tuple(tag for tag in tags if tag.kind in {
        "differential_pair_candidate", "differential_input", "differential_pair"}
        and tag.members == pair)
    paths = tuple(tag for tag in tags if tag.kind == "tail_current_path"
                  and frozenset(tag.devices_for("input_pair")) == pair)
    stages = tuple(tag for tag in tags if tag.kind in {
        "amplification_stage", "amplification_stage_candidate"}
        and _stage_contains_input_pair(tag, pair, tags))
    evidence = tuple(tag.id for tag in (*inputs, *paths, *stages))
    if stages:
        return RecognitionExplanation((first, second), "stage_recognized", (), evidence)
    if paths or any(tag.kind == "differential_pair" for tag in inputs):
        return RecognitionExplanation((first, second), "stage_unresolved",
            ("current_feed_evidence_present", "no_composed_stage_emitted"), evidence)
    return RecognitionExplanation((first, second), "current_feed_unresolved",
        ("valid_input_geometry", "no_current_feed_witness_emitted"), evidence)


def explain_pair(circuit: Circuit, first: str, second: str, *,
                 vdd_nets: Iterable[str] = (), vss_nets: Iterable[str] = ()) -> RecognitionExplanation:
    """Run recognition and explain one selected ordinary/resistor-coupled pair.

    Source and body assignments remain canonical. Geometry rejections report
    the exact shared predicate, including for queries that produce no tag.
    """
    graph = CircuitGraph(circuit, vdd_nets=vdd_nets, vss_nets=vss_nets)
    tags = decompose(circuit, vdd_nets=graph.vdd_nets, vss_nets=graph.vss_nets)
    return _explain(graph, tags, first, second)


def explain_pair_from_tags(circuit: Circuit, tags: Iterable[BlockTag], first: str,
                           second: str, *, vdd_nets: Iterable[str] = (),
                           vss_nets: Iterable[str] = ()) -> RecognitionExplanation:
    """Explain one pair from a caller-owned matching snapshot, without recognition.

    The caller supplies tags for this exact circuit and rail context. Use the
    analysis API when snapshot identity and reference validation are needed.
    """
    return _explain(CircuitGraph(circuit, vdd_nets=vdd_nets, vss_nets=vss_nets),
                    tuple(tags), first, second)


def explain_recognition(circuit: Circuit, *, vdd_nets: Iterable[str] = (),
                        vss_nets: Iterable[str] = ()) -> tuple[RecognitionExplanation, ...]:
    """Explain every emitted ordinary/resistor-coupled input interpretation.

    Arbitrary unrecognized pairs are deliberately not enumerated; query one
    with explain_pair. This interface does not diagnose every other block kind.
    """
    graph = CircuitGraph(circuit, vdd_nets=vdd_nets, vss_nets=vss_nets)
    tags = decompose(circuit, vdd_nets=graph.vdd_nets, vss_nets=graph.vss_nets)
    return explain_recognition_from_tags(circuit, tags, vdd_nets=graph.vdd_nets,
                                         vss_nets=graph.vss_nets)


def explain_recognition_from_tags(circuit: Circuit, tags: Iterable[BlockTag], *,
                                  vdd_nets: Iterable[str] = (),
                                  vss_nets: Iterable[str] = ()) -> tuple[RecognitionExplanation, ...]:
    """Explain every emitted input interpretation in an existing tag snapshot."""
    graph = CircuitGraph(circuit, vdd_nets=vdd_nets, vss_nets=vss_nets)
    tags = tuple(tags)
    pairs = {}
    for tag in tags:
        if tag.kind in {"differential_pair_candidate", "differential_input", "differential_pair"}:
            names = (*tag.devices_for("input_1"), *tag.devices_for("input_2"))
        elif tag.kind == "resistor_coupled_input":
            names = tag.devices_for("inputs")
        else:
            continue
        if len(names) == 2:
            pairs.setdefault(frozenset(names), names)
    return tuple(_explain(graph, tags, *names) for names in pairs.values())
