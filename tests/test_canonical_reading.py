"""Synthetic regression cases for the owner-run test suite; no corpus needed."""
from dataclasses import replace
import json

import pytest

from spice_canonical.canonical_netlist import (
    BlackBox, CanonicalNetlist, Circuit, Connection, Device, ExtensionTable, Parameter, from_canonical_text,
)
from spice_canonical.inspect import expand
from netlist_decomposition.analysis import CircuitAnalysis
from netlist_decomposition.engine import BlockTag
from netlist_decomposition.logic import circuit_digest
from netlist_decomposition.canonical_reading import render_canonical_reading, validate_canonical_reading


def snapshot(circuit, tags=()):
    return CircuitAnalysis(circuit, circuit_digest(circuit), (), (), tuple(tags), (), (),
                           provenance=(("tags", "trusted_supplied_snapshot"),))


def resistor(name="R1", value="1k"):
    return Device(name, "resistor", (Connection("p", "a"), Connection("n", "0")), (Parameter("value", value),))


def tag(name, member, net="a"):
    return BlockTag(name, "example_candidate", frozenset({member}), (("member", (member,)),),
                    (("input", net),), (), "synthetic structural predicate", 1)


def policy():
    return {"namespace": "private.ndecomp", "schema_version": 1, "id": "synthetic-numeric-filter-v1",
            "purpose": "structural_reading_only", "default_action": "keep",
            "cell_match": "case_insensitive_exact_black_box_identity", "parameter_match": "case_insensitive",
            "rules": [{"id": "layout", "cells": ["mos_wrapper"], "omit_parameters": ["ad"]}],
            "guards": {"preserve_all_connections_and_interfaces": True, "preserve_model_and_cell_identity": True,
                       "keep_unknown_cells_and_parameters": True, "retain_referenced_parameters": True,
                       "ambiguous_dependency_or_duplicate_names": "keep_entire_occurrence",
                       "apply_after_recognition": "annotations_must_be_reauthored_with_source_and_projection_basis",
                       "original_artifact": "retain_outside_subject_prompt"}}


def wrapper(**values):
    return Device("X1", "nmos", tuple(Connection(p, n) for p, n in (("d", "a"), ("g", "g"), ("s", "0"), ("b", "0"))),
                  tuple(Parameter(k, v) for k, v in {"source_type": "mos_wrapper", "w": "10", "nf": "2", "ad": "3", **values}.items()),
                  BlackBox("mos_wrapper", "named"))


def test_inline_and_separate_share_core_and_complete_overlapping_tag_evidence():
    circuit = Circuit("dut", ("a",), (resistor(),))
    saved = snapshot(circuit, (tag("candidate:1", "R1"), tag("candidate:2", "R1")))
    inline = render_canonical_reading(saved)
    separate = render_canonical_reading(saved, layout="separate")
    assert inline.artifact.top == separate.artifact.top == circuit
    assert inline.artifact.extensions.table("private.ndecomp", "tags") == separate.artifact.extensions.table("private.ndecomp", "tags")
    assert inline.manifest["tags_sha256"] == separate.manifest["tags_sha256"]
    assert "t1?.member; t2?.member" in inline.artifact.render()
    assert validate_canonical_reading(from_canonical_text(inline.artifact.render()))["tag_count"] == 2
    assert validate_canonical_reading(from_canonical_text(separate.artifact.render()))["layout"] == "separate"


def test_repeated_definition_roles_are_occurrence_qualified_and_ports_are_bound():
    body = Circuit("cell", ("a",), (resistor(),))
    calls = tuple(Device(name, "cell", (Connection("a", net),)) for name, net in (("x1", "left"), ("x2", "right")))
    root = Circuit("dut", ("left", "right"), calls)
    artifact = CanonicalNetlist(root, (body,))
    leaves = tuple(replace(o.device, name="/".join(o.path), connections=tuple(
        Connection(p, "/".join((*key[0], key[1]))) for p, key in o.connections))
        for o in expand(artifact).occurrences if o.status != "expanded")
    saved = snapshot(replace(root, devices=leaves), (tag("one", "x1/R1", "left"), tag("two", "x2/R1", "right")))
    view = render_canonical_reading(saved, artifact=artifact)
    assert view.artifact.top == root and view.artifact.subcircuits == (body,)
    assert "t1?.member@x1" in view.artifact.render()
    assert "t2?.member@x2" in view.artifact.render()
    assert validate_canonical_reading(from_canonical_text(view.artifact.render()))["tag_count"] == 2
    with pytest.raises(ValueError, match="differs"):
        render_canonical_reading(snapshot(replace(saved.circuit, devices=leaves[::-1])), artifact=artifact)


def test_flat_snapshot_paths_are_not_double_encoded_or_reconstructed():
    circuit = Circuit("dut", (), (resistor("x1/R1"),))
    view = render_canonical_reading(snapshot(circuit, (tag("one", "x1/R1"),)))
    assert view.artifact.top == circuit
    assert validate_canonical_reading(from_canonical_text(view.artifact.render()))["tag_count"] == 1
    assert "not reconstructed" in view.manifest["identity_basis"]


def test_shared_rail_roles_do_not_spread_to_sibling_instances():
    body = Circuit("cell", ("a",), (resistor(),))
    calls = tuple(Device(name, "cell", (Connection("a", "rail"),)) for name in ("x1", "x2"))
    root = Circuit("dut", ("rail",), calls)
    artifact = CanonicalNetlist(root, (body,))
    leaves = tuple(replace(o.device, name="/".join(o.path), connections=tuple(
        Connection(p, "/".join((*key[0], key[1]))) for p, key in o.connections))
        for o in expand(artifact).occurrences if o.status != "expanded")
    saved = snapshot(replace(root, devices=leaves), (tag("one", "x1/R1", "rail"), tag("two", "x2/R1", "rail")))
    view = render_canonical_reading(saved, artifact=artifact)
    text = view.artifact.render()
    assert "t1?.input@x1" in text and "t2?.input@x2" in text
    assert "t1?.input@x2" not in text and "t2?.input@x1" not in text
    assert validate_canonical_reading(from_canonical_text(text))["tag_count"] == 2


def test_parameter_projection_keeps_sizing_identity_and_reauthors_basis():
    circuit = Circuit("dut", (), (wrapper(),))
    saved = snapshot(circuit)
    view = render_canonical_reading(saved, parameter_filter=policy())
    assert [p.name for p in view.artifact.top.devices[0].parameters] == ["source_type", "w", "nf"]
    assert saved.circuit == circuit and len(circuit.devices[0].parameters) == 4
    assert view.manifest["parameter_omissions"][0]["parameters"] == [{"name": "ad", "value": "3"}]
    assert view.manifest["source_core_sha256"] != view.manifest["projected_core_sha256"]
    validate_canonical_reading(from_canonical_text(view.artifact.render()))


def test_unknown_cells_expressions_duplicates_and_references_keep_parameters():
    for device in (replace(wrapper(), black_box=BlackBox("other", "named")), wrapper(w="{width}"),
                   replace(wrapper(), parameters=(*wrapper().parameters, Parameter("AD", "4"))), wrapper(extra="ad")):
        circuit = Circuit("dut", (), (device,))
        assert render_canonical_reading(snapshot(circuit), parameter_filter=policy()).artifact.top == circuit
    circuit = Circuit("dut", (), (wrapper(),), parameter_assignments=(Parameter("x", "{ad*2}"),))
    assert render_canonical_reading(snapshot(circuit), parameter_filter=policy()).artifact.top == circuit
    bad = policy()
    bad["rules"][0]["omit_parameters"] = ["nf"]
    with pytest.raises(ValueError, match="protected"):
        render_canonical_reading(snapshot(circuit), parameter_filter=bad)


def expression_policy():
    spec = policy()
    spec["rules"][0].update(omit_symbolic_values=True, omit_if_numeric={"nf": "1"},
                            omit_parameters=["ad", "as", "pd", "ps", "nrd", "nrs", "sa", "sb", "sd"])
    return spec


def test_reader_filter_omits_raw_layout_expressions_and_unit_nf_with_symbolic_sizing():
    device = wrapper(w="W_pass", l="L_pass", nf="1", m="M_pass", mult="M_pass",
                     ad="'int((nf+1)/2) * W/nf * 0.29'", **{
                         "as": "'int((nf+2)/2) * W/nf * 0.29'",
                         "pd": "'2*int((nf+1)/2) * (W/nf + 0.29)'",
                         "ps": "'2*int((nf+2)/2) * (W/nf + 0.29)'",
                         "nrd": "'0.29 / W'", "nrs": "'0.29 / W'", "sa": "0", "sb": "0", "sd": "0"})
    circuit = Circuit("dut", (), (device,), parameter_assignments=(Parameter("W_pass", "500"),))
    view = render_canonical_reading(snapshot(circuit), parameter_filter=expression_policy())
    projected = view.artifact.top
    assert dict((p.name, p.value) for p in projected.devices[0].parameters) == {
        "source_type": "mos_wrapper", "w": "W_pass", "l": "L_pass", "m": "M_pass", "mult": "M_pass"}
    assert projected.devices[0].connections == device.connections
    assert projected.parameter_assignments == circuit.parameter_assignments
    removed = view.manifest["parameter_omissions"][0]["parameters"]
    assert len(removed) == 10 and {p["name"]: p["value"] for p in removed}["ad"] == device.parameters[3].value
    assert circuit.devices[0] == device
    validate_canonical_reading(from_canonical_text(view.artifact.render()))


def test_expression_filter_preserves_nonunit_or_unresolved_nf_and_cascading_dependencies():
    for value in ("2", "{fingers}"):
        circuit = Circuit("dut", (), (wrapper(nf=value, ad="'nf * W'"),))
        view = render_canonical_reading(snapshot(circuit), parameter_filter=expression_policy())
        assert {p.name: p.value for p in view.artifact.top.devices[0].parameters}["nf"] == value
        assert "ad" not in {p.name for p in view.artifact.top.devices[0].parameters}
    # Restoring ad exposes its nf dependency on the next pass.
    circuit = Circuit("dut", (), (wrapper(nf="1", ad="'nf * W'", extra="{ad * 2}"),))
    view = render_canonical_reading(snapshot(circuit), parameter_filter=expression_policy())
    assert view.artifact.top == circuit and not view.manifest["parameter_omissions"]
    protected = expression_policy()
    protected["protected_parameters"] = ["nf"]
    with pytest.raises(ValueError, match="protected"):
        render_canonical_reading(snapshot(circuit), parameter_filter=protected)


def test_expression_filter_still_keeps_unknown_cells_and_duplicate_fields():
    for device in (replace(wrapper(nf="1"), black_box=BlackBox("other", "named")),
                   replace(wrapper(nf="1"), parameters=(*wrapper(nf="1").parameters, Parameter("AD", "4")))):
        circuit = Circuit("dut", (), (device,))
        assert render_canonical_reading(snapshot(circuit), parameter_filter=expression_policy()).artifact.top == circuit


def test_foreign_annotations_survive_but_cannot_follow_parameter_mutation():
    circuit = Circuit("dut", (), (wrapper(),))
    artifact = CanonicalNetlist(circuit, ()).with_namespace("private.other", 1)
    artifact = artifact.with_table(ExtensionTable("private.other", "data", ("key",), (("value",),)))
    view = render_canonical_reading(snapshot(circuit), artifact=artifact)
    assert view.artifact.extensions.table("private.other", "data") == artifact.extensions.table("private.other", "data")
    with pytest.raises(ValueError, match="foreign annotations"):
        render_canonical_reading(snapshot(circuit), artifact=artifact, parameter_filter=policy())


def test_reload_rejects_edited_inline_roles_and_core():
    circuit = Circuit("dut", ("a",), (resistor(),))
    artifact = render_canonical_reading(snapshot(circuit, (tag("one", "R1"),))).artifact
    changed = artifact.with_column("private.ndecomp", "tags", table="DEVICE_TABLE",
        scope=artifact.extensions.columns[0].scope, values={"R1": "t1?.invented_role"})
    with pytest.raises(ValueError, match="Inline"):
        validate_canonical_reading(changed)
    changed = replace(artifact.without_extensions(), top=replace(circuit, devices=(resistor(value="2k"),)))
    changed = changed.with_namespace("private.ndecomp", 1)
    for table in artifact.extensions.tables:
        changed = changed.with_table(table)
    with pytest.raises(ValueError, match="basis mismatch"):
        validate_canonical_reading(changed)


def test_constraints_distinguish_exact_zero_resistor_and_dc_ac_probe():
    probe = Device("V1", "vsource", (Connection("p", "a"), Connection("n", "b")), (Parameter("source", "DC 0 AC 1"),))
    circuit = Circuit("dut", (), (resistor("Rzero", "0"), resistor("Rsmall", "1m"), resistor("Rsymbolic", "{r}"), probe))
    view = render_canonical_reading(snapshot(circuit), include_relations=True)
    rows = dict(view.artifact.extensions.table("private.ndecomp", "relations").rows)
    constraints = json.loads(rows["voltage_constraints"])
    assert {r["device"]: r["modes"] for r in constraints} == {"Rzero": ["dc", "ac"], "V1": ["dc"]}
    assert view.artifact.top == circuit


def test_divider_ratio_is_conditional_and_refuses_symbolic_values():
    upper = Device("Rupper", "resistor", (Connection("p", "in"), Connection("n", "tap")), (Parameter("value", "1k"),))
    lower = Device("Rlower", "resistor", (Connection("p", "tap"), Connection("n", "0")), (Parameter("value", "3k"),))
    divider = BlockTag("divider:1", "resistive_divider_candidate", frozenset({"Rupper", "Rlower"}),
                       (("upper_resistor", ("Rupper",)), ("lower_resistor", ("Rlower",))),
                       (("input", "in"), ("tap", "tap"), ("return", "0")), (), "synthetic divider", None)
    circuit = Circuit("dut", ("in", "tap"), (upper, lower))
    view = render_canonical_reading(snapshot(circuit, (divider,)), include_deductions=True)
    rows = dict(view.artifact.extensions.table("private.ndecomp", "relations").rows)
    ratios = json.loads(rows["conditional_deductions"])
    assert len(ratios) == 1 and ratios[0]["ratio"] == "3/4"
    assert "zero external current" in ratios[0]["conditions"][1]
    symbolic = replace(circuit, devices=(replace(upper, parameters=(Parameter("value", "{r}"),)), lower))
    view = render_canonical_reading(snapshot(symbolic, (divider,)), include_deductions=True)
    assert json.loads(dict(view.artifact.extensions.table("private.ndecomp", "relations").rows)["conditional_deductions"]) == []


def test_current_format_preserves_unicode_blank_roles_and_foreign_namespace():
    circuit = Circuit("düt", ("a",), (resistor(), resistor("R2")))
    artifact = CanonicalNetlist(circuit, ()).with_namespace("private.other", 1)
    artifact = artifact.with_table(ExtensionTable("private.other", "data", ("key", "value"),
                                                  (("µ", ""),)))
    view = render_canonical_reading(snapshot(circuit, (tag("one", "R1"),)), artifact=artifact)
    text = view.artifact.render()
    assert "TOP_PORTS düt\nport\na" in text
    assert "DEVICES düt\ndevice | type | connections | parameters | private.ndecomp:tags" in text
    assert "NETS düt\nnet | incident_pins" in text
    assert "NAMESPACES\nnamespace | version" in text
    assert "µ | \n" in text and "\\e" not in text
    loaded = from_canonical_text(text)
    assert loaded.top == circuit
    assert loaded.extensions.table("private.other", "data").rows == (("µ", ""),)
    assert validate_canonical_reading(loaded)["tag_count"] == 1
    assert view.manifest["core_hash_scheme"] == "canonical-snapshot/v1"


def test_historical_text_basis_survives_new_format_export_but_rejects_core_edits():
    import hashlib

    # Frozen old-writer bytes; do not derive this oracle through the new writer.
    historical = ("TOP_LEVEL dut\npin\na\n\n"
                  "NET_INCIDENT_TABLE dut\nnet | incident pins\na | R1.p\n0 | R1.n\n\n"
                  "DEVICE_TABLE dut\nname | type | connections | parameters\n"
                  "R1 | resistor | p=a, n=0 | value=1k\n")
    circuit = Circuit("dut", ("a",), (resistor(),))
    view = render_canonical_reading(snapshot(circuit, (tag("one", "R1"),)))
    basis = view.artifact.extensions.table("private.ndecomp", "basis")
    old_hash = hashlib.sha256(historical.encode("utf-8")).hexdigest()
    rows = tuple((k, old_hash if k in {"source_core_sha256", "projected_core_sha256"} else v)
                 for k, v in basis.rows if k != "core_hash_scheme")
    old = view.artifact.with_table(replace(basis, rows=rows))
    loaded = from_canonical_text(old.render())
    assert "TOP_PORTS" in old.render()
    assert validate_canonical_reading(loaded)["tag_count"] == 1
    assert loaded.extensions.table("private.ndecomp", "basis").rows == rows
    changed = replace(loaded.without_extensions(), top=replace(circuit, devices=(resistor(value="2k"),)))
    changed = changed.with_namespace("private.ndecomp", 1)
    for table in loaded.extensions.tables:
        changed = changed.with_table(table)
    with pytest.raises(ValueError, match="basis mismatch"):
        validate_canonical_reading(changed)


def test_unknown_core_hash_scheme_is_not_silently_interpreted():
    circuit = Circuit("dut", ("a",), (resistor(),))
    artifact = render_canonical_reading(snapshot(circuit)).artifact
    basis = artifact.extensions.table("private.ndecomp", "basis")
    artifact = artifact.with_table(replace(basis, rows=tuple(
        (k, "future/v9" if k == "core_hash_scheme" else v) for k, v in basis.rows)))
    with pytest.raises(ValueError, match="Unknown canonical reader core hash scheme"):
        validate_canonical_reading(artifact)
