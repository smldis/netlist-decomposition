"""Owner-run behavioral checks for the mirror naming and polarization contract."""
from dataclasses import replace

from spice_canonical.canonical_netlist import Circuit, Connection, Device

from netlist_decomposition import decompose
from netlist_decomposition.engine import CircuitGraph
from netlist_decomposition.mirror_bias import current_polarization_branch, mirror_bias_groups


def mos(name, d, g, s="vss", b="vss"):
    return Device(name, "nmos", tuple(Connection(k, v) for k, v in
                  (("d", d), ("g", g), ("s", s), ("b", b))))


def passive(name, kind, a, b):
    return Device(name, kind, (Connection("p", a), Connection("n", b)))


def circuit(*extra, ports=("vdd", "vss", "out")):
    return Circuit("cell", ports, (mos("ref", "bias", "bias"),
                                  mos("output", "out", "bias"), *extra))


def tags(c):
    return decompose(c, vdd_nets={"vdd"}, vss_nets={"vss"})


def biases(c):
    return tuple(t for t in tags(c) if t.kind == "current_mirror_bias")


def test_resistor_and_diode_form_inspectable_polarization_branch():
    c = circuit(passive("feed", "resistor", "vdd", "bias"))
    found = biases(c)
    assert len(found) == 1
    t = found[0]
    assert t.members == frozenset({"ref", "output", "feed"})
    assert t.devices_for("reference_branch") == ("ref",)
    assert t.devices_for("output_branch") == ("output",)
    assert set(t.devices_for("current_polarization_branch")) == {"ref", "feed"}
    assert dict(t.properties)["basis"] == "supply_isolated_current_polarization_branch"
    assert dict(t.properties)["fixed_current"] == "unproved"
    kinds = {t.kind for t in tags(c)}
    assert {"current_mirror_branch", "current_mirror_block", "current_mirror_bias"} <= kinds
    assert not kinds & {"current_bias", "current_mirror", "current_mirror_candidate"}


def test_diode_input_cell_port_qualifies_without_claiming_external_intent():
    c = circuit(ports=("vdd", "vss", "out", "bias"))
    assert len(biases(c)) == 1
    p = dict(biases(c)[0].properties)
    assert p["basis"] == "diode_input_cell_boundary"
    assert p["external_drive"] == "unknown"


def test_signal_fed_mirror_stays_a_block_without_becoming_bias():
    c = circuit(mos("signal", "bias", "in"),
                ports=("vdd", "vss", "out", "in"))
    assert any(t.kind == "current_mirror_block" for t in tags(c))
    assert not biases(c)
    branch = current_polarization_branch(
        CircuitGraph(c, vdd_nets={"vdd"}, vss_nets={"vss"}), ("ref",), "bias")
    assert branch.rejection == "nonbias_cell_port:in"


def test_ac_signal_attachment_is_not_ignored():
    c = circuit(passive("feed", "resistor", "vdd", "bias"),
                passive("coupling", "capacitor", "bias", "in"),
                ports=("vdd", "vss", "out", "in"))
    assert not biases(c)


def test_body_signal_and_unsupported_interfaces_prevent_isolation():
    c = circuit(passive("feed", "resistor", "vdd", "bias"),
                mos("body_coupling", "bias", "bias", b="in"),
                ports=("vdd", "vss", "out", "in"))
    assert not biases(c)
    unknown = Device("opaque", "subckt", (Connection("1", "bias"),
                                            Connection("2", "vdd")))
    assert not biases(circuit(unknown))


def test_floating_controls_and_missing_supplies_do_not_supply_polarization():
    assert not biases(circuit())
    c = circuit(mos("floating_control", "bias", "floating", "vdd", "vdd"))
    assert not biases(c)
    c = circuit(ports=("vdd", "vss", "out", "bias"))
    assert not any(t.kind == "current_mirror_bias" for t in decompose(c))


def test_gate_fanout_does_not_absorb_signal_consumers():
    c = circuit(passive("feed", "resistor", "vdd", "bias"),
                mos("consumer", "signal_out", "bias"),
                ports=("vdd", "vss", "out", "signal_out"))
    found = biases(c)
    assert found
    assert all("consumer" not in t.devices_for("current_polarization_branch") for t in found)


def test_bias_output_may_drive_another_same_polarity_gate():
    c = circuit(passive("feed", "resistor", "vdd", "bias"),
                mos("load", "other", "out"),
                ports=("vdd", "vss", "out", "other"))
    found = [t for t in biases(c) if t.devices_for("output_branch") == ("output",)]
    assert len(found) == 1
    assert dict(found[0].properties)["mirror_witness_kind"] == "current_mirror_block_candidate"


def test_classifier_does_not_reclassify_stages(monkeypatch):
    from netlist_decomposition import mirror_bias
    c = circuit(passive("feed", "resistor", "vdd", "bias"))
    actual = tags(c)
    monkeypatch.setattr(mirror_bias, "resolve_mirror_biases", lambda graph, blocks: None)
    baseline = tags(c)
    assert tuple(t for t in actual if t.kind != "current_mirror_bias") == baseline


def test_terminal_closure_is_name_and_device_order_independent():
    c = circuit(passive("feed", "resistor", "vdd", "bias"))
    nets = {n: f"n{i}" for i, n in enumerate(sorted({p.net for d in c.devices for p in d.connections}))}
    names = {d.name: f"d{i}" for i, d in enumerate(c.devices)}
    other = replace(c, pins=tuple(nets[p] for p in c.pins), devices=tuple(
        replace(d, name=names[d.name], connections=tuple(replace(p, net=nets[p.net])
                for p in d.connections)) for d in reversed(c.devices)))
    first = current_polarization_branch(CircuitGraph(c, vdd_nets={"vdd"}, vss_nets={"vss"}),
                                        ("ref",), "bias")
    second = current_polarization_branch(CircuitGraph(other, vdd_nets={nets["vdd"]}, vss_nets={nets["vss"]}),
                                         (names["ref"],), nets["bias"])
    assert first.rejection == second.rejection is None
    assert {names[n] for n in first.devices} == set(second.devices)
    assert {nets[n] for n in first.bias_nets} == set(second.bias_nets)


def test_any_sibling_output_feedback_rejects_whole_reference_group():
    # out2 is internal, so port isolation alone cannot reject this region.
    c = circuit(passive("feed", "resistor", "vdd", "bias"),
                mos("output2", "out2", "bias"),
                passive("feedback", "resistor", "out2", "bias"))
    found = tags(c)
    group = next(g for g in mirror_bias_groups(found) if g.reference == ("ref",))
    assert set(group.output_devices) == {"output", "output2"}
    assert set(group.output_nets) == {"out", "out2"}
    assert not any(t.kind == "current_mirror_bias" and
                   t.devices_for("reference_branch") == ("ref",) for t in found)
    region = current_polarization_branch(
        CircuitGraph(c, vdd_nets={"vdd"}, vss_nets={"vss"}),
        group.reference, group.reference_input,
        output_devices=group.output_devices, output_nets=group.output_nets)
    assert region.rejection == "mirror_output_net:out2"


def test_output_feedback_through_capacitor_is_also_rejected():
    c = circuit(passive("feed", "resistor", "vdd", "bias"),
                passive("feedback", "capacitor", "out", "bias"),
                ports=("vdd", "vss"))
    assert not biases(c)


def test_external_reference_port_does_not_bypass_output_independence():
    c = circuit(passive("feedback", "resistor", "out", "bias"),
                ports=("vdd", "vss", "bias"))
    assert not biases(c)


def test_independent_outputs_share_one_reference_qualification():
    c = circuit(passive("feed", "resistor", "vdd", "bias"),
                mos("output2", "out2", "bias"),
                ports=("vdd", "vss", "out", "out2"))
    found = biases(c)
    assert len(found) == 2
    assert all(dict(t.properties)["output_independence"] == "whole_reference_group" for t in found)
    assert all({net for role, net in t.nets if role.startswith("group_output_")} ==
               {"out", "out2"} for t in found)
