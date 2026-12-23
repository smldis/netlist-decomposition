"""Reading boundaries for the owner-run decomposition test suite."""
from dataclasses import replace

import pytest

from spice_canonical.canonical_netlist import (
    BlackBox, CanonicalNetlist, Circuit, Connection, Device,
    ExtensionTable, Parameter, from_canonical_text,
)
from netlist_decomposition.analysis import CircuitAnalysis
from netlist_decomposition.engine import BlockTag
from netlist_decomposition.logic import circuit_digest
from netlist_decomposition.reading import (
    HumanGroup, ParameterBinding, READING_NAMESPACE, annotate_analysis, render_reading,
)


def snapshot(circuit, tags=()):
    return CircuitAnalysis(circuit, circuit_digest(circuit), (), (), tuple(tags), (), (),
                           provenance=(("tags", "trusted_supplied_snapshot"),))


def resistor(name="R1", value="1k"):
    return Device(name, "resistor", (Connection("p", "a"), Connection("n", "0")),
                  (Parameter("value", value),))


def test_overlapping_findings_are_not_a_device_partition():
    circuit = Circuit("dut", ("a",), (resistor(),))
    tags = tuple(BlockTag(f"view:{i}", "candidate", frozenset({"R1"}),
                         (("member", ("R1",)),), (("input", "a"),), (), "supplied_rule", i)
                 for i in (1, 2))
    view = render_reading(snapshot(circuit, tags), detail="compact")
    assert len(view.manifest["occurrences"]) == 1
    assert view.manifest["occurrences"][0]["findings"] == ["view:1", "view:2"]
    assert view.manifest["findings"]["basis"]["producing_pass"].startswith("unrecorded")
    loaded = from_canonical_text(view.artifact.render())
    assert loaded.top == circuit
    assert render_reading(loaded, detail="compact").spice == view.spice


def test_cell_is_not_rewritten_as_native_mos_or_given_an_invented_body():
    device = Device("X1", "nmos", (Connection("S", "s"), Connection("D", "d"),
                    Connection("G", "g")), (Parameter("source_type", "wrapper"),),
                    BlackBox("wrapper", "named"))
    view = render_reading(CanonicalNetlist(Circuit("dut", (), (device,)), ()))
    assert view.manifest["occurrences"][0]["line"] == "X1 s d g wrapper"
    assert view.manifest["occurrences"][0]["black_box"]["cell"] == "wrapper"
    assert len(view.manifest["occurrences"][0]["terminals"]) == 3


def test_a_flattened_primitive_path_is_not_a_local_cell_call():
    circuit = Circuit("dut", (), (resistor("Xparent/R1"),))
    row = render_reading(CanonicalNetlist(circuit, ())).manifest["occurrences"][0]
    assert row["line"] == "R1 a 0 1k"
    assert row["call"]["status"] == "primitive"


def test_defaults_are_unbound_and_bindings_leave_the_artifact_unchanged():
    circuit = Circuit("dut", ("a",), (resistor(value="{r}"),), (Parameter("r", "3k"),))
    plain = render_reading(CanonicalNetlist(circuit, ()))
    assert plain.manifest["occurrences"][0]["parameters"][0]["unresolved"]
    bound = render_reading(plain.artifact, bindings=(ParameterBinding("r", "{other}", "review"),
                                                  ParameterBinding("other", "2k", "review")))
    parameter = bound.manifest["occurrences"][0]["parameters"][0]
    assert (parameter["raw"], parameter["rendered"]) == ("{r}", "2k")
    assert bound.artifact == plain.artifact
    with pytest.raises(ValueError, match="Cyclic"):
        render_reading(plain.artifact, bindings=(ParameterBinding("r", "{r}", "review"),))
    with pytest.raises(ValueError, match="no expression evaluation"):
        render_reading(plain.artifact, bindings=(ParameterBinding("r", "2*other", "review"),))


def test_alias_collisions_are_reversible_and_ground_cannot_be_reassigned():
    circuit = Circuit("dut", (), (resistor("left/R1"), resistor("R1"), resistor("right/R1")))
    view = render_reading(CanonicalNetlist(circuit, ()))
    names = view.manifest["device_aliases"]
    assert names["R1"] == "R1"
    assert len({name.casefold() for name in names.values()}) == 3
    with pytest.raises(ValueError, match="unique ignoring case"):
        render_reading(view.artifact, device_aliases={"left/R1": "R_same", "R1": "r_same"})
    with pytest.raises(ValueError, match="Ground identity"):
        render_reading(view.artifact, net_aliases={"a": "0"})


def test_unknown_schemas_survive_without_being_interpreted():
    circuit = Circuit("dut", (), (resistor(),))
    artifact = CanonicalNetlist(circuit, ()).with_namespace(READING_NAMESPACE, 99)
    artifact = artifact.with_table(ExtensionTable(READING_NAMESPACE, "future", ("value",),
                                                  (("unfamiliar",),)))
    view = render_reading(artifact)
    assert view.artifact == artifact
    assert not view.manifest["findings"]
    assert view.manifest["uninterpreted_namespaces"] == [{"name": READING_NAMESPACE, "version": 99}]


def test_case_variants_of_one_net_are_never_split():
    first = resistor("R1")
    second = replace(resistor("R2"), connections=(Connection("p", "A"), Connection("n", "0")))
    artifact = CanonicalNetlist(Circuit("dut", ("a",), (first, second)), ())
    view = render_reading(artifact, net_aliases={"A": "input"})
    assert view.manifest["net_aliases"]["a"] == view.manifest["net_aliases"]["A"] == "input"
    with pytest.raises(ValueError, match="same canonical net"):
        render_reading(artifact, net_aliases={"a": "first", "A": "second"})


def test_persisted_producer_basis_detects_an_external_core_edit():
    artifact = annotate_analysis(snapshot(Circuit("dut", (), (resistor(),))))
    changed = replace(artifact.without_extensions(), top=replace(artifact.top, devices=(resistor(value="2k"),)))
    changed = changed.with_namespace(READING_NAMESPACE, 1)
    for table in artifact.extensions.tables:
        changed = changed.with_table(table)
    loaded = from_canonical_text(changed.render())
    with pytest.raises(ValueError, match="Persisted findings basis"):
        render_reading(loaded)


def test_unsupported_occurrences_and_human_groups_remain_visible():
    unknown = Device("B1", "behavioral_source", (Connection("p", "a"), Connection("n", "0")),
                     (Parameter("source", "v=sin(time)"),))
    artifact = CanonicalNetlist(Circuit("dut", (), (unknown,)), ())
    view = render_reading(artifact, groups=(HumanGroup("output", ("B1",), "owner interpretation"),))
    assert len(view.manifest["occurrences"]) == 1
    assert not view.manifest["serialized_all_root_devices"]
    assert "UNSERIALIZED" in view.spice
    assert view.manifest["human_groups"][0]["provenance"].startswith("human_supplied")
    assert view.manifest["occurrences"][0]["terminals"][1]["net"] == "0"
