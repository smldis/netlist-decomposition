# Analog output feed and driver incidence

Evaluation and research record paths below refer to local, unshipped evidence.
See [local evaluation and publication](local-evaluation.md).

The default stage pass now answers two additional connectivity questions:
which recognized MOS feed reaches a local source-output feedback node, and
which recognized stage output reaches each gate of a complementary output
pair? `resolve_output_compositions(graph, blocks)` appends seven level-3
relations after existing stage producers. It changes no paper stage, bias,
ownership, stage number, or measurement proposal.

These are predicates over represented subnetworks. They do not establish
buffer function, class of operation, independent gate voltages, fixed bias,
gain, feedback sign, stability, or a complete powered operating state. Extra
branches are allowed. Declared rail roles do not establish that two rails
belong to one electrical power domain.

## Contracts

| Kind | Required evidence | Preserved information |
| --- | --- | --- |
| `source_output_feedback_feed` | A revalidated `source_output_local_feedback` and a disjoint, opposite-polarity MOS stack from its appropriate unambiguous rail to the feedback node; the entire ordered feed is covered by current-bias or mirror-branch witnesses. | Exact source-output/feedback devices, feeding order, feed controls and return, original local-feedback tag, each segment's evidence kind and tag. |
| `dual_control_output_pair` | One normal NMOS and one normal PMOS, sources on their respective unambiguous low/high rails, common nonrail drain, distinct nonrail gates. | Each gate-to-device correspondence, output, both returns and available body bindings. |
| `output_pair_stage_connection` | One pair gate is the same net as a represented `out_*` channel terminal of an `amplification_stage` or `amplification_stage_candidate`; the producer owns neither pair device. | Pair and producer tag IDs, exact producer output role, controlled branch, signal and output net. |
| `stage_driven_output_pair` | Both gate connections have compatible producer witnesses: the same multi-output stage, or two stages with disjoint members. | Separate NMOS/PMOS producer IDs, output roles and members, and the producer relationship. |

Normal MOS devices require unique nonempty drain/gate/source bindings, all
three distinct, and known polarity. Feed devices may be diode-connected but
may not short drain/source or gate/source. Body pins may be absent or differ
from source; when present they must be unique and nonempty. An absent body uses
the source net under the [body-interface convention](body-well-interfaces.md).
Effective bodies and separately represented PW/NW accompany output/feed
bindings, and implicit body provenance remains explicit. Body/well voltage and
model capability remain unproved. No predicate uses instance names.

Feed paths recheck ordered channel continuity, simple channel nodes, endpoint
bindings and polarity. They exclude rail-valued internal drain nodes,
core/feed device reuse, and a mirror reference reused inside the core or
another feed segment. The existing segment-cover selector prefers fewer
segments, then current-bias over formal/weak mirror support. The chosen
witness is explicit; an unresolved mirror branch does not become a formal
current bias. Unsupported MOS feeds, resistor/current-source feeds and
unqualified local returns are outside this initial feed-composition contract.

`feedback_node_other_devices` and `output_other_devices` are contextual
incidence roles: those devices are outside the relation's `members`, and do
not become owned core/feed devices. A gate attachment is not exclusive drive.
Two distinct producing stages can share earlier ancestry, and neither the
local connection nor their composition asserts a globally ordered chain.
Capacitors and resistors cannot substitute for a direct gate connection.
Shared-control CMOS pairs, nonrail source returns and stacked output branches
are outside the original drain-output pair predicate. The complementary
source-output extension below separately supports shared or distinct controls
and bounded rail-reaching drain stacks.

## Available circuits

Expectations were frozen in
expectations.json (local record: `../evaluation/fixtures/output-composition/expectations.json`)
from source terminal inspection and the saved prior stage/bias evidence,
before running the new rules.

For `parallel/buf_001_super_follower` (local record: `../evaluation/fixtures/parallel/super_follower.spice`):

```text
                vdd
                 |
             XMPB pMOS, gate=pd
                 |
                 +--- na ---- gate XM2
                 |                |
          drain XM1              drain
   vin ---- gate  |                |
          source +---- vout -------+
                                 XM2 nMOS
                                  |
                                 vss
```

`XM1`, `XM2`, and `XMPB` form one `source_output_feedback_feed`.
Its feed witness is `current_mirror_branch:2`; existing mirror evidence relates that
branch to `XMPD`. The relation retains the `pd` control and the capacitor
`CC` attached at `na`, without treating the capacitor as a direct path.
The input is `vin`, source output is `vout`, feedback node is `na`, and the
two literal returns are `vdd` and `vss`. This closes the missing feed
description without changing the stricter ordinary source-follower stage.

For the final output of
`SimpleThreeStageOpAmp_SimpleOpAmp47_2_pfc2` (local record: `../../testbench-research/circuit-corpus/loadbench/circuits/SimpleThreeStageOpAmp_SimpleOpAmp47_2_pfc2.cir`):

```text
                                      sourcepmos
                                           |
 first stage out_2 = outfirststage --- g P12
                                           |
                                           +---- out
                                           |
 candidate out_1 = outsecondstage ---- g N7
                                           |
                                      sourcenmos
```

The device names above abbreviate `XNormalTransistorPmos12` and
`XNormalTransistorNmos7`. Both exact gate attachments and their full
composition are emitted. The PMOS producer is `amplification_stage:1`;
the NMOS producer is `amplification_stage_candidate:1`. The latter consumes
the former's output, so their controls are not called independent. The
filename supplies no stage-count requirement.

The same source also produces a separate literal output pair at
`outsecondstage` (`Nmos23`/`Pmos22`) and a supported local feedback/feed
subnetwork inside its first-stage load (`Pmos14`, `Pmos15`, `Nmos10`,
`Nmos9`). These are useful retained relations, not additional standalone
buffers or newly numbered stages. The complete final-output composition is
the only two-producer composition in this source.

## Verification

Run from this unit with the containing ASS interpreter:

```sh
../.venv/bin/python scripts/output_composition_controls.py --output evaluation/runs/2026-10-05-domain-iteration/output-composition/controls.json
```

The standalone controls cover both feedback polarities, automatic feed
witnesses, series/parallel feeds, separate or absent bodies, malformed
terminals, wrong/ambiguous rails, missing feeds and drivers, corrupted
supporting witnesses, shared producer interpretations, extra branches, and
capacitive/resistive boundaries. Independent resistor-loaded differential
circuits exercise both gates through the default pipeline. Interface-level
fixtures isolate producer compatibility; their supplied stage labels are
trusted inputs rather than independently recognized analog stages.

Saved evidence includes every authored circuit, selected emitted relations,
exact source role assertions, rename/idempotence checks, source hashes and
runtime hashes. Prior tags and measurement records are checked unchanged on
the two development sources. These checks establish the stated incidence
predicates, not universal recognition accuracy or electrical equivalence.
No pytest, OTA verifier, or analog simulation is used.
## Cascoded source-output and separate gate feeds

The pipeline continuation adds three neutral relations for the previously
evaluated `heldout/adb/buf_ppsf_bs`. They extend the source-output inspection
without asserting unity gain, bootstrap voltage, class-AB operation, charge
evolution, or a new formal amplification stage.

`complementary_source_output_pair` requires an NMOS and PMOS source on one
nonrail output. Their nonrail gate nets may be shared or distinct; the
`controls` property records that fact without claiming independent behavior. Each has
an exact same-polarity oriented source-to-drain stack witness: the NMOS path
ends with its drain on a declared high rail and the PMOS path ends on a low
rail. The existing stack producer bounds these paths to one through three
devices. Nodes and members are checked for reuse; represented side attachments
remain visible instead of making the path exclusive. Bodies, PW/NW and implicit
B=S provenance are retained separately.

`source_output_gate_feed` then records one literal resistor and one capacitor
meeting at a member's gate. It retains their separate other endpoints, the
controlled device and position in its branch, and all other gate attachments.
A capacitor connected to the output is labelled an output attachment; that
label does not prove bootstrapping. Primitive p/n interfaces are required;
opaque wrappers need prior functional-interface resolution.

`paired_source_output_network` joins two disjoint source-output pairs when
their branch positions have corresponding resistor endpoints. The two base
gates for each output must have capacitor attachments to one common input;
upper gates must have capacitor attachments to their own output. Inputs and
outputs stay distinct; every resistor/capacitor witness remains separate.
This paired interface is not an assertion of differential gain or matching.

In the ADB buffer, the results are exactly:

| Output | N path, output to high drain rail | P path, output to low drain rail |
| --- | --- | --- |
| `vop` | XNM0 → XNM1 | XPM0 → XPM1 |
| `von` | XNM2 → XNM3 | XPM2 → XPM3 |

Eight gate-feed relations retain R0–R7 and C0–C7. C0/C2 share `vip`;
C4/C6 share `vin`. C1/C3 return to `vop`, and C5/C7 return to `von`.
The paired result owns the eight channel devices and sixteen exact passives,
leaving the bias generator and its dependencies available separately through
the [automatic bias network](bias-networks.md).

The standalone `scripts/cascoded_output_controls.py` checks frozen source
roles, an independent literal terminal walk, renaming, changed upper polarity,
broken joins, moved capacitors, missing resistors, merged outputs and malformed
explicit body pins. Changing a gate feed preserves an otherwise valid output
pair but removes the unsupported stronger composition. Evidence is in
`evaluation/runs/2026-10-05-pipeline-expansion/analog/`; no analog simulation
is part of this structural check.

Independent interface review found that requiring distinct controls would
omit the useful common-control complementary source follower. That restriction
was removed from the neutral pair, with an authored positive retaining the
shared input and unresolved operation. The buffer's stronger RC composition
still requires its exact separate component witnesses. The updated standalone
run passes 31 controls; its original 29-control first-use record is retained.
