"""Stage composition algorithms, scheduled within the stages phase.

Implements Abel et al. (2021) Section 7.3 on top of the pass-2 tags
produced by ``netlist_decomposition.bias`` (Algorithm 1) and
``netlist_decomposition.hl2``.  The level-3 kinds (transconductance,
load, stage bias, follower stage) and the level-4 kinds (amplification
stage, circuit bias, capacitors) are recognized in one core pass because
the inverting transconductance (Eq. 23) and its stage bias (Eq. 27/28)
are mutually dependent with the amplification stages and resolvable only
inside the stage loop. Extended composition follows in separate passes;
the end of the stages phase declares ``completes=(3, 4)``. Taxonomy and
execution order remain separate.

Level-3 recognition:

- non-inverting transconductance (Eq. 20-22): simple (``tcs``),
  complementary (``tcc``), and common-mode feedback (``tccmfb``).  A
  cascode differential pair forms a simple transconductance as one unit;
  complementary and CMFB types are built from simple pairs only;
- load via Algorithm 3, which the paper recommends over Eq. 24/25 because
  it does not require the load stacks to be recognized biases: for every
  transconductance output net, same-doping stacks whose drain sits on the
  net and whose source reaches the doping-matching declared rail (or
  another transconductance output, for folded arrangements) form the NMOS/
  PMOS load parts.  Stacks sharing a device with the transconductance are
  excluded -- without this guard the Section 4.6 false stacks (tail plus
  input device) would be picked up as loads;
- current-output stage bias (Eq. 28/29): the current biases whose drains
  sit on a transconductance source.  The index only holds Eq.-19-maximal
  current biases here, since pass 2 closes with Algorithm 1's deletion
  step;
- source-follower stage (extension, not in the paper): each pass-2
  ``source_follower`` yields a voltage-output ``stage_bias`` (the
  Eq. 26/27 flavor, though not their formulation) and the composed
  ``source_follower_stage``.

Level-4 recognition:

- non-inverting amplification stage (Eq. 30): a non-inverting
  transconductance together with its Algorithm 3 load and its
  current-output stage bias.  The connectivity conditions of Eq. 30 hold
  by construction, since load and stage bias are recognized per
  transconductance.  Stages are classified per Eq. 31-33 into the simple
  first stage ``as``, the complementary first stage ``ac``, and the CMFB
  stage ``acmfb`` by the doping of their parts; unmatched doping
  combinations keep the generic class ``aninv``;
- inverting amplification stage (Alg. 2 lines 8-26): iterating over the
  pass-2 analog inverters resolves the bidirectional dependency between
  the inverting transconductance (Eq. 23) and its stage bias.  An
  inverter with one stack gate-driven by the output of an already
  recognized stage and the other stack a current bias yields the
  ``tcinv`` transconductance, its current-output stage bias (Eq. 28),
  and an ``ainvc`` stage (Eq. 34/35).  The loop repeats until no stage
  is added, so multi-stage chains number themselves;
- symmetrical-OTA inverting stage (Eq. 36, Alg. 2 lines 17-23): searched
  only while exactly one ``ainvc`` stage exists and a simple first stage
  has a single load part containing two voltage biases.  Its stage bias
  is one voltage bias whose drain sits on the transconductance output --
  exactly the Eq. 27 voltage-output stage bias;
- circuit bias (Eq. 37): the voltage and current biases claimed by no
  amplification stage (nor, matching the follower extension, by a
  ``source_follower_stage``).  Its Eq. 26 voltage-output structure is
  not verified;
- compensation capacitor (Eq. 38): a capacitor between the outputs of
  two different amplification stages; load capacitor (Eq. 39): a
  capacitor between an output of the highest stage and a declared
  ground rail.

The amplification-stage tags carry ``stage_index`` (1 for non-inverting
first stages, n for the nth stage of a chain) and ``stage_class``
(``as``/``ac``/``acmfb``/``aninv``/``ainvc``/``ainvv``).

The automatic-current-path extension uses the same cascode, transconductance
and load matchers with a broader supported-input view. It emits additional
``amplification_stage_candidate`` tags with explicit paths and unresolved
operation. They do not acquire paper stage numbers, claim bias devices, or
seed the paper stage/circuit-bias/capacitor recursion. Serial paper stages
must be disjoint from their selected driver and contributing ancestor stages.
After these projections, ``signal_paths`` adds local mirror-mediated/direct
candidates and signal connections without feeding them into paper composition.
"""

from __future__ import annotations

from dataclasses import dataclass

from netlist_decomposition import context, hl2, mos, regulators, resistive, signal_paths
from netlist_decomposition.bias import _stack_views
from netlist_decomposition.engine import (
    BlockCandidate,
    BlockIndex,
    BlockTag,
    CircuitGraph,
)
from netlist_decomposition.hl2 import _DOPING_TYPE, _Pair, _Unit


_RULE_HL3 = "HL3 resolution (Alg. 2)"
_RULE_HL4 = "HL4 resolution (Alg. 2)"

_NONINVERTING = frozenset({"tcs", "tcc", "tccmfb"})


def resolve_stage_blocks(graph: CircuitGraph, blocks: BlockIndex) -> None:
    """Compatibility composition of the now individually scheduled stage steps."""

    resolve_stage_core(graph, blocks)
    resolve_supported_stages(graph, blocks)
    signal_paths.resolve_signal_paths(graph, blocks)
    resolve_stage_resistor_attachments(graph, blocks)
    regulators.resolve_output_relations(graph, blocks)
    context.resolve_control_context(graph, blocks)


def resolve_stage_core(graph: CircuitGraph, blocks: BlockIndex) -> None:
    """Keep Algorithm 2's mutually dependent HL3/HL4 recognition together."""

    pairs = hl2.pair_views(blocks)
    units = hl2.unit_views(blocks, pairs)
    transconductances = _transconductances(blocks, pairs, units)
    stacks = _stack_views(graph, blocks)
    # Pass 2 closed with the Eq. 19 deletion, so these are already maximal.
    current_mirror_branches = blocks.of_kind("current_mirror_branch")
    supported_pairs = hl2.pair_views(blocks, "differential_input")
    other_inputs = frozenset().union(*(pair.members for pair in supported_pairs))
    for tc in transconductances:
        _load(graph, blocks, stacks, tc, other_inputs)
        _stage_bias(blocks, current_mirror_branches, tc)
    _follower_stages(graph, blocks, current_mirror_branches)

    stages: list[_Stage] = []
    _noninverting_stages(blocks, stages)
    _inverting_stages(graph, blocks, stages)
    _circuit_bias(blocks, stages)
    _capacitors(graph, blocks, stages)


def resolve_supported_stages(graph: CircuitGraph, blocks: BlockIndex) -> None:
    """Compose automatic-current-path and resistor-loaded stage candidates."""
    stacks = _stack_views(graph, blocks)
    _supported_stages(graph, blocks, stacks)
    _resistor_supported_stages(graph, blocks, stacks)


def resolve_stage_resistor_attachments(graph: CircuitGraph, blocks: BlockIndex) -> None:
    """Retain literal resistor attachments to recognized stage interfaces."""
    _stage_resistor_attachments(blocks)


@dataclass(frozen=True)
class _Transconductance:
    tc_type: str
    units: tuple[_Unit, ...]
    members: frozenset[str]
    parallel_inputs: bool = False


def _transconductances(
    blocks: BlockIndex, pairs: tuple[_Pair, ...], units: tuple[_Unit, ...], *, emit_tags: bool = True
) -> tuple[_Transconductance, ...]:
    found = []

    def emit(tc_type: str, *tc_units: _Unit) -> None:
        members = frozenset().union(*(unit.members for unit in tc_units))
        found.append(_Transconductance(tc_type=tc_type, units=tc_units, members=members))
        if not emit_tags:
            return
        nets = []
        for index, unit in enumerate(tc_units):
            offset = 2 * index
            nets += [
                (f"in_{offset + 1}", unit.pair.gates[0]),
                (f"in_{offset + 2}", unit.pair.gates[1]),
                (f"out_{offset + 1}", unit.outs[0]),
                (f"out_{offset + 2}", unit.outs[1]),
                (f"source_{index + 1}", unit.pair.source),
            ]
        roles = [("inputs", tuple(n for u in tc_units for n in u.pair.names))]
        couples = tuple(
            name for u in tc_units if u.couple for name in u.couple
        )
        if couples:
            roles.append(("cascode_devices", couples))
        types = {_DOPING_TYPE[unit.pair.doping] for unit in tc_units}
        blocks.add(
            BlockCandidate(
                kind="transconductance",
                members=members,
                roles=tuple(roles),
                nets=tuple(nets),
                properties=(
                    ("tc_type", tc_type),
                    ("mos_type", types.pop() if len(types) == 1 else "mixed"),
                ),
            ),
            rule=_RULE_HL3,
        )

    # Eq. 20: a single pair with no gate connection to any other pair.
    for unit in units:
        other_gates = {
            gate
            for pair in pairs
            if pair.members != unit.pair.members
            for gate in pair.gates
        }
        if not (set(unit.pair.gates) & other_gates):
            emit("tcs", unit)

    # Eq. 21/22 over simple (uncascoded) pairs.
    simple = tuple(unit for unit in units if unit.couple is None)
    for position, first in enumerate(simple):
        for second in simple[position + 1 :]:
            if first.members & second.members:
                continue
            one, two = first.pair, second.pair
            matched_both = set(one.gates) == set(two.gates)
            shared = {gate for gate in one.gates if gate in two.gates}
            if one.doping != two.doping and matched_both:
                emit("tcc", first, second)
            elif one.doping == two.doping and len(shared) == 1 and not matched_both:
                emit("tccmfb", first, second)

    return tuple(found)


def _candidate_transconductances(blocks, pairs, units):
    """Retain independent same-polarity units sharing both input nets.

    Eq. 20 still governs the paper projection. Its pair-isolation condition
    cannot establish absence of a broader stage: two disjoint units can use
    the same excitation while retaining distinct source feeds and outputs.
    """
    found = list(_transconductances(blocks, pairs, units, emit_tags=False))
    represented = {unit for tc in found for unit in tc.units}
    for unit in units:
        if unit in represented:
            continue
        peers = tuple(other for other in units if other != unit
                      and not other.members & unit.members
                      and other.pair.doping == unit.pair.doping
                      and other.pair.source != unit.pair.source
                      and set(other.pair.gates) == set(unit.pair.gates))
        if peers:
            found.append(_Transconductance("tcs", (unit,), unit.members, True))
    return tuple(found)


def _load(
    graph: CircuitGraph,
    blocks: BlockIndex,
    stacks,
    tc: _Transconductance,
    excluded_inputs: frozenset[str] = frozenset(),
) -> None:
    """Algorithm 3 for one non-inverting transconductance."""

    candidate = _load_match(graph, stacks, tc, excluded_inputs)
    if candidate:
        blocks.add(candidate, rule=_RULE_HL3)


def _load_match(graph: CircuitGraph, stacks, tc: _Transconductance,
                excluded_inputs: frozenset[str] = frozenset()) -> BlockCandidate | None:
    """Shared geometric load matcher; another input unit cannot be a load."""

    out_nets = tuple(dict.fromkeys(out for unit in tc.units for out in unit.outs))
    rails = {"n": graph.vss_nets, "p": graph.vdd_nets}
    parts: dict[str, set[str]] = {"n": set(), "p": set()}
    for stack in stacks:
        if stack.drain not in out_nets or stack.members & (tc.members | excluded_inputs):
            continue
        if stack.source in rails[stack.doping] or stack.source in out_nets:
            parts[stack.doping].update(stack.members)
    if not (parts["n"] or parts["p"]):
        return
    return BlockCandidate(
        kind="load",
        members=frozenset(parts["n"] | parts["p"]),
        roles=(
            ("part_nmos", tuple(sorted(parts["n"]))),
            ("part_pmos", tuple(sorted(parts["p"]))),
            ("transconductance", tuple(sorted(tc.members))),
        ),
        nets=tuple(
            (f"out_{index + 1}", net) for index, net in enumerate(out_nets)
        ),
        properties=(("recognition", "algorithm_3"),),
    )


def _supported_stages(graph: CircuitGraph, blocks: BlockIndex, stacks) -> None:
    """Additional stage interpretations from automatically traced current paths.

    The broader input view goes through the shared geometry/TC/load matchers.
    It never changes the Eq. 20 pair universe or seeds paper stage recursion.
    """
    pairs = hl2.pair_views(blocks, "differential_input")
    units = hl2.supported_units(graph, blocks, pairs)
    all_inputs = frozenset().union(*(unit.members for unit in units))
    formal = {frozenset(tag.devices_for("transconductance"))
              for tag in blocks.of_kind("amplification_stage")}
    paths = blocks.of_kind("tail_current_path")
    for tc in _candidate_transconductances(blocks, pairs, units):
        if tc.members in formal:
            continue
        load = _load_match(graph, stacks, tc, all_inputs)
        if load is None:
            continue
        supporting = tuple(path for path in paths
                           if any(path.devices_for("input_pair") == unit.pair.names for unit in tc.units))
        # Every unit came from a supported differential_input; retain ALL paths,
        # including boundary-only paths and shorter branched endpoints.
        feeding = frozenset(n for path in supporting for n in path.devices_for("feeding_devices"))
        if feeding & (tc.members | load.members):
            continue
        nets = [(f"in_{i + 1}", net) for i, net in enumerate(
            net for unit in tc.units for net in unit.pair.gates)]
        nets += [(f"out_{i + 1}", net) for i, net in enumerate(
            dict.fromkeys(net for unit in tc.units for net in unit.outs))]
        properties = [("tc_type", tc.tc_type), ("recognition", "automatic_current_path"),
                      ("operation", "unresolved")]
        if tc.parallel_inputs:
            properties.append(("input_relation", "independent_parallel_same_polarity_units"))
        for i, path in enumerate(supporting, 1):
            nets.append((f"current_input_{i}", path.net_for("common_source")))
            for key, net in path.nets:
                if key != "common_source":
                    nets.append((f"control_{i}_{key[8:]}" if key.startswith("control_")
                                 else f"path_{i}_{key}", net))
            for key, value in path.properties:
                if key == "mechanism" or key.startswith("control_"):
                    properties.append((f"path_{i}_{key}", value))
        roles = (("transconductance", tuple(sorted(tc.members))),
                 ("inputs", tuple(n for u in tc.units for n in u.pair.names)),
                 ("cascode_devices", tuple(n for u in tc.units for n in (u.couple or ()))),
                 ("load", tuple(sorted(load.members))),
                 ("feeding_devices", tuple(sorted(feeding))))
        blocks.add(BlockCandidate(
            kind="amplification_stage_candidate", members=tc.members | load.members | feeding,
            roles=roles, nets=tuple(nets), properties=tuple(properties),
        ), rule="Stage composition from automatic current paths")


def _resistor_supported_stages(graph: CircuitGraph, blocks: BlockIndex, stacks) -> None:
    """Additional load composition, requiring a witness for every output.

    At least one resistor must terminate on the opposite rail for its input
    polarity. Other outputs may have MOS loads under Algorithm 3 geometry.
    Parallel resistors and shared MOS load members stay explicit per output;
    neither values nor exclusive ownership are inferred. Formal Algorithm 3
    tags and the earlier automatic-path projection are unchanged.
    """
    resistors = blocks.of_kind("rail_connected_resistor")
    if not resistors:
        return
    pairs = hl2.pair_views(blocks, "differential_input")
    units = hl2.supported_units(graph, blocks, pairs)
    all_inputs = frozenset().union(*(unit.members for unit in units))
    paths = blocks.of_kind("tail_current_path")
    rails = {"n": graph.vss_nets, "p": graph.vdd_nets}
    for tc in _candidate_transconductances(blocks, pairs, units):
        supporting = tuple(path for path in paths
                           if any(path.devices_for("input_pair") == unit.pair.names for unit in tc.units)
                           and _complete_feed_path(graph, path))
        if any(not any(path.devices_for("input_pair") == unit.pair.names for path in supporting)
               for unit in tc.units):
            continue
        feeding = frozenset(name for path in supporting for name in path.devices_for("feeding_devices"))
        if feeding & tc.members:
            continue
        outputs = tuple(dict.fromkeys(net for unit in tc.units for net in unit.outs))
        if set(outputs) & graph.supply_nets:
            continue
        # Complementary units may share outputs. A resistor supplies a literal
        # rail load for a branch of the appropriate polarity, not both at once.
        required_rails = {output: {"high" if unit.pair.doping == "n" else "return"
                                  for unit in tc.units if output in unit.outs}
                          for output in outputs}
        resistor_witnesses = {
            output: tuple(tag for tag in resistors if tag.net_for("terminal") == output
                          and dict(tag.properties)["rail_kind"] in required_rails[output])
            for output in outputs}
        if not any(resistor_witnesses.values()):
            continue
        mos_witnesses = {
            output: tuple(stack for stack in stacks
                          if stack.drain == output and not stack.members & (tc.members | all_inputs | feeding)
                          and (stack.source in rails[stack.doping] or stack.source in outputs)
                          and all(resistive.complete_mos_terminals(graph.devices[name]) is not None
                                  for name in stack.names))
            for output in outputs}
        if any(not resistor_witnesses[output] and not mos_witnesses[output] for output in outputs):
            continue
        resistor_members = frozenset(name for tags in resistor_witnesses.values()
                                     for tag in tags for name in tag.members)
        mos_members = frozenset(name for views in mos_witnesses.values()
                               for stack in views for name in stack.members)
        load_members = resistor_members | mos_members
        nets = [(f"in_{i + 1}", net) for i, net in enumerate(
            net for unit in tc.units for net in unit.pair.gates)]
        nets += [(f"out_{i + 1}", net) for i, net in enumerate(outputs)]
        properties = [("tc_type", tc.tc_type), ("recognition", "automatic_current_path_resistor_load"),
                      ("load_composition", "mixed_mos_resistor" if mos_members else "resistor"),
                      ("load_coverage", "every_output"), ("operation", "unresolved")]
        if tc.parallel_inputs:
            properties.append(("input_relation", "independent_parallel_same_polarity_units"))
        roles = [("transconductance", tuple(sorted(tc.members))),
                 ("inputs", tuple(name for unit in tc.units for name in unit.pair.names)),
                 ("cascode_devices", tuple(name for unit in tc.units for name in (unit.couple or ()))),
                 ("load", tuple(sorted(load_members))), ("resistor_load", tuple(sorted(resistor_members))),
                 ("mos_load", tuple(sorted(mos_members))), ("feeding_devices", tuple(sorted(feeding)))]
        for i, output in enumerate(outputs, 1):
            per_output = frozenset(name for tag in resistor_witnesses[output] for name in tag.members)
            per_output |= frozenset(name for stack in mos_witnesses[output] for name in stack.members)
            roles.append((f"load_out_{i}", tuple(sorted(per_output))))
            for j, tag in enumerate(resistor_witnesses[output], 1):
                properties.append((f"load_{i}_resistor_{j}_tag", tag.id))
        for i, path in enumerate(supporting, 1):
            properties.append((f"current_path_{i}_tag", path.id))
            nets.append((f"current_input_{i}", path.net_for("common_source")))
            for key, net in path.nets:
                if key != "common_source":
                    nets.append((f"control_{i}_{key[8:]}" if key.startswith("control_")
                                 else f"path_{i}_{key}", net))
            for key, value in path.properties:
                if key == "mechanism" or key.startswith("control_"):
                    properties.append((f"path_{i}_{key}", value))
        blocks.add(BlockCandidate(
            "amplification_stage_candidate", tc.members | feeding | load_members,
            tuple(roles), tuple(nets), tuple(properties)),
            rule="Complete resistor/MOS output-load composition")


def _stage_resistor_attachments(blocks: BlockIndex) -> None:
    """Neutral resistor incidence beside all stages, including existing MOS loads.

    An attachment does not extend stage ownership or establish suitable loading.
    A return-rail resistor on an NMOS stage therefore remains visible even when
    it cannot satisfy the opposite-rail resistor-stage predicate.
    """
    resistors = blocks.of_kind("rail_connected_resistor")
    for stage in (*blocks.of_kind("amplification_stage"),
                  *blocks.of_kind("amplification_stage_candidate")):
        for role, output in stage.nets:
            if not role.startswith("out_"):
                continue
            for resistor in resistors:
                if resistor.net_for("terminal") != output:
                    continue
                blocks.add(BlockCandidate(
                    "stage_resistor_attachment", resistor.members,
                    (("resistor", resistor.devices_for("resistor")),),
                    (("output", output), ("rail", resistor.net_for("rail"))),
                    (("stage_tag", stage.id), ("resistor_tag", resistor.id),
                     ("output_role", role), ("operation", "unresolved"))),
                    rule="Literal stage-output resistor attachment")


def _complete_feed_path(graph: CircuitGraph, path: BlockTag) -> bool:
    """Do not promote malformed legacy feed evidence into a new load stage."""
    mechanism = dict(path.properties).get("mechanism")
    devices = tuple(graph.devices[name] for name in path.devices_for("feeding_devices"))
    if mechanism == "boundary_terminal":
        return not devices and path.net_for("common_source") in graph.circuit.pins
    if mechanism == "mos_stack":
        return bool(devices) and all(
            (pins := resistive.complete_mos_terminals(device)) is not None and pins["d"] != pins["s"]
            for device in devices)
    if mechanism == "ideal_current_source":
        if len(devices) != 1:
            return False
        device = devices[0]
        pins = {connection.pin: connection.net for connection in device.connections}
        return (device.type == "isource" and device.black_box is None and len(device.connections) == 2
                and set(pins) == {"p", "n"} and all(pins.values()) and pins["p"] != pins["n"])
    return False


def _stage_bias(
    blocks: BlockIndex,
    current_mirror_branches: tuple[BlockTag, ...],
    tc: _Transconductance,
) -> None:
    """Eq. 28/29: current biases driving the transconductance sources."""

    sources = {unit.pair.source for unit in tc.units}
    feeding = tuple(
        tag for tag in current_mirror_branches if tag.net_for("drain") in sources
    )
    if not feeding:
        return
    members = frozenset().union(*(tag.members for tag in feeding))
    blocks.add(
        BlockCandidate(
            kind="stage_bias",
            members=members,
            roles=(
                (
                    "current_mirror_branches",
                    tuple(
                        name
                        for tag in feeding
                        for name in tag.devices_for("ordered_devices")
                    ),
                ),
                ("transconductance", tuple(sorted(tc.members))),
            ),
            nets=tuple(
                (f"output_{index + 1}", net)
                for index, net in enumerate(sorted(sources))
            ),
            properties=(
                ("output_type", "current"),
                ("current_mirror_branch_count", str(len(feeding))),
                ("mos_type", _bias_doping(feeding)),
            ),
        ),
        rule=_RULE_HL3,
    )


def _bias_doping(feeding: tuple[BlockTag, ...]) -> str:
    types = {dict(tag.properties)["mos_type"] for tag in feeding}
    return types.pop() if len(types) == 1 else "mixed"


def _follower_stages(
    graph: CircuitGraph,
    blocks: BlockIndex,
    current_mirror_branches: tuple[BlockTag, ...],
) -> None:
    """Voltage-output stage bias and stage for each pass-2 source follower."""

    for follower in blocks.of_kind("source_follower"):
        device = graph.devices[follower.devices_for("devices")[0]]
        feeding = hl2.follower_biases(graph, current_mirror_branches, device)
        if not feeding:
            continue
        output = follower.net_for("output") or ""
        bias_members = frozenset().union(*(tag.members for tag in feeding))
        bias_devices = tuple(
            name
            for tag in feeding
            for name in tag.devices_for("ordered_devices")
        )
        blocks.add(
            BlockCandidate(
                kind="stage_bias",
                members=bias_members,
                roles=(
                    ("current_mirror_branches", bias_devices),
                    ("source_follower", (device.name,)),
                ),
                nets=(("output_1", output),),
                properties=(
                    ("output_type", "voltage"),
                    ("current_mirror_branch_count", str(len(feeding))),
                    ("mos_type", _bias_doping(feeding)),
                ),
            ),
            rule=_RULE_HL3,
        )
        blocks.add(
            BlockCandidate(
                kind="source_follower_stage",
                members=frozenset({device.name}) | bias_members,
                roles=(
                    ("follower", (device.name,)),
                    ("current_mirror_branches", bias_devices),
                ),
                nets=(
                    ("input", follower.net_for("input") or ""),
                    ("output", output),
                    ("rail", follower.net_for("rail") or ""),
                ),
                properties=(("mos_type", device.type),),
            ),
            rule=_RULE_HL3,
        )


@dataclass(frozen=True)
class _Stage:
    """One recognized amplification stage, for the Alg. 2 loop."""

    index: int
    stage_class: str
    members: frozenset[str]
    outs: tuple[str, ...]
    load_parts: tuple[tuple[str, ...], tuple[str, ...]] = ((), ())
    bias_gates: tuple[str, ...] = ()
    ancestor_members: frozenset[str] = frozenset()


def _prop(tag: BlockTag, name: str) -> str:
    return dict(tag.properties).get(name, "")


def _stage_class(
    tc_type: str, tc_doping: str, bias_doping: str, load_doping: str
) -> str:
    """Eq. 31-33 classification of a non-inverting stage."""

    single = tc_doping in ("nmos", "pmos")
    if (
        tc_type == "tcs"
        and single
        and bias_doping == tc_doping
        and load_doping != tc_doping
    ):
        return "as"
    if tc_type == "tcc" and tc_doping == bias_doping == load_doping == "mixed":
        return "ac"
    if (
        tc_type == "tccmfb"
        and single
        and bias_doping == tc_doping
        and load_doping in ("nmos", "pmos")
        and load_doping != tc_doping
    ):
        return "acmfb"
    return "aninv"


def _noninverting_stages(blocks: BlockIndex, stages: list[_Stage]) -> None:
    """Eq. 30-33: transconductance plus load plus current-output stage bias."""

    loads = {
        tag.devices_for("transconductance"): tag for tag in blocks.of_kind("load")
    }
    biases = {
        tag.devices_for("transconductance"): tag
        for tag in blocks.of_kind("stage_bias")
        if _prop(tag, "output_type") == "current"
    }
    for tc in blocks.of_kind("transconductance"):
        if _prop(tc, "tc_type") not in _NONINVERTING:
            continue
        key = tuple(sorted(tc.members))
        load, bias_tag = loads.get(key), biases.get(key)
        if load is None or bias_tag is None:
            continue
        parts = (load.devices_for("part_nmos"), load.devices_for("part_pmos"))
        load_doping = (
            "mixed" if parts[0] and parts[1] else ("nmos" if parts[0] else "pmos")
        )
        stage_class = _stage_class(
            _prop(tc, "tc_type"),
            _prop(tc, "mos_type"),
            _prop(bias_tag, "mos_type"),
            load_doping,
        )
        ins = tuple(net for name, net in tc.nets if name.startswith("in_"))
        outs = tuple(net for name, net in load.nets if name.startswith("out_"))
        members = tc.members | load.members | bias_tag.members
        blocks.add(
            BlockCandidate(
                kind="amplification_stage",
                members=members,
                roles=(
                    ("transconductance", key),
                    ("load", tuple(sorted(load.members))),
                    ("stage_bias", tuple(sorted(bias_tag.members))),
                ),
                nets=(
                    *((f"in_{i + 1}", net) for i, net in enumerate(ins)),
                    *((f"out_{i + 1}", net) for i, net in enumerate(outs)),
                ),
                properties=(
                    ("inverting", "false"),
                    ("stage_class", stage_class),
                    ("stage_index", "1"),
                ),
            ),
            rule=_RULE_HL4,
        )
        stages.append(
            _Stage(
                index=1,
                stage_class=stage_class,
                members=members,
                outs=outs,
                load_parts=parts,
            )
        )


def _inverting_stages(
    graph: CircuitGraph, blocks: BlockIndex, stages: list[_Stage]
) -> None:
    """Alg. 2 lines 8-26: the inverting-stage loop over the analog inverters."""

    current_mirror_branches = {
        tag.devices_for("ordered_devices"): tag
        for tag in blocks.of_kind("current_mirror_branch")
    }
    consumed: set[frozenset[str]] = set()
    changed = True
    while changed:
        changed = False
        for inverter in blocks.of_kind("analog_inverter"):
            if inverter.members in consumed:
                continue
            for tc_role, bias_role in (
                ("stack_pmos", "stack_nmos"),
                ("stack_nmos", "stack_pmos"),
            ):
                tc_names = inverter.devices_for(tc_role)
                gate = graph.pin_net(graph.devices[tc_names[0]], "g") or ""
                driver = next(
                    (stage for stage in stages if gate in stage.outs
                     and not inverter.members & (stage.members | stage.ancestor_members)), None
                )
                bias = current_mirror_branches.get(inverter.devices_for(bias_role))
                if driver is None or bias is None:
                    continue
                _emit_inverting_stage(
                    graph,
                    blocks,
                    stages,
                    tc_names=tc_names,
                    gate=gate,
                    output=inverter.net_for("output") or "",
                    bias=bias,
                    index=driver.index + 1,
                    ancestor_members=driver.members | driver.ancestor_members,
                )
                consumed.add(inverter.members)
                changed = True
                break
        changed |= _symmetric_stage(graph, blocks, stages)


def _emit_inverting_stage(
    graph: CircuitGraph,
    blocks: BlockIndex,
    stages: list[_Stage],
    *,
    tc_names: tuple[str, ...],
    gate: str,
    output: str,
    bias: BlockTag,
    index: int,
    ancestor_members: frozenset[str] = frozenset(),
) -> None:
    """Emit tcinv (Eq. 23), its Eq. 28 stage bias, and the ainvc stage."""

    bottom = graph.devices[tc_names[0]]
    tc_key = tuple(sorted(tc_names))
    blocks.add(
        BlockCandidate(
            kind="transconductance",
            members=frozenset(tc_names),
            roles=(("ordered_devices", tc_names),),
            nets=(
                ("in_1", gate),
                ("out_1", output),
                ("source_1", graph.pin_net(bottom, "s") or ""),
            ),
            properties=(("tc_type", "tcinv"), ("mos_type", bottom.type)),
        ),
        rule=_RULE_HL4,
    )
    blocks.add(
        BlockCandidate(
            kind="stage_bias",
            members=bias.members,
            roles=(
                ("current_mirror_branches", bias.devices_for("ordered_devices")),
                ("transconductance", tc_key),
            ),
            nets=(("output_1", output),),
            properties=(
                ("output_type", "current"),
                ("current_mirror_branch_count", "1"),
                ("mos_type", _prop(bias, "mos_type")),
            ),
        ),
        rule=_RULE_HL4,
    )
    members = frozenset(tc_names) | bias.members
    blocks.add(
        BlockCandidate(
            kind="amplification_stage",
            members=members,
            roles=(
                ("transconductance", tc_key),
                ("stage_bias", tuple(sorted(bias.members))),
            ),
            nets=(("in_1", gate), ("out_1", output)),
            properties=(
                ("inverting", "true"),
                ("stage_class", "ainvc"),
                ("stage_index", str(index)),
            ),
        ),
        rule=_RULE_HL4,
    )
    stages.append(
        _Stage(
            index=index,
            stage_class="ainvc",
            members=members,
            outs=(output,),
            bias_gates=tuple(
                graph.pin_net(graph.devices[name], "g") or ""
                for name in bias.devices_for("ordered_devices")
            ),
            ancestor_members=ancestor_members,
        )
    )


def _symmetric_stage(
    graph: CircuitGraph, blocks: BlockIndex, stages: list[_Stage]
) -> bool:
    """Alg. 2 lines 17-23 (Eq. 36): the symmetrical-OTA second stage.

    Searched only while exactly one ainvc stage exists.  A simple first
    stage must have a single load part containing two voltage biases; a
    fresh all-normal stack gate-driven by one of those biases, with a
    voltage bias of opposite doping on its drain whose gates align with
    the known inverting stage's bias, forms the ainvv stage.  That
    voltage bias is the Eq. 27 stage bias: exactly one voltage bias,
    drain on the inverting transconductance output.
    """

    inverting = [stage for stage in stages if stage.stage_class == "ainvc"]
    if len(inverting) != 1 or any(
        stage.stage_class == "ainvv" for stage in stages
    ):
        return False
    known = inverting[0]
    voltage_biases = blocks.of_kind("voltage_bias")
    claimed = frozenset().union(*(stage.members for stage in stages))
    rails = {"n": graph.vss_nets, "p": graph.vdd_nets}
    for first in stages:
        if first.stage_class != "as":
            continue
        parts = [part for part in first.load_parts if part]
        if len(parts) != 1:
            continue
        part = frozenset(parts[0])
        load_vbs = [tag for tag in voltage_biases if tag.members <= part]
        if len(load_vbs) < 2:
            continue
        mirror_gates = {
            graph.pin_net(
                graph.devices[tag.devices_for("ordered_devices")[0]], "g"
            )
            for tag in load_vbs
        }
        for stack in _stack_views(graph, blocks):
            if (
                any(item != "nt" for item in stack.member_classes.split(","))
                or stack.source not in rails[stack.doping]
                or stack.gates[0] not in mirror_gates
                or stack.members & claimed
                or not mos.decoupled(
                    tuple(graph.devices[name] for name in stack.names)
                )
            ):
                continue
            for vb in voltage_biases:
                vb_names = vb.devices_for("ordered_devices")
                vb_gates = tuple(
                    graph.pin_net(graph.devices[name], "g") or ""
                    for name in vb_names
                )
                if (
                    vb.net_for("drain") != stack.drain
                    or _prop(vb, "mos_type") == _DOPING_TYPE[stack.doping]
                    or len(vb_gates) > len(known.bias_gates)
                    or any(
                        vb_gates[q] != known.bias_gates[q]
                        for q in range(len(vb_gates))
                    )
                ):
                    continue
                _emit_symmetric_stage(
                    blocks,
                    stages,
                    stack=stack,
                    vb=vb,
                    vb_names=vb_names,
                    vb_gates=vb_gates,
                    index=first.index + 1,
                    ancestor_members=(first.members | first.ancestor_members
                                      | known.members | known.ancestor_members),
                )
                return True
    return False


def _emit_symmetric_stage(
    blocks: BlockIndex,
    stages: list[_Stage],
    *,
    stack,
    vb: BlockTag,
    vb_names: tuple[str, ...],
    vb_gates: tuple[str, ...],
    index: int,
    ancestor_members: frozenset[str],
) -> None:
    gate = stack.gates[0] or ""
    output = stack.drain
    tc_key = tuple(sorted(stack.members))
    blocks.add(
        BlockCandidate(
            kind="transconductance",
            members=stack.members,
            roles=(("ordered_devices", stack.names),),
            nets=(("in_1", gate), ("out_1", output), ("source_1", stack.source)),
            properties=(
                ("tc_type", "tcinv"),
                ("mos_type", _DOPING_TYPE[stack.doping]),
            ),
        ),
        rule=_RULE_HL4,
    )
    blocks.add(
        BlockCandidate(
            kind="stage_bias",
            members=vb.members,
            roles=(
                ("voltage_biases", vb_names),
                ("transconductance", tc_key),
            ),
            nets=(("output_1", vb_gates[0]),),
            properties=(
                ("output_type", "voltage"),
                ("voltage_bias_count", "1"),
                ("mos_type", _prop(vb, "mos_type")),
            ),
        ),
        rule=_RULE_HL4,
    )
    members = stack.members | vb.members
    blocks.add(
        BlockCandidate(
            kind="amplification_stage",
            members=members,
            roles=(
                ("transconductance", tc_key),
                ("stage_bias", tuple(sorted(vb.members))),
            ),
            nets=(("in_1", gate), ("out_1", output)),
            properties=(
                ("inverting", "true"),
                ("stage_class", "ainvv"),
                ("stage_index", str(index)),
            ),
        ),
        rule=_RULE_HL4,
    )
    stages.append(
        _Stage(
            index=index,
            stage_class="ainvv",
            members=members,
            outs=(output,),
            ancestor_members=ancestor_members,
        )
    )


def _circuit_bias(blocks: BlockIndex, stages: list[_Stage]) -> None:
    """Eq. 37: the biases claimed by no stage form the circuit bias."""

    claimed = frozenset().union(
        *(stage.members for stage in stages),
        *(tag.members for tag in blocks.of_kind("source_follower_stage")),
    )
    remaining = [
        tag
        for kind in ("voltage_bias", "current_mirror_branch")
        for tag in blocks.of_kind(kind)
        if not (tag.members & claimed)
    ]
    if not remaining:
        return

    def devices_of(kind: str) -> tuple[str, ...]:
        return tuple(
            name
            for tag in remaining
            if tag.kind == kind
            for name in tag.devices_for("ordered_devices")
        )

    blocks.add(
        BlockCandidate(
            kind="circuit_bias",
            members=frozenset().union(*(tag.members for tag in remaining)),
            roles=(
                ("voltage_biases", devices_of("voltage_bias")),
                ("current_mirror_branches", devices_of("current_mirror_branch")),
            ),
            properties=(("output_type", "voltage"),),
        ),
        rule=_RULE_HL4,
    )


def _capacitors(
    graph: CircuitGraph, blocks: BlockIndex, stages: list[_Stage]
) -> None:
    """Eq. 38/39: compensation and load capacitors."""

    if not stages:
        return
    highest = max(stage.index for stage in stages)
    highest_outs = frozenset(
        net for stage in stages if stage.index == highest for net in stage.outs
    )
    for device in graph.circuit.devices:
        if device.type != "capacitor":
            continue
        nets = (
            graph.pin_net(device, "p") or "",
            graph.pin_net(device, "n") or "",
        )
        owners = [
            frozenset(
                position
                for position, stage in enumerate(stages)
                if net in stage.outs
            )
            for net in nets
        ]
        if any(first != second for first in owners[0] for second in owners[1]):
            blocks.add(
                BlockCandidate(
                    kind="compensation_capacitor",
                    members=frozenset({device.name}),
                    roles=(("device", (device.name,)),),
                    nets=(("terminal_1", nets[0]), ("terminal_2", nets[1])),
                ),
                rule=_RULE_HL4,
            )
        for out_net, ground in (nets, nets[::-1]):
            if out_net in highest_outs and ground in graph.vss_nets:
                blocks.add(
                    BlockCandidate(
                        kind="load_capacitor",
                        members=frozenset({device.name}),
                        roles=(("device", (device.name,)),),
                        nets=(("output", out_net), ("ground", ground)),
                        properties=(("stage_index", str(highest)),),
                    ),
                    rule=_RULE_HL4,
                )
                break
