"""Authored canonical controls for neutral passive relations.

These inspect represented topology only. They do not evaluate component values,
simulate circuits, inspect hidden wrappers, or claim electrical accuracy.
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

from spice_canonical.canonical_netlist import BlackBox, Circuit, Connection, Device, Parameter  # noqa: E402
from netlist_decomposition import decompose  # noqa: E402
from netlist_decomposition.engine import BlockCandidate, BlockIndex, CircuitGraph  # noqa: E402
from netlist_decomposition.passives import resolve_passive_paths  # noqa: E402
from recognition_corpus import renamed_match, signature  # noqa: E402

RAILS = {"vdd_nets": ["vdd"], "vss_nets": ["0"]}
KINDS = {"series_rc", "resistive_divider_candidate"}


def primitive(name, kind, first, second, *, reverse=False):
    ends = (second, first) if reverse else (first, second)
    return Device(name, kind, tuple(Connection(pin, net) for pin, net in zip(("p", "n"), ends)),
                  (Parameter("value", "{unevaluated_value}"),))


def rc(reverse_r=False, reverse_c=False):
    return (primitive("R", "resistor", "a", "junction", reverse=reverse_r),
            primitive("C", "capacitor", "junction", "b", reverse=reverse_c))


def divider(reverse_upper=False, reverse_lower=False):
    return (primitive("RU", "resistor", "input", "tap", reverse=reverse_upper),
            primitive("RL", "resistor", "tap", "0", reverse=reverse_lower))


def cases():
    for r, c in itertools.product((False, True), repeat=2):
        yield {"name": f"rc_orientation_{int(r)}{int(c)}", "devices": rc(r, c), "rc": 1, "divider": 0}
    for name, addition, pins, rails in (
        ("junction_gate", (Device("M", "nmos", (Connection("g", "junction"),)),), (), RAILS),
        ("junction_capacitor", (primitive("C2", "capacitor", "junction", "extra"),), (), RAILS),
        ("junction_resistor", (primitive("R2", "resistor", "junction", "extra"),), (), RAILS),
        ("junction_source", (primitive("V", "vsource", "junction", "extra"),), (), RAILS),
        ("junction_opaque_load", (Device("X", "cell", (Connection("1", "junction"),), black_box=BlackBox("unknown", "positional")),), (), RAILS),
        ("junction_port", (), ("junction",), RAILS),
        ("junction_vdd", (), (), {"vdd_nets": ["junction"], "vss_nets": ["0"]}),
        ("junction_vss", (), (), {"vdd_nets": ["vdd"], "vss_nets": ["junction"]}),
    ):
        yield {"name": "rc_" + name, "devices": rc() + addition, "pins": pins,
               "rails": rails, "rc": 0, "divider": 0}
    yield {"name": "rc_loaded_port_endpoints", "devices": rc() + (
        Device("M", "mosfet", (Connection("g", "a"),)), primitive("I", "isource", "b", "0")),
        "pins": ("a", "b"), "rc": 1, "divider": 0}
    yield {"name": "rc_no_rail_requirement", "devices": rc(), "rails": {}, "rc": 1, "divider": 0}
    yield {"name": "parallel_rc", "devices": (primitive("R", "resistor", "a", "b"),
        primitive("C", "capacitor", "a", "b")), "rc": 0, "divider": 0}
    yield {"name": "capacitor_only", "devices": (rc()[1],), "rc": 0, "divider": 0}

    for name, malformed in (
        ("missing_terminal", (Connection("p", "junction"),)),
        ("duplicate_terminal", (Connection("p", "a"), Connection("p", "junction"))),
        ("unnamed_terminal", (Connection("1", "a"), Connection("2", "junction"))),
        ("extra_terminal", (Connection("p", "a"), Connection("n", "junction"), Connection("b", "extra"))),
        ("shorted", (Connection("p", "junction"), Connection("n", "junction"))),
        ("empty_net", (Connection("p", ""), Connection("n", "junction"))),
    ):
        yield {"name": "rc_" + name, "devices": (replace(rc()[0], connections=malformed), rc()[1]), "rc": 0, "divider": 0}
    for which in (0, 1):
        devices = list(rc())
        devices[which] = replace(devices[which], black_box=BlackBox("passive_wrapper", "named"))
        yield {"name": f"rc_opaque_primitive_type_{which}", "devices": tuple(devices), "rc": 0, "divider": 0}
    yield {"name": "opaque_unmapped_resistor", "devices": (replace(rc()[0], type="res_cell"), rc()[1]), "rc": 0, "divider": 0}

    for upper, lower in itertools.product((False, True), repeat=2):
        yield {"name": f"divider_orientation_{int(upper)}{int(lower)}", "devices": divider(upper, lower),
               "rc": 0, "divider": 1, "loading": "none", "scope": "undeclared"}
    for name, addition, pins, loading, expected in (
        ("gate", (Device("M", "nmos", (Connection("g", "tap"),)),), (), "mos_gate_only", 1),
        ("generic_gate", (Device("M", "mosfet", (Connection("g", "tap"),)),), (), "mos_gate_only", 1),
        ("port", (), ("tap",), "none", 1),
        ("port_with_gate", (Device("M", "pmos", (Connection("g", "tap"),)),), ("tap",), "mos_gate_only", 1),
        ("drain", (Device("M", "nmos", (Connection("d", "tap"),)),), (), "other", 1),
        ("diode_connected_mos", (Device("M", "nmos", (Connection("g", "tap"), Connection("d", "tap"))),), (), "other", 1),
        ("capacitor", (primitive("C", "capacitor", "tap", "0"),), (), "other", 1),
        ("ideal_source", (primitive("I", "isource", "tap", "0"),), (), "other", 1),
        ("opaque_load", (Device("X", "cell", (Connection("g", "tap"),), black_box=BlackBox("unknown", "named")),), (), "other", 1),
        ("extra_resistor", (primitive("R3", "resistor", "tap", "extra"),), (), "other", 0),
        ("opaque_resistor_branch", (replace(primitive("R3", "resistor", "tap", "extra"), black_box=BlackBox("res_cell", "named")),), (), "other", 0),
        ("input_resistor_load", (primitive("R3", "resistor", "input", "extra"),), (), "none", 1),
    ):
        yield {"name": "divider_" + name, "devices": divider() + addition, "pins": pins,
               "rc": 0, "divider": expected, "loading": loading, "scope": "port" if pins else "undeclared"}
    for name, rails in (
        ("undeclared_return", {}),
        ("wrong_declared_return", {"vss_nets": ["another"], "vdd_nets": ["vdd"]}),
        ("input_is_rail", {"vss_nets": ["0"], "vdd_nets": ["input"]}),
        ("tap_is_rail", {"vss_nets": ["0"], "vdd_nets": ["tap"]}),
        ("input_second_vss", {"vss_nets": ["0", "input"], "vdd_nets": ["vdd"]}),
    ):
        yield {"name": "divider_" + name, "devices": divider(), "rails": rails, "rc": 0, "divider": 0}
    yield {"name": "divider_opaque_upper", "devices": (replace(divider()[0], black_box=BlackBox("res_cell", "named")), divider()[1]),
           "rc": 0, "divider": 0}
    yield {"name": "divider_shorted_upper", "devices": (primitive("RU", "resistor", "tap", "tap"), divider()[1]),
           "rc": 0, "divider": 0}
    yield {"name": "independent_passive_relations", "devices": rc() + divider(), "rc": 1, "divider": 1,
           "loading": "none", "scope": "undeclared"}


def serial(tag):
    return {**asdict(tag), "members": sorted(tag.members)}


def passive_tags(tags):
    return tuple(tag for tag in tags if tag.kind in KINDS)


def rename_preserving_missing(circuit, tags, rails):
    if all(pin.net for device in circuit.devices for pin in device.connections):
        return renamed_match(circuit, tags, rails)
    # The deliberately malformed empty-net sentinel is not a name. Converting
    # it to N* would repair the fixture rather than rename the same topology.
    devices = {device.name: f"D{i}" for i, device in enumerate(circuit.devices)}
    present = dict.fromkeys(net for device in circuit.devices for pin in device.connections
                            if (net := pin.net))
    present.update(dict.fromkeys(circuit.pins))
    present.update(dict.fromkeys(net for group in rails.values() for net in group))
    nets = {net: f"N{i}" for i, net in enumerate(present)}
    nets[""] = ""
    renamed = replace(circuit, pins=tuple(nets[net] for net in circuit.pins), devices=tuple(
        replace(device, name=devices[device.name], connections=tuple(
            replace(pin, net=nets[pin.net]) for pin in device.connections)) for device in circuit.devices))
    other = decompose(renamed, **{key: [nets[net] for net in group] for key, group in rails.items()})
    return signature(tags) == signature(other, {value: key for key, value in devices.items()},
                                       {value: key for key, value in nets.items()})


def run():
    checks, rows = [], []

    def check(name, result, detail=None):
        checks.append({"name": name, "passed": bool(result), **({"detail": detail} if detail is not None else {})})

    for case in cases():
        name, rails = case["name"], case.get("rails", RAILS)
        circuit = Circuit(name, case.get("pins", ()), case["devices"])
        graph, blocks = CircuitGraph(circuit, **rails), BlockIndex()
        seed = BlockCandidate("authored_prior_evidence", frozenset({circuit.devices[0].name}), properties=(("keep", "unchanged"),))
        blocks.add(seed, rule="Authored unrelated evidence")
        before = blocks.as_tuple()
        resolve_passive_paths(graph, blocks)
        tags = passive_tags(blocks)
        rc_tags = [t for t in tags if t.kind == "series_rc"]
        dividers = [t for t in tags if t.kind == "resistive_divider_candidate"]
        check(name + "/counts", len(rc_tags) == case["rc"] and len(dividers) == case["divider"],
              {"series_rc": len(rc_tags), "divider": len(dividers)})
        check(name + "/prior_evidence_preserved", blocks.as_tuple()[:len(before)] == before)
        after = blocks.as_tuple()
        resolve_passive_paths(graph, blocks)
        check(name + "/idempotent", blocks.as_tuple() == after)
        check(name + "/neutral_level_two", all(t.level == 2 and dict(t.properties).get("operation") == "unresolved"
              and not {"ratio", "gain", "compensation", "stage_index"} & dict(t.properties).keys() for t in tags))
        if rc_tags:
            tag = rc_tags[0]
            check(name + "/rc_roles_and_nets", tag.members == {"R", "C"}
                  and tag.devices_for("resistor") == ("R",) and tag.devices_for("capacitor") == ("C",)
                  and dict(tag.nets) == {"resistor_end": "a", "capacitor_end": "b", "junction": "junction"})
        if dividers:
            tag = dividers[0]
            check(name + "/divider_roles_and_nets", tag.members == {"RU", "RL"}
                  and tag.devices_for("upper_resistor") == ("RU",) and tag.devices_for("lower_resistor") == ("RL",)
                  and dict(tag.nets) == {"input": "input", "tap": "tap", "return": "0"})
            props = dict(tag.properties)
            check(name + "/loading_and_scope", props.get("tap_loading") == case["loading"]
                  and props.get("tap_scope") == case["scope"])
        integrated = decompose(circuit, **rails)
        check(name + "/structure_integration", signature(passive_tags(integrated)) == signature(tags))
        check(name + "/rename", rename_preserving_missing(circuit, integrated, rails))
        reordered = decompose(replace(circuit, devices=tuple(reversed(circuit.devices))), **rails)
        check(name + "/occurrence_order_independent", signature(passive_tags(reordered)) == signature(tags))
        if name == "independent_passive_relations":
            for level in (1, 2, 3, 4):
                limited = decompose(circuit, max_level=level, **rails)
                check(name + f"/max_level_{level}", all(t.level is None or t.level <= level for t in limited)
                      and len(passive_tags(limited)) == (2 if level >= 2 else 0))
        rows.append({"name": name, "canonical_circuit": asdict(circuit), "rails": rails,
                     "interpretations": [serial(t) for t in tags]})

    sources = [Path(__file__), UNIT / "scripts/recognition_corpus.py", *sorted((UNIT / "src/netlist_decomposition").glob("*.py"))]
    return {"scope": "Source-authored canonical passive connectivity controls; no component-value evaluation, simulation, opaque-wrapper inference or accuracy claim",
            "python": sys.version,
            "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
            "circuits": rows, "checks": checks, "passed": sum(c["passed"] for c in checks), "total": len(checks)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"{result['passed']}/{result['total']} passive-relation controls pass; {args.output}")
    for check in result["checks"]:
        if not check["passed"]:
            print("FAILED", check["name"], check.get("detail", ""))
    return int(result["passed"] != result["total"])


if __name__ == "__main__":
    raise SystemExit(main())
