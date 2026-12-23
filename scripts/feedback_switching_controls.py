"""Authored structural controls for feedback, switches and CMOS signal cycles.

Uses synthetic canonical devices and explicit stage witnesses to isolate the
new relations. No published case is recognized and no simulator is invoked.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, replace
import hashlib
import itertools
import json
from pathlib import Path
import sys

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))

from spice_canonical.canonical_netlist import BlackBox, Circuit, Connection, Device  # noqa: E402
from netlist_decomposition.engine import BlockCandidate, BlockIndex, CircuitGraph  # noqa: E402
from netlist_decomposition.feedback import resolve_feedback_geometry, resolve_feedback_relations  # noqa: E402
from netlist_decomposition.switching import resolve_switching_geometry, resolve_switching_relations  # noqa: E402
from recognition_corpus import signature  # noqa: E402

RAILS = {"vdd_nets": ["high"], "vss_nets": ["low"]}
KINDS = {"resistive_combining_network", "source_output_local_feedback", "resistive_input_connection",
         "capacitor_signal_connection", "complementary_switch_channel", "switched_capacitor_attachment",
         "rail_fed_cmos_pair", "cmos_signal_cycle"}


def mos(name, drain, gate, source, kind="nmos", bulk=None):
    bulk = bulk or ("low" if kind == "nmos" else "high")
    return Device(name, kind, tuple(Connection(pin, net) for pin, net in
                                   zip(("d", "g", "s", "b"), (drain, gate, source, bulk))))


def passive(name, kind, first, second, reverse=False):
    if reverse:
        first, second = second, first
    return Device(name, kind, (Connection("p", first), Connection("n", second)))


def fixture(name, devices, expected, *, stages=(), rails=None, pins=(), predicates=()):
    return {"name": name, "circuit": Circuit(name, pins, tuple(devices)),
            "expected": {kind: expected.get(kind, 0) for kind in KINDS},
            "stages": stages, "rails": RAILS if rails is None else rails,
            "predicates": predicates}


def alter(device, pin, net):
    return replace(device, connections=tuple(replace(c, net=net) if c.pin == pin else c
                                              for c in device.connections))


def malformed(device):
    for pin in ("d", "g", "s"):
        yield "missing_" + pin, replace(device, connections=tuple(c for c in device.connections if c.pin != pin))
        yield "empty_" + pin, alter(device, pin, "")
        yield "duplicate_" + pin, replace(device, connections=(*device.connections, Connection(pin, "another")))


def network(reverse=(False, False)):
    return (passive("R1", "resistor", "left", "sense", reverse[0]),
            passive("R2", "resistor", "sense", "right", reverse[1]))


def stage(name, input_net, output_net, members):
    return BlockCandidate("amplification_stage_candidate", frozenset(members),
                          nets=(("in_1", input_net), ("out_1", output_net)),
                          properties=(("fixture", name),))


def switch(reverse_n=False, reverse_p=True):
    n = ("b", "a") if reverse_n else ("a", "b")
    p = ("b", "a") if reverse_p else ("a", "b")
    return mos("N", n[0], "cn", n[1]), mos("P", p[0], "cp", p[1], "pmos")


def inverter(index, input_net, output_net, *, fed=False, shared=False):
    suffix = "S" if shared else str(index)
    low, high = (f"nl{suffix}", f"ph{suffix}") if fed else ("low", "high")
    core = (mos(f"N{index}", output_net, input_net, low),
            mos(f"P{index}", output_net, input_net, high, "pmos"))
    feeds = () if not fed else (mos(f"NF{suffix}", low, "nbias", "low"),
                                mos(f"PF{suffix}", high, "pbias", "high", "pmos"))
    return core + feeds


def ring(size=3, *, fed=False, buffer=False, shared=False):
    devices = {}
    for index in range(size):
        for device in inverter(index, f"o{(index - 1) % size}", f"o{index}", fed=fed, shared=shared):
            devices[device.name] = device
    if buffer:
        for device in inverter("B", f"o{size - 1}", "buffer"):
            devices[device.name] = device
    return tuple(devices.values())


def cases():
    for orientation in itertools.product((False, True), repeat=2):
        yield fixture(f"combining_orientation_{orientation}", network(orientation),
                      {"resistive_combining_network": 1})
    for label, addition, pins, count, loading in (
        ("gate_loaded", (mos("M", "o", "sense", "low"),), (), 1, "mos_gate_only"),
        ("current_loaded", (passive("I", "isource", "sense", "low"),), (), 1, "other"),
        ("third_branch", (passive("R3", "resistor", "sense", "third"),), (), 3, "other"),
        ("junction_port", (), ("sense",), 1, "none"),
        ("opaque_loaded", (Device("X", "cell", (Connection("x", "sense"),),
                                  black_box=BlackBox("opaque", "named")),), (), 1, "other"),
    ):
        yield fixture("combining_" + label, network() + addition, {"resistive_combining_network": count},
                      pins=pins, predicates=(("junction_loading", lambda ts, value=loading:
                          all(dict(t.properties)["junction_loading"] == value for t in ts
                              if t.kind == "resistive_combining_network")),))
    for rail in ("left", "sense", "right"):
        yield fixture("combining_rail_" + rail, network(), {},
                      rails={"vdd_nets": ["high", rail], "vss_nets": ["low"]})
    yield fixture("combining_parallel_resistors", (network()[0], passive("R2", "resistor", "sense", "left")), {})
    for label, resistor in (
        ("unknown_wrapper", replace(network()[0], black_box=BlackBox("Rcell", "named"))),
        ("wrong_pins", replace(network()[0], connections=(Connection("1", "left"), Connection("2", "sense")))),
        ("duplicate_pin", replace(network()[0], connections=(Connection("p", "left"), Connection("p", "sense")))),
        ("empty_pin", replace(network()[0], connections=(Connection("p", ""), Connection("n", "sense")))),
        ("third_pin", replace(network()[0], connections=network()[0].connections + (Connection("b", "low"),))),
    ):
        yield fixture("combining_" + label, (resistor, network()[1]), {})

    for kind, rail in (("nmos", "low"), ("pmos", "high")):
        feedback = (mos("F", "sense", "input", "output", kind),
                    mos("B", "output", "sense", rail, kind))
        yield fixture(kind + "_local_feedback", feedback, {"source_output_local_feedback": 1},
                      predicates=(("literal_loop", lambda ts: any(
                          t.kind == "source_output_local_feedback" and t.members == {"F", "B"}
                          and t.net_for("input") == "input" and t.net_for("output") == "output"
                          and t.net_for("feedback_node") == "sense" for t in ts)),))
        yield fixture(kind + "_feedback_unknown_return", feedback, {}, rails={})
        yield fixture(kind + "_feedback_aliased_rail", feedback, {},
                      rails={"vdd_nets": ["high", "low"], "vss_nets": ["high", "low"]})
        for label, pins in (("broken_gate", ("g", "elsewhere")), ("broken_drain", ("d", "elsewhere")),
                            ("wrong_rail", ("s", "high" if kind == "nmos" else "low"))):
            yield fixture(kind + "_feedback_" + label, (feedback[0], alter(feedback[1], *pins)), {})
        for label, device in malformed(feedback[0]):
            yield fixture(kind + "_feedback_" + label, (device, feedback[1]), {})
        yield fixture(kind + "_feedback_opposite_polarity", (feedback[0], replace(feedback[1], type="pmos" if kind == "nmos" else "nmos")), {})
        yield fixture(kind + "_feedback_unknown_polarity", (replace(feedback[0], type="mosfet"), feedback[1]), {})
        yield fixture(kind + "_feedback_diode_input", (alter(feedback[0], "g", "sense"), feedback[1]), {})
        yield fixture(kind + "_feedback_source_gate", (alter(feedback[0], "g", "output"), feedback[1]), {})
        for input_rail in ("high", "low"):
            yield fixture(kind + "_feedback_input_rail_" + input_rail,
                          (alter(feedback[0], "g", input_rail), feedback[1]),
                          {"source_output_local_feedback": 1}, predicates=(("rail_input_scope", lambda ts:
                              all(dict(t.properties)["input_scope"] == "rail" for t in ts
                                  if t.kind == "source_output_local_feedback")),))

    input_mos = mos("A", "out", "sense", "low")
    seed = stage("sense_stage", "sense", "out", ("A",))
    yield fixture("combining_stage_attachment", network() + (input_mos,),
                  {"resistive_combining_network": 1, "resistive_input_connection": 1}, stages=(seed,))
    for label, changed in (
        ("unbound_input", replace(seed, nets=(("in_1", "left"), ("out_1", "out")))),
        ("wrong_stage_kind", replace(seed, kind="differential_pair_candidate")),
        ("shared_members", replace(seed, members=seed.members | {"R1"})),
    ):
        yield fixture("combining_" + label, network() + (input_mos,),
                      {"resistive_combining_network": 1}, stages=(changed,))

    amos, bmos = mos("A", "send", "input", "low"), mos("B", "out", "receive", "low")
    stages = (stage("producer", "input", "send", ("A",)), stage("consumer", "receive", "out", ("B",)))
    for reverse in (False, True):
        yield fixture("capacitor_stage_connection_" + str(reverse),
                      (amos, bmos, passive("C", "capacitor", "send", "receive", reverse)),
                      {"capacitor_signal_connection": 1}, stages=stages)
    for label, capacitor, seeds in (
        ("wrong_endpoint", passive("C", "capacitor", "send", "input"), stages),
        ("opaque", replace(passive("C", "capacitor", "send", "receive"), black_box=BlackBox("Ccell", "named")), stages),
        ("shared_stage_members", passive("C", "capacitor", "send", "receive"),
         (stages[0], replace(stages[1], members={"A", "B"}))),
        ("owned_capacitor", passive("C", "capacitor", "send", "receive"),
         (replace(stages[0], members={"A", "C"}), stages[1])),
        ("unrepresented_output", passive("C", "capacitor", "fake", "receive"),
         (replace(stages[0], nets=(("in_1", "input"), ("out_1", "fake"))), stages[1])),
    ):
        yield fixture("capacitor_stage_" + label, (amos, bmos, capacitor), {}, stages=seeds)

    for no, po in itertools.product((False, True), repeat=2):
        yield fixture(f"switch_orientation_{no}_{po}", switch(no, po), {"complementary_switch_channel": 1})
    for label, device in malformed(switch()[0]):
        yield fixture("switch_" + label, (device, switch()[1]), {})
    for label, n, p in (
        ("only_one_shared_endpoint", switch()[0], alter(switch()[1], "s", "other")),
        ("unknown_polarity", replace(switch()[0], type="mosfet"), switch()[1]),
        ("same_polarity", switch()[0], replace(switch()[1], type="nmos")),
        ("shorted_channel", alter(switch()[0], "d", "b"), switch()[1]),
        ("channel_control", alter(switch()[0], "g", "a"), switch()[1]),
    ):
        yield fixture("switch_" + label, (n, p), {})
    yield fixture("switch_declared_channel_rail_is_retained", switch(), {"complementary_switch_channel": 1},
                  rails={"vdd_nets": ["a"], "vss_nets": ["b"]})
    yield fixture("switch_controls_on_rails_are_unqualified", (alter(switch()[0], "g", "high"), alter(switch()[1], "g", "low")),
                  {"complementary_switch_channel": 1})
    yield fixture("switch_shared_control_retained", (switch()[0], alter(switch()[1], "g", "cn")),
                  {"complementary_switch_channel": 1}, predicates=(("shared_control", lambda ts:
                      all(dict(t.properties)["controls"] == "shared_unqualified" for t in ts
                          if t.kind == "complementary_switch_channel")),))
    for cap_end in ("a", "b"):
        for reverse in (False, True):
            yield fixture(f"capacitor_switch_{cap_end}_{reverse}", switch() + (passive("C", "capacitor", cap_end, "hold", reverse),),
                          {"complementary_switch_channel": 1, "switched_capacitor_attachment": 1})
    yield fixture("capacitor_across_switch", switch() + (passive("C", "capacitor", "a", "b"),),
                  {"complementary_switch_channel": 1, "switched_capacitor_attachment": 2},
                  predicates=(("across_channel", lambda ts: all(dict(t.properties)["capacitor_across_channel"] == "true"
                      for t in ts if t.kind == "switched_capacitor_attachment")),))
    for label, cap in (
        ("gate_only", passive("C", "capacitor", "cn", "hold")),
        ("bulk_only", passive("C", "capacitor", "low", "hold")),
        ("unknown_wrapper", replace(passive("C", "capacitor", "a", "hold"), black_box=BlackBox("Ccell", "named"))),
        ("shorted", passive("C", "capacitor", "a", "a")),
    ):
        yield fixture("capacitor_switch_" + label, switch() + (cap,), {"complementary_switch_channel": 1})

    for size in (2, 3, 5):
        for fed in (False, True):
            yield fixture(f"cycle_{size}_fed_{fed}", ring(size, fed=fed),
                          {"rail_fed_cmos_pair": size, "cmos_signal_cycle": 1},
                          predicates=(("length_and_parity", lambda ts, n=size: all(
                              dict(t.properties)["stage_count"] == str(n)
                              and dict(t.properties)["parity"] == ("odd" if n % 2 else "even")
                              for t in ts if t.kind == "cmos_signal_cycle")),))
    yield fixture("cycle_with_external_buffer", ring(3, fed=True, buffer=True),
                  {"rail_fed_cmos_pair": 4, "cmos_signal_cycle": 1},
                  predicates=(("buffer_excluded", lambda ts: all(not ({"NB", "PB"} & t.members)
                      for t in ts if t.kind == "cmos_signal_cycle")),))
    yield fixture("cycle_shared_feed_retained", ring(3, fed=True, shared=True),
                  {"rail_fed_cmos_pair": 3, "cmos_signal_cycle": 1},
                  predicates=(("shared_feed_witness", lambda ts: all(set(t.devices_for("feed_devices")) == {"NFS", "PFS"}
                      for t in ts if t.kind == "cmos_signal_cycle")),))
    yield fixture("two_disjoint_cycles", ring(2) + tuple(replace(d, name=d.name + "Z", connections=tuple(
        replace(c, net=c.net + "Z") if c.net.startswith("o") else c for c in d.connections)) for d in ring(3)),
                  {"rail_fed_cmos_pair": 5, "cmos_signal_cycle": 2})
    line = inverter(0, "external", "o0") + inverter(1, "o0", "o1") + inverter(2, "o1", "o2")
    yield fixture("acyclic_inverter_chain", line, {"rail_fed_cmos_pair": 3})
    yield fixture("no_rail_declarations", ring(), {}, rails={})
    yield fixture("aliased_high_low", ring(), {}, rails={"vdd_nets": ["high", "low"], "vss_nets": ["high", "low"]})
    yield fixture("bulk_variation_is_not_logic_proof", tuple(alter(d, "b", "body") for d in ring()),
                  {"rail_fed_cmos_pair": 3, "cmos_signal_cycle": 1})
    for label, device in malformed(ring()[0]):
        yield fixture("cycle_" + label, (device, *ring()[1:]), {"rail_fed_cmos_pair": 2})
    for label, pin, net in (("gate_split", "g", "external"), ("drain_split", "d", "elsewhere"),
                            ("wrong_rail", "s", "high"), ("gate_drain_short", "g", "o0")):
        yield fixture("cycle_" + label, (alter(ring()[0], pin, net), *ring()[1:]),
                      {"rail_fed_cmos_pair": 2,
                       # Both channels now join the output to the same rail.
                       "complementary_switch_channel": int(label == "wrong_rail")})
    fed = ring(fed=True)
    for label, target, pin, net in (
        ("feed_wrong_direction", "NF0", "s", "somewhere"),
        ("feed_output_control", "NF0", "g", "o0"),
        ("feed_input_control", "NF0", "g", "o2"),
        ("feed_source_gate", "NF0", "g", "low"),
    ):
        yield fixture(label, tuple(alter(d, pin, net) if d.name == target else d for d in fed),
                      {"rail_fed_cmos_pair": 2,
                       # The output-driven feed is exactly a local two-MOS
                       # feedback geometry, even though it invalidates this
                       # rail-fed inverter interpretation.
                       "source_output_local_feedback": int(label == "feed_output_control")})
    yield fixture("diode_feed_literal_path", tuple(alter(d, "g", "nl0") if d.name == "NF0" else d for d in fed),
                  {"rail_fed_cmos_pair": 3, "cmos_signal_cycle": 1})
    yield fixture("feed_ambiguous_terminal", tuple(replace(d, connections=d.connections + (Connection("s", "remote"),))
                  if d.name == "NF0" else d for d in fed), {"rail_fed_cmos_pair": 2})
    yield fixture("feed_cannot_reuse_other_cycle_core", tuple(alter(d, "s", "o1") if d.name == "N0" else d
                  for d in ring()), {"rail_fed_cmos_pair": 2, "source_output_local_feedback": 1})
    alternative = tuple(alter(d, "s", "o2") if d.name == "N0" else d for d in ring(4))
    yield fixture("cycle_incompatible_only_feed_path", alternative, {"rail_fed_cmos_pair": 4})
    yield fixture("cycle_retains_compatible_alternative_feed", alternative + (mos("ALT", "o2", "bias", "low"),),
                  {"rail_fed_cmos_pair": 4, "cmos_signal_cycle": 1},
                  predicates=(("selected_compatible_path", lambda ts: all(t.devices_for("feed_devices") == ("ALT",)
                      for t in ts if t.kind == "cmos_signal_cycle")),))
    parallel = ring(2) + tuple(replace(d, name=d.name + "Z") for d in ring(2))
    yield fixture("parallel_signal_pairs_do_not_create_longer_cycles", parallel,
                  {"rail_fed_cmos_pair": 8, "cmos_signal_cycle": 16},
                  predicates=(("no_repeated_signal_walk", lambda ts: all(dict(t.properties)["stage_count"] == "2"
                      for t in ts if t.kind == "cmos_signal_cycle")),))


def resolve(circuit, rails, seeds=()):
    graph, blocks = CircuitGraph(circuit, **rails), BlockIndex()
    resolve_feedback_geometry(graph, blocks)
    resolve_switching_geometry(graph, blocks)
    for seed in seeds:
        blocks.add(seed, rule="Authored stage witness")
    resolve_feedback_relations(graph, blocks)
    resolve_switching_relations(graph, blocks)
    return blocks


def renamed(case, tags):
    circuit, rails, seeds = case["circuit"], case["rails"], case["stages"]
    devices = {d.name: f"D{i}" for i, d in enumerate(circuit.devices)}
    names = dict.fromkeys(c.net for d in circuit.devices for c in d.connections if c.net)
    names.update(dict.fromkeys(circuit.pins))
    names.update(dict.fromkeys(net for group in rails.values() for net in group))
    names.update(dict.fromkeys(net for seed in seeds for _, net in seed.nets if net))
    nets = {net: f"Q{i}" for i, net in enumerate(names)}
    nets[""] = ""
    other = replace(circuit, pins=tuple(nets[n] for n in circuit.pins), devices=tuple(
        replace(d, name=devices[d.name], connections=tuple(replace(c, net=nets[c.net]) for c in d.connections))
        for d in circuit.devices))
    witnesses = tuple(replace(seed, members=frozenset(devices[n] for n in seed.members),
        roles=tuple((role, tuple(devices[n] for n in ns)) for role, ns in seed.roles),
        nets=tuple((role, nets[net]) for role, net in seed.nets)) for seed in seeds)
    result = resolve(other, {k: [nets[n] for n in ns] for k, ns in rails.items()}, witnesses)
    return signature(tags) == signature(result, {v: k for k, v in devices.items()}, {v: k for k, v in nets.items()})


def run():
    rows, checks = [], []

    def check(name, success, detail=None):
        checks.append({"name": name, "passed": bool(success), **({"detail": detail} if detail is not None else {})})

    for case in cases():
        tags = tuple(resolve(case["circuit"], case["rails"], case["stages"]))
        actual = {kind: sum(t.kind == kind for t in tags) for kind in KINDS}
        check(case["name"] + "/expected_relations", actual == case["expected"], {"actual": actual, "expected": case["expected"]})
        check(case["name"] + "/rename_invariance", renamed(case, tags))
        reversed_pins = replace(case["circuit"], devices=tuple(replace(d, connections=d.connections[::-1])
                               for d in case["circuit"].devices))
        check(case["name"] + "/terminal_order_invariance", signature(tags) == signature(
              resolve(reversed_pins, case["rails"], case["stages"])))
        by_id = {t.id: t for t in tags}
        check(case["name"] + "/references_resolve", all(value in by_id for t in tags
              for key, value in t.properties if key.endswith("_tag")))
        check(case["name"] + "/operation_not_inferred", all(dict(t.properties).get("operation") == "unresolved"
              for t in tags if t.kind in KINDS))
        for label, predicate in case["predicates"]:
            check(case["name"] + "/" + label, predicate(tags))
        rows.append({"name": case["name"], "circuit": asdict(case["circuit"]), "rails": case["rails"],
                     "expected": case["expected"], "tags": [{**asdict(t), "members": sorted(t.members)} for t in tags]})
    sources = [Path(__file__), UNIT / "scripts/recognition_corpus.py",
               *sorted((UNIT / "src/netlist_decomposition").glob("*.py"))]
    return {"scope": "Authored topology controls only; no simulation or newly collected circuit execution",
            "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
            "summary": {"cases": len(rows), "checks": len(checks), "passed": sum(c["passed"] for c in checks)},
            "cases": rows, "checks": checks}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = run()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result["summary"], sort_keys=True))
    for check in result["checks"]:
        if not check["passed"]:
            print(json.dumps(check, sort_keys=True))
    return 0 if result["summary"]["checks"] == result["summary"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
