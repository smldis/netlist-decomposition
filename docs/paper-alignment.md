# Functional Decomposition: Abel et al. (2021) Alignment

Evaluation and research record paths below refer to local, unshipped evidence.
See [local evaluation and publication](local-evaluation.md).

Scope note for `src/netlist_decomposition/`. The reference is Abel, Neuner,
Graeb (2021), *A Functional Block Decomposition Method for Automatic Op-Amp
Design*. Only the parts listed below are implemented; this is not the full
paper decomposition.

The current rule dependencies are structured metadata rendered in
[Functional Decomposition Rule Dependencies](rule-dependencies.md), the
Markdown-table counterpart of Figure 15. That page is generated from
`netlist_decomposition.dependencies` and is never edited by hand; the generated
table deliberately separates hierarchy levels (tag taxonomy) from composition
passes (recognition order). Regenerate or verify it with:

```bash
python scripts/generate_decomposition_dependencies.py
python scripts/generate_decomposition_dependencies.py --check
```

## Implemented paper rules

- **Hierarchy level 1 (Section 3, Eq. 7 and 8).**
  `normal_transistor`: a supported MOS whose drain, gate, and source sit on
  three distinct nets (no self connections). `diode_transistor`: drain and
  gate share a net, drain and source do not. A device with a gate-source or
  drain-source short is neither. Connectivity is net identity in the canonical
  netlist; the equations' negated connection operators (overbarred arrows in
  the PDF) are implemented as "different net".
- **Transistor stacks (Section 4 introduction, Eq. 9).**
  Stacks of length 1-3 are built from the HL1 tags, not from raw devices.
  Multi-device stacks require equal known polarity (`nmos`/`pmos`); adjacent
  members connect lower drain to higher source; a higher member's gate must
  not touch a lower member's drain, and a higher member's drain must not
  touch a lower member's source; no transistor is reused within one stack.
  Eq. 9 states the two exclusions for adjacent members only, while the
  prose ("higher transistor gates are not allowed to be connected to drains
  of lower transistors...") quantifies over all lower/higher pairs. The
  implementation uses the stricter all-pairs prose reading; the readings
  differ only for non-adjacent members of three-device stacks, where the
  all-pairs form also rejects degenerate three-device rings. For two-device
  stacks the gate exclusion is already implied by HL1: a higher gate on the
  internal net would be a gate-source self connection.
- **Voltage and current bias (Section 4.1/4.2 via Algorithm 1).**
  `netlist_decomposition.bias` implements the paper's Algorithm 1 rather than
  raw Eq. 10/11, which are mutually recursive and contain a negated
  existential no monotone rule can express: per doping, stacks are paired
  into primary voltage/current biases (drain-to-gate plus complete gate-gate
  connection, the current bias carrying no other gate connections and no
  same-doping stack gate on its drain), then secondary voltage biases of
  already-known current biases are added until a fixed point.  As in the
  paper, Eq. 10's last clause (each stack gate has exactly one gate-drain
  partner belonging to some bias) is not checked, and line 8's stack-gate
  test stands in for Eq. 11's "no voltage bias on the drain".  One extra
  guard beyond the paper: a bias pairing must be device-disjoint.
- **Current mirror (Eq. 12).** One voltage bias plus exactly one current
  bias: equal doping, connected stack sources, index-aligned gate-gate
  connections up to the voltage-bias length, voltage-bias drain on a
  current-bias gate, and every non-uppermost voltage-bias gate on exactly
  one member drain.  Multi-output structures produce several overlapping
  pairwise mirror tags sharing the voltage bias -- the paper's
  "current-mirror bench" is that overlap, not a block type.  The `variant`
  property is `scm` only for the one-plus-one composition (the paper's
  simple current mirror); everything else is `unclassified`.
- **Mirror-connectivity candidate (extension).** `current_mirror_block_candidate`
  applies the same Eq. 12 stack geometry without requiring Algorithm 1 bias
  identity. It retains complete control coverage: each output-branch gate must
  be a reference-branch gate or drain. This lifts the output gate-fanout veto
  alone; relaxing gate coverage also admits unrelated tail-plus-input stacks.
  Roles `voltage_branch`/`current_branch` retain source-to-drain order without
  claiming recognized voltage/current biases. `recognition=connectivity_only`
  and `operation=unresolved` keep the limitation explicit. Candidates already
  contained in stronger mirrors, and strict subsets of other candidates, are
  omitted; equal-member alternatives with different roles remain visible.
- **Irrelevant multiple assignments (Eq. 19).** Voltage biases, current
  biases, and current mirrors whose member set is a strict subset of
  another block of the same kind are deleted (the simple mirror inside a
  cascode mirror, Fig. 10a).  Other kinds, including stacks, are never
  pruned.  As in the paper, the deletion closes hierarchy level 2: it is
  physically removed from the block index within the structure
  pass -- after the differential pairs, which Algorithm 1 finds against
  the pre-deletion current biases -- so the stage pass and every caller
  read the cleaned set directly. The independent mirror-connectivity projection
  runs after pruning, before this pass completes level 2.
- **Differential pair, gate-connected couple, cascode pair (Eq. 13-17).**
  `netlist_decomposition.hl2` recognizes the full `differential_pair` (two
  normal transistors, equal doping, connected only at their sources, with a
  same-doping current-bias drain on the common source), the
  `gate_connected_couple`, and the `cascode_differential_pair` with its
  `fcdp`/`cdp` doping subtypes.  Matching Algorithm 1's ordering, pairs are
  found against the pre-Eq.-19 current biases.  Couples are only tagged as
  constituents of a cascode pair; standalone Eq. 14 matches (e.g. the upper
  devices of a cascode mirror) are not emitted. Both full and candidate pairs
  now use `mos.is_differential_input_pair`: each device has exactly one nonempty
  drain/gate/source binding on three distinct nets; polarity and source agree;
  gates, drains and cross gate-to-opposite-drain connections remain distinct.
  Neither rule constrains bulk equality, consistent with Eq. 13. The candidate
  leaves current-feed evidence unresolved; it does not relax valid input geometry.
  Both rules reject a common source on any declared supply rail, including when
  a recognized current bias happens to drain into that rail. This additional
  guard is not an explicit term of Eq. 13. No rail identity is guessed from
  names, and a nonrail external current input remains eligible. A circuit's
  intended comparator use does not exclude its input pair. See the
  shared-predicate correction (local record: `../evaluation/PAIR-CONTRACT-2026-10-04.md`) and
  its earlier rail-candidate correction (local record: `../evaluation/RAIL-CANDIDATES-2026-10-04.md`).
- **Non-inverting transconductance (Eq. 20-22).** `tcs` (one pair or one
  cascode pair with no gate connection to any other pair), `tcc` (two
  simple pairs, opposite doping, both gates connected), `tccmfb` (two
  simple pairs, equal doping, exactly one shared gate).  Complementary and
  CMFB types over cascoded pairs are not built.
- **Load (Algorithm 3, deliberately not Eq. 24/25).** The paper recommends
  its Algorithm 3 because it works when the load is biased externally: for
  each transconductance output net, same-doping stacks whose drain sits on
  the net and whose source reaches the doping-matching declared rail or
  another transconductance output form the NMOS/PMOS load parts.  Stacks
  sharing a device with the transconductance are excluded; without that
  guard the Section 4.6 false stacks (tail plus input device) would be
  recognized as loads.  Rail-connected load parts require declared
  supplies. Stacks containing other automatically supported input devices are
  also excluded; independently fed input pairs sharing outputs must not become
  each other's loads.
- **Analog inverter (Eq. 18).** Two all-normal-transistor stacks of
  opposite doping joined at their drains, each source on the
  doping-matching declared rail, with no gate-gate, gate-drain, or
  source-source connection between any two member transistors -- which
  also excludes the gate-coupled digital CMOS inverter (that stays the
  legacy `cmos_inverter` tag).  Recognized last within the structure pass, as
  Algorithm 1 line 19 prescribes; stacks sharing a device with an Eq. 13
  differential pair or automatically supported `differential_input` are skipped,
  extending the Section 4.6 false-stack suppression to externally fed inputs.
- **Current-output stage bias (Eq. 28/29).** The Eq.-19-maximal current
  biases whose drains sit on a transconductance source, one `stage_bias`
  tag per transconductance.
- **Amplification stages (Eq. 30-36 via Algorithm 2).**
  `netlist_decomposition.stages` composes each non-inverting
  transconductance with its load and current-output stage bias into an
  `amplification_stage` (Eq. 30; the connectivity conditions hold by
  construction) classified per Eq. 31-33 (`stage_class` of `as`, `ac`,
  `acmfb`, or generic `aninv` when the doping pattern matches none).
  The inverting-stage loop (Alg. 2 lines 8-26) then iterates over the
  analog inverters: a stack gate-driven by a recognized stage output
  whose partner stack is a current bias yields the `tcinv`
  transconductance (Eq. 23), its Eq. 28 stage bias, and an `ainvc`
  stage (Eq. 34/35), repeated to a fixed point so stage chains number
  themselves (`stage_index`).  The symmetrical-OTA branch (Eq. 36,
  Alg. 2 lines 17-23) runs while exactly one `ainvc` exists and a
  simple first stage has a single load part containing two voltage
  biases; its stage bias is one voltage bias on the tcinv drain --
  exactly the Eq. 27 voltage-output stage bias.  The tcinv tags and
  their stage biases are level-3 kinds emitted by the stage pass, which
  declares `completes=(3, 4)` -- matching the paper, which recognizes
  HL3-4 in one algorithm because of that bidirectional dependency.
  A serial stage must be device-disjoint from its selected driver and all
  contributing ancestors. The symmetric branch carries both its first-stage
  and known-stage ancestry. This prevents a folded load or earlier stage from
  being counted again as a later stage.
- **Circuit bias (Eq. 37).** One `circuit_bias` tag collecting the
  voltage and current biases claimed by no amplification stage (nor, in
  line with the follower extension, by a `source_follower_stage`).  Its
  Eq. 26 voltage-output structure is not verified.
- **Compensation and load capacitors (Eq. 38/39).** A capacitor between
  the outputs of two different amplification stages is a
  `compensation_capacitor`; a capacitor between an output of the
  highest stage and a declared ground rail is a `load_capacitor`.
- **Source follower (extension, not a paper rule).** The paper's
  transconductance types do not cover a transistor whose voltage output is
  its own source: the non-inverting types are built on differential pairs
  and the inverting type (Eq. 23) outputs at a stack drain.  A
  common-drain stage is a voltage buffer, not a transconductance stage,
  so the extension introduces new kinds instead of stretching the paper's
  taxonomy.  Following the paper's abstraction boundaries, the follower
  is split across levels: at HL2 (justified by the paper's own precedent
  -- the analog inverter Eq. 18 uses rail knowledge at HL2, and the
  mirror Eq. 12 composes other HL2 blocks), a normal transistor outside
  every differential pair, drain on the doping-matching declared rail
  (NMOS: vdd, PMOS: vss), with a same-doping Eq.-19-maximal current bias
  from its source to the opposite rail, becomes a `source_follower` with
  `function=voltage_buffer`.  At HL3, the bias becomes a `stage_bias`
  with `output_type=voltage` (the Eq. 26/27 flavor, though not their
  formulation) and the composition is emitted as a
  `source_follower_stage` -- a buffer stage, deliberately not an HL4
  amplification stage.  Recognition requires both the declared rails and
  the bias -- a rail-connected transistor alone is never a follower.  The
  underlying bias-plus-follower Eq. 9 stack remains tagged; the stack is
  the structure, the stage is its function.
- **Shared-source cross-coupled pair (extension, not a paper rule).** Two HL1
  normal transistors of equal known polarity, with the same source net and
  reciprocal gate-to-opposite-drain connections, produce `cross_coupled_pair`
  at level 2. Roles `branch_1`/`branch_2` follow circuit order; `node_1`/`node_2`
  are their respective drains, with `common_source` also exposed. The rule
  requires neither bulk equality nor a recognized bias and is not consumed by
  amplifier-stage composition. It makes no latching, regeneration or oscillation
  claim. Split-source arrangements and one-sided coupling are outside this
  predicate. It may coexist with ordinary input pairs in the same circuit.
- **Automatic tail-current path (extension, not a paper rule).**
  `tail_current_path` starts from the normal, same-polarity input geometry of
  Eq. 13 without requiring a recognized tail bias. It exposes disjoint,
  same-polarity MOS stacks whose drains meet the common source, directly attached
  ideal current sources, and the common source itself when it is a declared
  circuit pin. A common source on a supplied rail is excluded. MOS-stack paths
  retain distinct return endpoints, including shorter paths at branched nodes.
  The `input_pair` role always supplies nonempty membership; `feeding_devices`
  identifies the attached source or stack, and `ordered_devices` preserves
  stack direction. `common_source` is the current-carrying attachment, `return`
  the other path endpoint, and `control_i` the MOS gate controls. Each control's
  `scope` is `port` or `undeclared`; its `connection` is `gate_only` or
  `connected`. Undeclared does not mean internal, and gate-only does not prove
  intended bias. Ideal sources retain `positive`/`negative` terminal orientation
  without interpreting current sign or waveform. Boundary-only paths have no
  known return or provider. `mechanism` distinguishes `mos_stack`,
  `ideal_current_source` and `boundary_terminal`; `operation=unresolved` keeps
  bias, switching and operating conditions open. No manual bias-role input is
  required. Existing Eq. 13 and stage composition still require their original
  bias evidence; these tags provide the automatically discovered path separately.
- **Supported input and stage composition (extension).** `differential_input`
  emits the normal same-polarity input geometry whenever an automatic
  `tail_current_path` supports it. The broader input view reuses the paper's
  cascode, transconductance and load matchers to emit additional
  `amplification_stage_candidate` tags. Separate input views preserve the Eq. 20
  gate-exclusion universe for paper recognition. No intermediate paper bias or
  transconductance tag is invented. A stage candidate requires a supported
  simple/cascoded/combined input, a load excluding other input units, and
  disjoint feeding devices. It retains all current endpoints and controls,
  including boundary paths with no fabricated feed device. Interpretations
  already covered by a paper stage's transconductance are omitted. Properties
  `recognition=automatic_current_path` and `operation=unresolved` remain attached;
  candidates have no paper stage number and do not seed circuit-bias or
  capacitor recognition. They may occur in clocked comparators or references;
  operating use is not established.
- **Later signal paths (extension).** After the paper and automatic differential
  projections, `signal_paths.resolve_signal_paths` composes rail-return normal
  signal stacks with supported opposite feed stacks, or passes the signal
  through a simple diode-reference/output mirror first. Every feed must be
  covered by contiguous nonoverlapping `current_mirror_branch` segments or qualified
  `current_mirror_block`/`current_mirror_block_candidate` output branches. A diode-containing
  feed is permitted; it is not relabelled as an Eq. 18 analog inverter. Concise
  witness selection prefers fewer segments, then stronger evidence, breaking
  ties by source occurrence order. Exact tag references and ordered roles remain
  available. Mirror bridges currently require one reference and one output MOS.
  Candidate properties are `recognition=direct_signal_path|mirror_signal_path`
  and `operation=unresolved`. Local component sets contained in an existing
  stage are omitted; supported differential devices cannot become false signal
  or feed stacks. A candidate must be reachable from a differential stage over
  a route with no device reuse or secondary gate directly tied to an upstream
  output; existing formal stage nodes get the same secondary-control check.
  All routes are considered, so failure through one parent does not exclude a
  different admissible parent. Control evidence does not establish independent
  fixed bias, including when an indirect complementary signal drives a feed.
  Internal stack branching and time-varying controls are not ruled out.
  `stage_signal_connection` stores direct device-disjoint producer/consumer
  attachments, using result-local tag references. One local stage can have
  several parents; feedback edges remain. Arbitrarily chaining those local
  edges does not prove a device-disjoint or electrically valid serial chain.
  These level-4 additions never alter paper tags, stage numbers, circuit bias,
  or capacitor classifications.
- **Primitive passive relations (extension).** The structure pass ends with
  `passives.resolve_passive_paths`, emitting level-2 `series_rc` and
  `resistive_divider_candidate`. Only nonopaque primitive resistors/capacitors
  with exactly one `p` and one `n` terminal and distinct, present nets qualify.
  A series RC has three distinct nets and exactly the resistor/capacitor
  incidences at its junction; declared ports and rails cannot be internal
  junctions. Roles `resistor`/`capacitor` and nets
  `resistor_end`/`capacitor_end`/`junction` preserve the path.
  A divider candidate has `upper_resistor`/`lower_resistor` roles and
  `input`/`tap`/`return` nets. Input and tap are nonrail; return is declared vss.
  Additional resistor-typed tap branches exclude this two-resistor form.
  Other loads or a declared tap port are permitted: `tap_loading` records
  `none`, `mos_gate_only` or `other`, and `tap_scope` records `port` or
  `undeclared`. `none` describes local incidence, not unknown external loading.
  Both kinds retain `operation=unresolved`; component values, divider ratio,
  compensation intent and opaque wrapper interiors are not inferred.
- **Output and feedback relations (extension).** After stage/signal-path
  composition, `regulators.resolve_output_relations` emits level-4 evidence.
  `driven_rail_mos` requires a normal PMOS source or NMOS drain on declared vdd,
  a distinct nonrail output, and a nonrail gate driven by an output of a stage
  that does not own the transistor. This is a neutral connection, including
  when the transistor also belongs to another recognized stage.
  `pass_device_candidate` and `regulator_loop_candidate` additionally require
  the output to reach one of two distinct differential-root input nets by
  literal wire identity or a recognized two-resistor divider. The other input
  is retained with `reference_role=comparison_input`; no reference generator
  or target voltage is identified, and that input may be rail-connected.
  `signal_paths.stage_routes` rechecks the entire root-to-driver route using
  referenced stage membership and signal bindings. Each downstream stage has
  one distinct signal input; stages/devices cannot repeat, proposed pass and
  feedback devices are reserved, and secondary gates directly driven by
  upstream outputs are rejected. Local attachment edges alone are insufficient.
  Direct feedback returns require amplifier-path drain/source incidence on
  declared vss (`return_basis=amplifier_rail_incidence`); divided returns follow
  the lower resistor (`divider_connection`). Tap loading/scope is copied into
  the loop evidence. Primitive capacitors, resistors and current sources directly
  between output and return appear as context roles outside the owned loop
  members; their names do not establish load intent. Operation, feedback sign,
  application, reference behavior, regulation and stability remain unresolved.
- **Interstage series RC context (extension).** A `series_rc` whose external
  endpoints bind two device-disjoint stage outputs can become a level-4
  `compensation_network_candidate` when a complete route between those stages
  passes the same route checks. The candidate owns the RC devices and retains
  the primitive tag, endpoint-stage references and route evidence. It does not
  relabel the path as a paper `compensation_capacitor`, infer pole/zero
  cancellation or establish stability. These output relations preserve the
  paper stage, bias and capacitor projections. The
  output-relations report (local record: `../evaluation/OUTPUT-RELATIONS-2026-10-04.md`)
  records the adopted slice and its 118-case structural evaluation.
- **Control and unresolved-device context (extension).** After composition,
  `context.resolve_control_context` appends level-4 evidence without changing
  prior tags or route checks. `stage_control_context` groups stage member gates
  outside declared signal inputs, retaining diode/internal-output connections,
  neighboring incidence and port/rail scope. `control_rail_connection` records
  complete MOS drain/source connections between those nets and declared rails,
  with literal gate and terminal orientation. `unresolved_device_context`
  preserves unsupported cells and unresolved primitives; supported model-mapped
  MOS wrappers are excluded. Stage association requires shared represented
  nonrail incidence, while empty interfaces remain unlocated circuit evidence.
  None of these tags asserts fixed bias, digital control, conduction or shutdown.
  Measurement options carry context separately from their originating evidence
  and net bindings; context alone creates no option. This is a deliberate
  post-recognition extension, not another paper block-composition predicate.
- **Section 4.6 false stacks (partial).** `suppress_false_stacks` removes
  stacks whose internal net is the common source of a
  `differential_pair_candidate` and that include one of the pair's devices
  (tail-plus-input false stacks, the paper's Fig. 8/10b case).

The parallel continuation (local record: `../evaluation/PARALLEL-2026-10-04.md`) also adds
deliberate extensions outside these paper predicates:

- [Primitive resistor loads and resistor-mediated inputs](resistive-recognition.md),
  including mixed-load stage candidates with explicit complete-output coverage.
- [Local feedback, passive input/capacitor attachments, complementary channels
  and CMOS signal cycles](feedback-switching.md), retaining topology without
  averaging, phase, loop-sign or oscillation claims.
- [Bounded combinational logic and HDL](logic-recognition.md), under explicit
  binary switch assumptions or exact library authority. The local Boolean
  relation is a separate abstraction from the paper's analog inverter.

## Conventions

- **Member ordering** is bottom-to-top, i.e. source end to drain end,
  matching the paper's `x_{k,1} .. x_{k,n}` numbering: the role
  `ordered_devices[0]` provides the stack `source` net, the last member the
  stack `drain` net.
- **Drain/source orientation is assumed canonical.** The engine never swaps
  or infers drain/source (or bulk) roles. The separate digital ideal-switch
  abstraction traverses channels in either direction; it does not rewrite
  canonical terminal identities or change analog rule orientation.
- **Tags overlap and are not a partition.** One device is typically a
  `normal_transistor`, a one-device `transistor_stack`, and possibly part of
  larger stacks, mirrors, or pair candidates at the same time. Sub-chains of
  a three-device stack are themselves reported as stacks, as Eq. 9 admits.
- **Polarity comes only from canonical device types.** `nmos`/`pmos` are the
  polarity classes. Generic `mosfet` devices are classified on HL1 and form
  one-device stacks, but are excluded from every same-doping comparison
  (multi-device stacks, mirrors, pair candidates). Device names are never
  used to infer polarity.
- The former `diode_connected_mos` tag kind was replaced by
  `diode_transistor` (no alias is kept); the new predicate additionally
  excludes drain-source-shorted devices per Eq. 8.  The former grouped
  `simple_current_mirror` kind was replaced by pairwise `current_mirror_block`
  tags built from resolved biases.
- **Supply nets are declared, never inferred.**
  `decompose(circuit, vdd_nets=..., vss_nets=...)` stores the rails on the
  `CircuitGraph` (positive rails and ground rails separately, as
  Algorithm 3 and Eq. 18 are doping-specific); no name-based guessing.
  Without declared rails, loads are only found in folded arrangements.
- **Hierarchy levels are tagging sets; the pipeline is composition
  passes.**  The paper's levels 1-4 are a kind taxonomy (Fig. 15), not a
  computation order: `KIND_LEVELS` assigns every kind its level
  (extensions by analogy), and each `BlockTag` carries it as `level`
  (`None` for unregistered custom kinds, which are never filtered).
  Recognition runs as `COMPOSITION_PASSES`, mirroring the paper's own
  Section 7 "Functional Block Analysis": pass 1 `classify` (7.1,
  Eq. 7/8, completes level 1); pass 2 `structure` (7.2) runs the
  monotone structural rules (stacks, candidates), then Algorithm 1
  (biases, mirrors), then the Eq. 13-17 pairs, the source follower, and
  the Eq. 18 inverters, the Eq. 19 deletion, independent mirror-connectivity
  projection and primitive passive relations before closing level 2;
  pass 3 `stages` (7.3) runs Algorithm 2 and completes levels 3 AND 4
  together, because tcinv (Eq. 23) and its stage bias (Eq. 27/28) are
  mutually dependent with the amplification stages -- emitting level-3
  kinds there is the declared `completes=(3, 4)` contract. Automatic differential
  candidates, local signal paths and output/feedback/compensation relations also
  complete in this pass after the paper composition.
  **Membership/annotation contract:** a level's set membership is final
  once its completing pass ends (Eq. 19 runs inside pass 2, before
  completion); later passes may only enrich existing tags with
  properties, never add or remove tags of completed levels.  No
  enrichment exists yet; it is the defined home for future
  bias-dependent variant naming (see unimplemented list).  The
  resolution steps need complete block sets and negative conditions, so
  they cannot be ordinary monotone rules; monotone rules carry a
  `level` attribute (default 2) naming the level of the kinds they
  emit, and run in the pass whose `completes` contains it.
  `decompose(..., max_level=1|2|3|4)` has completion-plus-view
  semantics: every pass completing a level `<= max_level` runs, then
  the returned tags are filtered to `level <= max_level` (or `None`).
  At `max_level=3` the level-4 work therefore executes and is
  view-filtered -- inherent to the paper's merged 7.3; the filter is a
  read view, not a deletion, unlike Eq. 19.  Each
  `CompositionPass.run(graph, blocks, rules)` can be applied
  individually to a caller-owned index, provided the earlier passes ran
  before.

## Exact versus candidate names

- Exact per the paper: `normal_transistor`, `diode_transistor`,
  `transistor_stack` (Eq. 7/8/9 as above); `voltage_bias`, `current_mirror_branch`,
  and `current_mirror_block` to the fidelity of the paper's own Algorithm 1
  (with the documented Eq. 10/11 approximations the paper itself makes);
  `differential_pair`, `gate_connected_couple`,
  `cascode_differential_pair` (Eq. 13-17); `analog_inverter` (Eq. 18);
  `transconductance` for the non-inverting types (Eq. 20-22) and, via
  the Algorithm 2 loop, the inverting type (Eq. 23); `load` per
  Algorithm 3; `stage_bias` for the current-output type (Eq. 28/29) and
  the single-voltage-bias Eq. 27 type produced with the `ainvv` stage;
  `amplification_stage` (Eq. 30-36), `circuit_bias` (Eq. 37, structure
  unverified), `compensation_capacitor`/`load_capacitor` (Eq. 38/39).
- Extensions with no paper counterpart: `source_follower` (the
  common-drain transistor itself, `function=voltage_buffer`), the
  `output_type=voltage` stage bias produced with it, and
  `source_follower_stage`; also `cross_coupled_pair` with its shared-source
  reciprocal-connectivity predicate, and `tail_current_path` with automatic
  path/interface evidence; `differential_input` exposes automatically supported
  input geometry. `current_mirror_block_candidate` and `amplification_stage_candidate`
  retain their weaker recognition basis explicitly. `transconductance` remains exclusively the
  paper's types. `stage_signal_connection` is local connectivity evidence, not
  an ordering or gain claim. `series_rc` and `driven_rail_mos` are neutral
  connectivity tags; `resistive_divider_candidate`, `pass_device_candidate`,
  `regulator_loop_candidate` and `compensation_network_candidate` retain their
  bounded, conditional interpretation and unresolved operation.
  The three context kinds above describe incidence and missing representation;
  their stage references do not assign ownership of external devices.
- Stack `structural_variant` labels are composition-only, derived from the
  bottom-to-top `member_classes` (`nt`/`dt`) sequence: `single_normal`,
  `single_diode`, `all_normal`, `diode_pair` (the paper's dip), `all_diode`,
  `mixed_pair_diode_bottom`, `mixed_pair_diode_top`, `mixed`. The paper's
  cascode pair (cp) and mixed pairs mp1/mp2 additionally require the
  enclosing HL2 voltage/current bias (Fig. 4 and 5), and vr1/vr2 require
  specific gate connections; none of those names are claimed.
- `differential_pair_candidate` and `cmos_inverter` predate this alignment
  and do not implement the paper's full HL2 definitions (Eq. 13-18); the
  differential pair is explicitly a candidate.

## Unimplemented paper rules

- Bias-dependent stack variant names (cp, mp1, mp2, vr1, vr2) and the named
  current-mirror examples beyond scm (ccm, 4cm, wcm, wscm, iwcm from
  Fig. 6): mirrors with longer stacks carry `variant=unclassified`.
  Under the membership/annotation contract these are now expressible as
  later-pass property enrichment of the completed level-2 tags (still
  unimplemented).
- The exact load definitions Eq. 24/25 (Algorithm 3 is used instead, on
  the paper's own recommendation) and the multi-bias Eq. 26 bias-with-
  voltage-output structure (the emitted `circuit_bias` does not verify
  it; the Eq. 27 single-voltage-bias stage bias is implemented).
- Op-amp classification above HL4 (the paper's final composition level).
- Cascoded source followers (follower reaching the rail through a stack)
  and followers biased by unrecognized structures.
- Complementary/CMFB transconductances over cascoded pairs.
- Section 4.6 false-stack suppression beyond the differential-pair cases
  listed above (the Eq. 13 pair guard inside the inverter recognition,
  and the candidate-based `suppress_false_stacks` output filter).

## Optional policies

`transistor_stack_rule(exclusive_internal_nets=True)` restores the old
conservative behavior that every stack-internal net must carry exactly two
MOS drain/source terminals. This is not a paper rule (default off); it
over-approximates Section 4.6 by dropping every branching stack, including
paper-valid ones.

The stage pass keeps Algorithm 2's tcinv trigger verbatim: an analog
inverter enters the loop only when one stack is gate-driven by the output
of an already recognized stage.  Eq. 23's own condition is wider (gate on
any transconductance or load output); a literal-Eq. 23 switch would
additionally tag tcinv in circuits whose driving stage never completed
(e.g. a first stage without a recognized stage bias).  Not implemented;
recorded here as a possible future policy.

## Manual verification

Against the SKY130 OTA in the sibling workspace (uses the real extraction
pipeline with the workspace's device type map, no rendered-text parsing):

```bash
python scripts/verify_ota_decomposition.py
```
