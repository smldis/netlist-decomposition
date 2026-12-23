"""Owner-run cascade controls; no simulation or borrowed circuit fixtures."""
from dataclasses import replace

from spice_canonical.canonical_netlist import Circuit, Connection, Device

from netlist_decomposition import (
    COMPOSITION_PASSES, DEFAULT_RULES, BlockIndex, CircuitGraph,
    analyze_circuit, load_analysis, run_decomposition, save_analysis,
)
from netlist_decomposition.mirror_bias import (
    current_polarization_branch, resolve_mirror_bias_propagation,
)


RAILS = dict(vdd_nets=("vdd",), vss_nets=("vss",))


def mos(name, kind, drain, gate, source, body=None):
    return Device(name, kind, tuple(Connection(pin, net) for pin, net in
                  (("d", drain), ("g", gate), ("s", source), ("b", body or source))))


def passive(name, kind, first, second):
    return Device(name, kind, (Connection("p", first), Connection("n", second)))


def cascade(*extra, internal=False, three=False, extra_ports=()):
    devices = (
        mos("a_ref", "nmos", "iref", "iref", "vss"),
        mos("a_out", "nmos", "b_ref_net", "iref", "vss"),
        mos("b_ref", "pmos", "b_ref_net", "b_ref_net", "vdd"),
        mos("b_out", "pmos", "c_ref_net" if three else "out", "b_ref_net", "vdd"),
    )
    if three:
        devices += (mos("c_ref", "nmos", "c_ref_net", "c_ref_net", "vss"),
                    mos("c_out", "nmos", "out", "c_ref_net", "vss"))
    if internal:
        devices += (passive("feed", "resistor", "vdd", "iref"),)
    ports = ("vdd", "vss", "out") + (() if internal else ("iref",)) + extra_ports
    return Circuit("cascade", ports, (*devices, *extra))


def biases(result):
    return {t.devices_for("reference_branch"): t for t in result.tags
            if t.kind == "current_mirror_bias"}


def props(tag):
    return dict(tag.properties)


def witnesses(tag, key):
    return set(props(tag)[key].split(","))


def external_ports(tag):
    return {net for role, net in tag.nets if role.startswith("external_reference_")}


def test_external_cascade_fills_the_port_gap_and_preserves_the_direct_record():
    c = cascade()
    before = run_decomposition(c, stop_after="mirror_bias", **RAILS)
    after = run_decomposition(c, **RAILS)
    direct, found = biases(before), biases(after)
    assert set(direct) == {("a_ref",)}
    assert set(found) == {("a_ref",), ("b_ref",)}
    assert found[("a_ref",)] == direct[("a_ref",)]
    inherited = found[("b_ref",)]
    assert props(inherited)["basis"] == "upstream_current_mirror_bias"
    assert props(inherited)["external_drive"] == "unknown"
    assert props(inherited)["fixed_current"] == "unproved"
    assert props(inherited)["operation"] == "unresolved"
    assert props(inherited)["output_independence"] == "whole_reference_group"
    assert external_ports(inherited) == {"iref"}
    assert witnesses(inherited, "upstream_bias_witnesses") == {found[("a_ref",)].id}
    assert witnesses(inherited, "root_bias_witnesses") == {found[("a_ref",)].id}
    assert props(inherited)["propagation_depth"] == "1"
    assert set(inherited.devices_for("current_polarization_branch")) == {"a_ref", "a_out", "b_ref"}
    # The upstream root is traversed in full, not treated as a sealed boundary.
    graph = CircuitGraph(c, **RAILS)
    plain = current_polarization_branch(graph, ("b_ref",), "b_ref_net",
                                        output_devices=("b_out",), output_nets=("out",))
    assert plain.rejection == "nonbias_cell_port:iref"


def test_three_stage_chain_records_earlier_wave_parents_and_original_root():
    result = run_decomposition(cascade(three=True), **RAILS)
    found = biases(result)
    assert set(found) == {("a_ref",), ("b_ref",), ("c_ref",)}
    a, b, c = (found[(name,)] for name in ("a_ref", "b_ref", "c_ref"))
    assert witnesses(c, "upstream_bias_witnesses") == {b.id}
    assert witnesses(c, "root_bias_witnesses") == {a.id}
    assert external_ports(c) == {"iref"}
    assert props(c)["propagation_depth"] == "2"
    step = next(p for p in result.passes if p.name == "mirror_bias_propagation")
    assert {t.id for t in step.added} == {b.id, c.id}
    assert not step.removed and not step.updated
    assert result.tags_after("mirror_bias") == tuple(t for t in result.tags_after("mirror_bias_propagation")
                                                   if t.id not in {b.id, c.id})


def test_internal_cascade_needs_no_duplicate_propagated_qualifications():
    c = cascade(internal=True, three=True)
    direct = run_decomposition(c, stop_after="mirror_bias", **RAILS)
    full = run_decomposition(c, **RAILS)
    assert set(biases(direct)) == {("a_ref",), ("b_ref",), ("c_ref",)}
    assert biases(full) == biases(direct)
    assert not next(p for p in full.passes if p.name == "mirror_bias_propagation").added


def test_signal_capacitor_at_the_intermediate_junction_blocks_propagation():
    c = cascade(passive("coupling", "capacitor", "b_ref_net", "signal"),
                three=True, extra_ports=("signal",))
    assert set(biases(run_decomposition(c, **RAILS))) == {("a_ref",)}


def test_signal_feed_body_attachment_and_opaque_device_cannot_hide_behind_a_seed():
    extras = (
        mos("signal_feed", "nmos", "b_ref_net", "signal", "vss"),
        mos("body_feed", "nmos", "b_ref_net", "b_ref_net", "vss", body="signal"),
        Device("opaque", "subckt", (Connection("1", "b_ref_net"), Connection("2", "vdd"))),
    )
    for attachment in extras:
        c = cascade(attachment, extra_ports=("signal",))
        assert set(biases(run_decomposition(c, **RAILS))) == {("a_ref",)}


def test_gate_only_fanout_remains_an_allowed_consumer():
    c = cascade(mos("consumer", "nmos", "signal_out", "b_ref_net", "vss"),
                extra_ports=("signal_out",))
    found = biases(run_decomposition(c, **RAILS))
    assert set(found) == {("a_ref",), ("b_ref",)}
    assert "consumer" not in found[("b_ref",)].devices_for("current_polarization_branch")


def test_feedback_from_any_downstream_sibling_rejects_the_whole_group():
    for kind in ("resistor", "capacitor"):
        c = cascade(mos("b_sibling", "pmos", "sibling", "b_ref_net", "vdd"),
                    passive("feedback", kind, "sibling", "b_ref_net"))
        result = run_decomposition(c, **RAILS)
        assert any(t.kind.startswith("current_mirror_block") and
                   (t.devices_for("voltage_bias") or t.devices_for("voltage_branch")) == ("b_ref",)
                   for t in result.tags)
        assert set(biases(result)) == {("a_ref",)}


def test_multiple_qualified_feeds_retain_both_origins_without_duplicate_tags():
    c = cascade(mos("a2_ref", "nmos", "iref2", "iref2", "vss"),
                mos("a2_out", "nmos", "b_ref_net", "iref2", "vss"), extra_ports=("iref2",))
    result = run_decomposition(c, **RAILS)
    found = biases(result)
    assert len(found) == sum(t.kind == "current_mirror_bias" for t in result.tags) == 3
    target = found[("b_ref",)]
    roots = {found[("a_ref",)].id, found[("a2_ref",)].id}
    assert witnesses(target, "upstream_bias_witnesses") == roots
    assert witnesses(target, "root_bias_witnesses") == roots
    assert external_ports(target) == {"iref", "iref2"}


def test_one_qualified_feed_does_not_authorize_another_unqualified_external_root():
    c = cascade(mos("a2_ref", "nmos", "iref2", "iref2", "vss"),
                mos("a2_out", "nmos", "b_ref_net", "iref2", "vss"),
                passive("signal_feed", "resistor", "iref2", "signal"),
                extra_ports=("iref2", "signal"))
    assert set(biases(run_decomposition(c, **RAILS))) == {("a_ref",)}


def test_unseeded_mirror_cycle_cannot_qualify_itself():
    c = cascade()
    c = replace(c, pins=("vdd", "vss"), devices=tuple(
        replace(d, connections=tuple(replace(p, net="iref") if p.net == "out" else p
                                     for p in d.connections)) for d in c.devices))
    result = run_decomposition(c, **RAILS)
    assert sum(t.kind.startswith("current_mirror_block") for t in result.tags) >= 2
    assert not biases(result)


def test_propagation_is_idempotent_and_preserves_saved_witnesses(tmp_path):
    c = cascade(three=True)
    graph, blocks = CircuitGraph(c, **RAILS), BlockIndex()
    for phase in COMPOSITION_PASSES:
        phase.run(graph, blocks, DEFAULT_RULES)
    before = blocks.as_tuple()
    resolve_mirror_bias_propagation(graph, blocks)
    assert blocks.as_tuple() == before
    analysis = analyze_circuit(c, include_logic=False, **RAILS)
    target = tmp_path / "cascade.json"
    save_analysis(analysis, target)
    assert load_analysis(target) == analysis


def test_reordering_and_renaming_preserve_qualification_and_depth():
    c = cascade(three=True)
    names = {d.name: f"dev{i}" for i, d in enumerate(c.devices)}
    nets = {net: f"net{i}" for i, net in enumerate(sorted(
        set(c.pins) | {p.net for d in c.devices for p in d.connections}))}
    other = replace(c, pins=tuple(nets[n] for n in c.pins), devices=tuple(
        replace(d, name=names[d.name], connections=tuple(replace(p, net=nets[p.net])
                                                      for p in reversed(d.connections)))
        for d in reversed(c.devices)))
    first = biases(run_decomposition(c, **RAILS))
    second = biases(run_decomposition(other, vdd_nets=(nets["vdd"],), vss_nets=(nets["vss"],)))
    assert set(second) == {tuple(names[n] for n in role) for role in first}
    for role, tag in first.items():
        changed = second[tuple(names[n] for n in role)]
        assert changed.members == frozenset(names[n] for n in tag.members)
        assert props(changed).get("propagation_depth") == props(tag).get("propagation_depth")
        assert external_ports(changed) == {nets[n] for n in external_ports(tag)}
