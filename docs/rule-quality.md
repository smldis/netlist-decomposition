# Rule quality and next work

Evaluation and research record paths below refer to local, unshipped evidence.
See [local evaluation and publication](local-evaluation.md).

Maintained plan, 2026-10-04. User direction: own both rule correctness and
useful coverage, including the candidate rules. False matches are defects;
candidate status never authorizes one.

## Acceptance commitments

Every emitted relation must satisfy its stated structural predicate and retain
inspectable members, terminals and supporting evidence. A candidate states a
valid relation with missing evidence for a stronger interpretation. It cannot
ignore known contradictory connectivity. For example, valid normal input
geometry can lack a known tail feed; unrelated rail-sharing inverter devices
cannot become a differential-pair candidate.

Correctness and coverage need separate evidence. Rejecting a stronger stage
must not erase a useful supported input or a literal load attachment. A missed
relation may expose an overrestrictive rule, missing represented connectivity,
or an unimplemented composition. Those explanations must be distinguished;
absence of a tag does not establish absence of the circuit relationship.

For each consequential rule change:

1. State the structural claim, evidence prerequisites and disqualifying
   connections. Document any departure from the paper explicitly.
2. Share predicates when several interpretations depend on the same fact.
   Different evidence requirements must not produce contradictory geometry.
3. Check intended positive variants and counterexamples that change one
   relevant connection. Include both polarities, body/rail variations,
   external current ports and renaming where applicable.
4. Freeze source-based expectations before running newly selected cases.
   Separate an omitted relation from an erroneous emitted one; explain every
   changed member/interface set in the development corpus.
5. Review downstream composition and measurement consequences, then update
   code, dependency metadata, maintained documentation and ontology together.

These are acceptance commitments, not a claim of universal proof. The existing
checks cover specific predicates and source examples; their count does not
measure completeness. The published ACST output is comparison evidence, and
topology variants are not independent validation cases. Pytest and the optional
OTA verifier remain reserved for the user; authorized standalone structural
experiments and compilation provide the evidence recorded here.

## Current correction

The pair-contract audit (local record: `../evaluation/PAIR-CONTRACT-2026-10-04.md`) implements
one normal input-geometry predicate shared by weak, automatically supported
and strict pairs. It rejects declared-rail sources, self-connections and
missing/ambiguous required terminals, while retaining unequal-body inputs.
This is a bounded reviewed correction, not a completed audit of every rule.
The remaining rule review should prioritize loads, feed ownership and
stage-route composition before extending their consumers.

The 2026-10-05 Analog-DB review exposed another restriction: Eq. 20 suppresses
single-pair transconductance when another pair shares its input gates. Two
same-polarity inputs with separate current feeds can satisfy neither that
single-pair rule nor the complementary-input rule. The candidate view now
retains each independently supported unit when a disjoint same-polarity peer
shares both input nets but has a different common source. Input order may be
reversed. Existing current-path, cascode, load and ownership predicates still
apply; another input unit cannot supply its load. The new
`input_relation=independent_parallel_same_polarity_units` property makes this
extension explicit. Paper transconductances and stage numbering are unchanged.

Song DACFC supplies the motivating source example. Authored controls cover both
polarities, reversed inputs, a single shared input, missing feed/load and common
source; the repeated full catalog survey checks downstream changes. This
preserves useful parallel composition without claiming independent electrical
operation, fixed bias, matched inputs or exclusive load ownership. Native E/G
[transfer interfaces](controlled-sources.md) address the separate behavioral
source gap. HBT support is deferred by user direction, 2026-10-05.

## Implemented parallel milestone: resistor-loaded stages

The existing Infineon `adc_comp` already contains three supported differential
inputs with six primitive load resistors. The earlier MOS-only load matcher
missed their stage composition. The resistor producer now recognizes these
source expectations:

| Stage members | Inputs | Resistor-loaded outputs |
| --- | --- | --- |
| `MN31 MN27 MN5 R1 R0` | `cxxx_p_ai`, `cxxx_n_ai` | `q1—R1—vcomp_ai`; `a1—R0—vcomp_ai` |
| `MN4 MN9 MN3 R2 R3` | `e2`, `e2q` | `q2—R2—vcomp_ai`; `a2—R3—vcomp_ai` |
| `MN14 MN17 MN2 R5 R4` | `e3`, `e3q` | `q3—R5—vcomp_ai`; `a3—R4—vcomp_ai` |

All tails return to `inh_lsup`; their gates connect to `ibp_10u_ai`.
Source: `saradc.hsp` (local record: `../evaluation/fixtures/additional/infineon/saradc.hsp`),
`adc_comp` at lines 2530–2577. Tail recognition remains automatic.

The implemented design is a neutral primitive resistor-to-rail relation
followed by explicit resistor-load composition. The literal relation survives
when a stage cannot be established. It must also survive beside MOS loading;
running it only as a fallback would hide mixed loads. Stage composition needs
per-output load witnesses and disjoint input/feed members, while retaining
parallel/shared loads without implying exclusive ownership or matched values.
Resistor loading extends the paper's
[transistor-based load construction](https://arxiv.org/html/2012.09051v2#S5.SS2);
it must be documented separately from Algorithm 3.

Acceptance includes these three stage sets and their six transfer/response
options, preservation of existing interfaces, polarity/terminal-reversal
controls, and exclusions for wrong rails, missing branch support, resistor
connections to gates/tails, and opaque or malformed passives. Mixed MOS/resistor
loads have an explicit composition contract requiring support for every
distinct output. The paper's MOS producer retains its Algorithm 3 predicate.

Capacitors `C0/C1` and `C2/C4` connect the first three stages' signal paths.
They do not become direct-wire signal edges. The capacitor-mediated relation
preserves this useful coupling without claiming DC continuity.
Only `q3/a3` directly attach to the existing clock-fed input stage.

## Other implemented parallel targets

The user authorized these targets together with logic recognition and HDL
export. Sources, interfaces and prospective checks were recorded before first
recognition in `evaluation/parallel-cases.json` and
`evaluation/parallel-prospective-cases.json`. Abstract and generated versions
share lineage. Implementation boundaries are maintained in
[resistor relations](resistive-recognition.md),
[feedback and switching](feedback-switching.md) and
[logic recognition](logic-recognition.md).

| Priority | Target | New relation and acceptance boundary |
| --- | --- | --- |
| 2 | Source-degenerated Gilbert mixer | RF device sources joined through a resistor, separate tail feeds, upper commutating pairs and rail resistor loads. Recognize resistor-mediated differential coupling without requiring literal source equality or treating an LO-controlled feed as fixed bias. |
| 3 | Super source follower and continuous CMFB | A nondifferential local feedback root; two-output resistive combining network feeding an error amplifier. Unequal/unknown resistors cannot establish arithmetic averaging; a local loop alone cannot establish regulation. |
| 4 | Chopper and switched-capacitor CMFB | Complementary parallel MOS channels and switched capacitor attachments. Preserve terminal orientation and actual control connections; phase/complementarity/nonoverlap need evidence beyond net names. |
| 5 | Current-starved ring VCO | Inverter cycle, current-feed devices and separate output buffers. A directed cycle establishes neither startup nor an oscillation frequency. |

Pinned primary netlists:

- [Gilbert mixer](https://huggingface.co/datasets/Arcadia-2026/analog-design-bench/resolve/fde04406e104064eb66c31c689d6312d4b670dc3/tasks/sky130-gilbert-cell-mixer-2p4ghz-pvt-mismatch/solution/circuit.spi).
- [Super source follower](https://raw.githubusercontent.com/MacAnalog/spicexplorer-release/263d0322f8900dc331536fbbe6c0e804514fc454/analog-db/circuits/buf_001_super_follower/abstract/netlist.spice) and [continuous CMFB](https://raw.githubusercontent.com/MacAnalog/spicexplorer-release/263d0322f8900dc331536fbbe6c0e804514fc454/analog-db/circuits/cmfb_002_5t_pmos_input/abstract/netlist.spice).
- [Chopper](https://raw.githubusercontent.com/MacAnalog/spicexplorer-release/263d0322f8900dc331536fbbe6c0e804514fc454/analog-db/circuits/sw_002_chopper_diff/abstract/netlist.spice) and [switched-capacitor CMFB](https://raw.githubusercontent.com/MacAnalog/spicexplorer-release/263d0322f8900dc331536fbbe6c0e804514fc454/analog-db/circuits/cmfb_004_output_switched_cap/abstract/netlist.spice).
- [Current-starved ring VCO](https://huggingface.co/datasets/Arcadia-2026/analog-design-bench/resolve/fde04406e104064eb66c31c689d6312d4b670dc3/tasks/sky130-current-starved-ring-vco-pvt/solution/circuit.spi).

The small [Analog-DB resistor-loaded pair](https://raw.githubusercontent.com/MacAnalog/spicexplorer-release/263d0322f8900dc331536fbbe6c0e804514fc454/analog-db/raw/dp_001_resistive_load/ihp-sg13g2/_dut.spice)
is a useful authored control for the immediate milestone. Its source explicitly
chose a mirror tail for recognition, so it is not independent validation of
the paper-aligned pair rule. Abstract and generated PDK versions share a
topology lineage; symbolic MOS calls need documented interface/polarity maps.
Discovery trail: ASS `testbench-research/CIRCUIT-DATABASES.md` and
`testbench-research/circuit-corpus/discovery/open-designs.md`.

## Explain omitted relations

`explain_pair` and `explain_recognition` cover pair-to-stage composition,
including resistor examples and exact constituent pairs in compound
transconductances. They reuse the actual geometry predicate and emitted
witnesses. A missing stage is reported as uncomposed, without inventing a
unique missing cause.

## Remaining work

The [research map and parallel iterations](research-roadmap.md) is the detailed
current organization: analysis/typed queries, current-transfer relations,
library/control evidence, and independent qualification run as separate lanes.
It compares them against actual circuit tasks, identifies prerequisites and
records staged integration. The 2026-10-05 implementation (local record: `../evaluation/ITERATIONS-2026-10-05.md`)
delivers the bounded analysis, current-transfer, switching and logic-control
slices. Further paper coverage, sequential HDL and electrical qualification
remain evidence-gated experiments. The [BCD lane](bcd-exploration.md) adds
floating-domain and mixed-device research.

Reviewed library contracts now feed exact conditional control-to-rail paths.
Whole-block shutdown still needs stronger electrical evidence; naming a net
`enable` is insufficient. Sequential and
dynamic logic, generalized passive networks, cascoded complementary/CMFB
transconductances and broader paper-rule audits remain separate work. The
current implementation provides bounded combinational HDL, not a timed
mixed-signal model or a complete behavioral reconstruction.
