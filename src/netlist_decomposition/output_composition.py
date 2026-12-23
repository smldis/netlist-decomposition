"""Feed and driver incidence for local analog output subnetworks.

These relations retain literal terminal orientation and existing bias/stage
evidence. They do not introduce paper stages or prove buffer function, fixed
current, independent inputs, conduction state, gain or stability.
"""

from __future__ import annotations

from itertools import combinations, product

from netlist_decomposition import mos
from netlist_decomposition.engine import BlockCandidate, BlockIndex, CircuitGraph
from netlist_decomposition.feedback import _interfaces
from netlist_decomposition.mos_interfaces import resolve_mos_terminals
from netlist_decomposition.signal_paths import _cover, _feed_segments


_RULE = "Analog output feed and driver incidence"
_STAGES = frozenset(("amplification_stage", "amplification_stage_candidate"))


def _pins(graph, name, *, normal=True):
    device = graph.devices.get(name)
    if device is None or mos.mos_polarity(device) is None:
        return None
    terminals = resolve_mos_terminals(device)
    pins = terminals.as_pins() if terminals is not None else None
    if (pins is None
            or pins["d"] == pins["s"] or pins["g"] == pins["s"]
            or normal and pins["g"] == pins["d"]):
        return None
    return pins


def _rail(graph, kind, net):
    expected, opposite = ((graph.vss_nets, graph.vdd_nets) if kind == "nmos"
                          else (graph.vdd_nets, graph.vss_nets))
    return net in expected - opposite


def _body_nets(graph, roles):
    bindings = []
    for role, name in roles:
        terminals = resolve_mos_terminals(graph.devices[name])
        if terminals is not None:
            bindings.append((f"{role}_body", terminals.body))
            for region in ("pwell", "nwell"):
                net = getattr(terminals, region)
                if net is not None:
                    bindings.append((f"{role}_{region}", net))
    return tuple(bindings)


def _body_properties(graph, roles):
    return tuple((f"{role}_body_basis", terminals.body_basis) for role, name in roles
                 if (terminals := resolve_mos_terminals(graph.devices[name])) is not None
                 and terminals.body_basis == "implicit_source_tie")


def _others(graph, net, members):
    return tuple(dict.fromkeys(pin.device for pin in graph.incidents(net)
                               if pin.device not in members))


def _feedback_geometry(graph, tag):
    first, second = tag.devices_for("source_output_device"), tag.devices_for("feedback_device")
    if len(first) != 1 or len(second) != 1 or first == second:
        return None
    a, b = _pins(graph, first[0]), _pins(graph, second[0])
    if (a is None or b is None or tag.members != frozenset((*first, *second))
            or not mos.same_polarity(graph.devices[first[0]], graph.devices[second[0]])
            or {a["d"], a["s"]} & graph.supply_nets
            or b["d"] != a["s"] or b["g"] != a["d"]
            or not _rail(graph, graph.devices[second[0]].type, b["s"])):
        return None
    nets = (("input", a["g"]), ("output", a["s"]),
            ("feedback_node", a["d"]), ("return", b["s"]))
    return nets if all(tag.net_for(key) == net for key, net in nets) else None


def _feedback_feeds(graph, blocks):
    by_id = {tag.id: tag for tag in blocks}
    support = _feed_segments(graph, blocks)
    for feedback in blocks.of_kind("source_output_local_feedback"):
        nets = _feedback_geometry(graph, feedback)
        if nets is None:
            continue
        source_device, = feedback.devices_for("source_output_device")
        kind = "pmos" if graph.devices[source_device].type == "nmos" else "nmos"
        for stack in blocks.of_kind("transistor_stack"):
            names = stack.devices_for("ordered_devices")
            if (not names or len(set(names)) != len(names)
                    or stack.members != frozenset(names) or stack.members & feedback.members):
                continue
            bindings = tuple(_pins(graph, name, normal=False) for name in names)
            if (any(p is None for p in bindings)
                    or any(graph.devices[name].type != kind for name in names)):
                continue
            first, last = bindings[0], bindings[-1]
            if (not _rail(graph, kind, first["s"])
                    or last["d"] != feedback.net_for("feedback_node")
                    or stack.net_for("source") != first["s"] or stack.net_for("drain") != last["d"]
                    or any(a["d"] != b["s"] for a, b in zip(bindings, bindings[1:]))
                    or len({first["s"], *(p["d"] for p in bindings)}) != len(names) + 1
                    or any(p["d"] in graph.supply_nets for p in bindings)):
                continue
            # A witness's reference branch cannot be part of the feedback
            # core or another segment of its own proposed feeding path.
            allowed = tuple(item for item in support
                            if not by_id[item.tag_id].members & feedback.members
                            and not (by_id[item.tag_id].members - set(item.names)) & stack.members)
            covered = _cover(names, allowed)
            if not covered:
                continue
            members = feedback.members | stack.members
            roles = [*feedback.roles, ("feeding_stack", names),
                     ("feedback_node_other_devices", _others(graph, last["d"], members)),
                     ("output_other_devices", _others(graph, feedback.net_for("output"), members))]
            props = [("feedback_tag", feedback.id), ("feed_segment_count", str(len(covered))),
                     ("mos_type", graph.devices[source_device].type),
                     ("input_scope", "rail" if feedback.net_for("input") in graph.supply_nets else
                      "port" if feedback.net_for("input") in graph.circuit.pins else "undeclared")]
            for i, witness in enumerate(covered, 1):
                roles.append((f"feed_segment_{i}", witness.names))
                props.extend(((f"feed_segment_{i}_basis", witness.kind),
                              (f"feed_segment_{i}_tag", witness.tag_id)))
            device_roles = (("source_output", source_device),
                            ("feedback", feedback.devices_for("feedback_device")[0]),
                            *((f"feed_{i}", name) for i, name in enumerate(names, 1)))
            blocks.add(BlockCandidate(
                "source_output_feedback_feed", members, tuple(roles),
                (*nets, ("feed_return", first["s"]),
                 *((f"feed_control_{i}", p["g"]) for i, p in enumerate(bindings, 1)),
                 *_body_nets(graph, device_roles)),
                (*props, *_body_properties(graph, device_roles),
                 ("scope", "represented_subnetwork"), ("operation", "unresolved")),
            ), rule=_RULE)


def _pairs(graph, blocks):
    normals = tuple((d, p) for d in graph.circuit.devices if (p := _pins(graph, d.name)) is not None)
    ns = tuple((d, p) for d, p in normals if d.type == "nmos" and _rail(graph, d.type, p["s"]))
    ps = tuple((d, p) for d, p in normals if d.type == "pmos" and _rail(graph, d.type, p["s"]))
    for (n, np), (p, pp) in product(ns, ps):
        if (np["d"] != pp["d"] or np["g"] == pp["g"]
                or {np["d"], np["g"], pp["g"]} & graph.supply_nets):
            continue
        members = frozenset((n.name, p.name))
        blocks.add(BlockCandidate(
            "dual_control_output_pair", members,
            (("n_device", (n.name,)), ("p_device", (p.name,)),
             ("output_other_devices", _others(graph, np["d"], members))),
            (("output", np["d"]), ("n_control", np["g"]), ("p_control", pp["g"]),
             ("low_return", np["s"]), ("high_return", pp["s"]),
             *_body_nets(graph, (("n", n.name), ("p", p.name)))),
            (*_body_properties(graph, (("n", n.name), ("p", p.name))),
             ("control_relation", "distinct_nets"), ("scope", "represented_subnetwork"),
             ("operation", "unresolved")),
        ), rule=_RULE)


def _stage_connections(graph, blocks):
    stages = tuple(tag for tag in blocks if tag.kind in _STAGES)
    for pair in blocks.of_kind("dual_control_output_pair"):
        attachments = {"n": [], "p": []}
        for stage in stages:
            if pair.members & stage.members:
                continue
            for terminal, output in _interfaces(graph, stage, "out_"):
                for branch in ("n", "p"):
                    if output != pair.net_for(f"{branch}_control"):
                        continue
                    producer = tuple(name for name in graph.devices if name in stage.members)
                    blocks.add(BlockCandidate(
                        "output_pair_stage_connection", pair.members | stage.members,
                        (("n_device", pair.devices_for("n_device")),
                         ("p_device", pair.devices_for("p_device")), ("producer", producer)),
                        (("signal", output), ("output", pair.net_for("output"))),
                        (("pair_tag", pair.id), ("producer_tag", stage.id),
                         ("producer_output", terminal), ("controlled_branch", branch),
                         ("connection", "direct_net"), ("operation", "unresolved")),
                    ), rule=_RULE)
                    attachments[branch].append((stage, terminal, producer))
        for (n, nt, nn), (p, pt, pn) in product(attachments["n"], attachments["p"]):
            # One multi-output producer is legitimate. Two overlapping stage
            # interpretations are not two compatible producer witnesses.
            if n.id != p.id and n.members & p.members:
                continue
            blocks.add(BlockCandidate(
                "stage_driven_output_pair", pair.members | n.members | p.members,
                (("n_device", pair.devices_for("n_device")),
                 ("p_device", pair.devices_for("p_device")),
                 ("n_producer", nn), ("p_producer", pn)), pair.nets,
                (("pair_tag", pair.id), ("n_producer_tag", n.id), ("p_producer_tag", p.id),
                 ("n_producer_output", nt), ("p_producer_output", pt),
                 *_body_properties(graph, (("n", pair.devices_for("n_device")[0]),
                                           ("p", pair.devices_for("p_device")[0]))),
                 ("producer_relation", "same_stage" if n.id == p.id else "device_disjoint_stages"),
                 ("scope", "represented_subnetwork"), ("operation", "unresolved")),
            ), rule=_RULE)


def _source_output_pairs(graph, blocks):
    """Complementary source outputs with explicit oriented drain-to-rail paths.

    Reuse the bounded one-to-three-device stack witnesses. An NMOS path ends
    at a high drain rail; a PMOS path ends at a low drain rail. Other channel
    attachments remain recorded, so a branched path is not called exclusive.
    """
    paths = []
    for stack in blocks.of_kind("transistor_stack"):
        names = stack.devices_for("ordered_devices")
        ps = tuple(_pins(graph, n) for n in names)
        if (not names or len(set(names)) != len(names) or stack.members != frozenset(names)
                or any(p is None for p in ps)):
            continue
        kind = graph.devices[names[0]].type
        target = graph.vdd_nets - graph.vss_nets if kind == "nmos" else graph.vss_nets - graph.vdd_nets
        if (any(graph.devices[n].type != kind for n in names) or ps[0]["s"] in graph.supply_nets
                or ps[-1]["d"] not in target or stack.net_for("source") != ps[0]["s"]
                or stack.net_for("drain") != ps[-1]["d"]
                or any(a["d"] != b["s"] for a, b in zip(ps, ps[1:]))
                or len({ps[0]["s"], *(p["d"] for p in ps)}) != len(names) + 1
                or any(p["d"] in graph.supply_nets for p in ps[:-1])):
            continue
        paths.append((stack, names, ps, kind))
    for (nt, nn, np, _), (pt, pn, pp, _) in product(
            (row for row in paths if row[3] == "nmos"), (row for row in paths if row[3] == "pmos")):
        if (np[0]["s"] != pp[0]["s"] or set(nn) & set(pn)
                or {np[0]["g"], pp[0]["g"]} & graph.supply_nets):
            continue
        output = np[0]["s"]
        members = nt.members | pt.members
        device_roles = tuple((f"{branch}_{i}", name) for branch, names in (("n", nn), ("p", pn))
                             for i, name in enumerate(names))
        blocks.add(BlockCandidate("complementary_source_output_pair", members,
            (("n_source_device", (nn[0],)), ("p_source_device", (pn[0],)),
             ("n_drain_path", nn), ("p_drain_path", pn),
             ("output_other_devices", _others(graph, output, members))),
            (("output", output), ("n_control", np[0]["g"]), ("p_control", pp[0]["g"]),
             ("high_rail", np[-1]["d"]), ("low_rail", pp[-1]["d"]),
             *((f"n_gate_{i}", p["g"]) for i, p in enumerate(np)),
             *((f"p_gate_{i}", p["g"]) for i, p in enumerate(pp)),
             *_body_nets(graph, device_roles)),
            (("n_stack_tag", nt.id), ("p_stack_tag", pt.id),
             ("controls", "shared" if np[0]["g"] == pp[0]["g"] else "distinct"),
             ("scope", "represented_source_output_subnetwork"), ("operation", "unresolved"),
             ("stack_length_bound", "3"), *_body_properties(graph, device_roles))), rule=_RULE)


def _gate_feeds(graph, blocks):
    passive = []
    for device in graph.circuit.devices:
        if device.type not in {"resistor", "capacitor"} or device.black_box is not None:
            continue
        pins = {p.pin: p.net for p in device.connections}
        if len(device.connections) == 2 and set(pins) == {"p", "n"} and all(pins.values()) and pins["p"] != pins["n"]:
            passive.append((device.name, device.type, (pins["p"], pins["n"])))
    for pair in blocks.of_kind("complementary_source_output_pair"):
        for branch in ("n", "p"):
            for position, name in enumerate(pair.devices_for(f"{branch}_drain_path")):
                gate = _pins(graph, name)["g"]
                resistors = [(n, next(x for x in ends if x != gate)) for n, kind, ends in passive if kind == "resistor" and gate in ends]
                capacitors = [(n, next(x for x in ends if x != gate)) for n, kind, ends in passive if kind == "capacitor" and gate in ends]
                for (rn, other_r), (cn, other_c) in product(resistors, capacitors):
                    members = pair.members | {rn, cn}
                    relation = ("output_attachment" if other_c == pair.net_for("output") else
                                "external_port_attachment" if other_c in graph.circuit.pins else "other_net_attachment")
                    blocks.add(BlockCandidate("source_output_gate_feed", frozenset(members),
                        (("source_output_devices", tuple(n for n in graph.devices if n in pair.members)),
                         ("controlled_device", (name,)), ("resistor", (rn,)), ("capacitor", (cn,)),
                         ("gate_other_devices", _others(graph, gate, frozenset({name, rn, cn})))),
                        (("gate", gate), ("resistor_endpoint", other_r), ("capacitor_endpoint", other_c),
                         ("output", pair.net_for("output"))),
                        (("pair_tag", pair.id), ("branch", branch), ("path_position", str(position)),
                         ("capacitor_relation", relation), ("claim", "separate_resistor_and_capacitor_gate_attachments"),
                         ("operation", "unresolved"))), rule=_RULE)


def _paired_source_outputs(graph, blocks):
    pairs = blocks.of_kind("complementary_source_output_pair")
    feeds = blocks.of_kind("source_output_gate_feed")
    for first, second in combinations(pairs, 2):
        if (first.members & second.members or first.net_for("output") == second.net_for("output")
                or any(first.net_for(role) != second.net_for(role) for role in ("high_rail", "low_rail"))):
            continue
        options = []
        for pair in (first, second):
            slots = [(branch, i) for branch in ("n", "p") for i, _ in enumerate(pair.devices_for(f"{branch}_drain_path"))]
            options.append([tuple(f for f in feeds if dict(f.properties)["pair_tag"] == pair.id
                                  and dict(f.properties)["branch"] == branch and dict(f.properties)["path_position"] == str(i))
                            for branch, i in slots])
        if len(options[0]) != len(options[1]) or any(not slot for slots in options for slot in slots):
            continue
        for chosen in product(*(options[0] + options[1])):
            mid = len(options[0])
            left, right = chosen[:mid], chosen[mid:]
            if any(dict(a.properties)["branch"] != dict(b.properties)["branch"]
                   or dict(a.properties)["path_position"] != dict(b.properties)["path_position"]
                   or a.net_for("resistor_endpoint") != b.net_for("resistor_endpoint") for a, b in zip(left, right)):
                continue
            inputs = []
            valid = True
            for pair, side in ((first, left), (second, right)):
                base = {f.net_for("capacitor_endpoint") for f in side if dict(f.properties)["path_position"] == "0"}
                uppers = tuple(f for f in side if dict(f.properties)["path_position"] != "0")
                if (len(base) != 1 or not uppers or any(f.net_for("capacitor_endpoint") != pair.net_for("output") for f in uppers)):
                    valid = False
                    break
                inputs.append(next(iter(base)))
            if (not valid or len(set(inputs)) != 2 or set(inputs) & (graph.supply_nets | {first.net_for("output"), second.net_for("output")})):
                continue
            passives = tuple(name for f in chosen for role in ("resistor", "capacitor") for name in f.devices_for(role))
            if len(set(passives)) != len(passives):
                continue
            members = first.members | second.members | frozenset(passives)
            blocks.add(BlockCandidate("paired_source_output_network", members,
                (("output_1_devices", tuple(n for n in graph.devices if n in first.members)),
                 ("output_2_devices", tuple(n for n in graph.devices if n in second.members)), ("gate_feed_devices", passives)),
                (("input_1", inputs[0]), ("input_2", inputs[1]), ("output_1", first.net_for("output")),
                 ("output_2", second.net_for("output")), ("high_rail", first.net_for("high_rail")), ("low_rail", first.net_for("low_rail"))),
                (("pair_1_tag", first.id), ("pair_2_tag", second.id),
                 *((f"gate_feed_{i}_tag", tag.id) for i, tag in enumerate(chosen, 1)),
                 ("claim", "paired_source_outputs_with_corresponding_resistor_references_and_capacitor_attachments"),
                 ("operation", "unresolved"))), rule=_RULE)


def resolve_output_compositions(graph: CircuitGraph, blocks: BlockIndex) -> None:
    """Append local feed and exact per-branch stage-output attachments.

    Run after feedback geometry, biases and stage recognition. A complete
    driver composition need not be a serial route: its two producing stages
    may have shared upstream ancestry. Extra branches remain visible and no
    exclusivity or whole-circuit operating behavior is asserted. Absent bodies
    use the source-tie convention; explicit bodies and PW/NW remain separate.
    """
    if len(graph.devices) != len(graph.circuit.devices):
        return
    _feedback_feeds(graph, blocks)
    _pairs(graph, blocks)
    _stage_connections(graph, blocks)
    _source_output_pairs(graph, blocks)
    _gate_feeds(graph, blocks)
    _paired_source_outputs(graph, blocks)
