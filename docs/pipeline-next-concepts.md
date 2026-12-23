# Ten next concepts for the rule pipeline

Evaluation and research record paths below refer to local, unshipped evidence.
See [local evaluation and publication](local-evaluation.md).

Continuation authorized in full by the project owner, 2026-10-05. Native agents
implement parallel lanes with independent soundness and usability review.
The original questions and acceptance concepts below retain their research
meaning; bounded delivered slices and remaining evidence are recorded in the
pipeline expansion report (local record: `../evaluation/PIPELINE-EXPANSION-2026-10-05.md`).
The immediate comparison baseline is the body/well correction (local record: `../evaluation/BODY-WELLS-2026-10-05.md`).
Existing dated evaluations retain their original scope.

The user's refinements are adopted: reusable interfaces use TOML; every wrapped
family can expose independent PW/NW/substrate contacts without internal
inspection; directed stage cycles receive explicit ownership and mode checks;
switches define conditional analog/digital interfaces; exact known library cells
are identified before the analog passes. Substrate contacts leave conduction
but remain in literal evidence for domain requirements.

| Concept | Delivered entry point or relation | Maintained contract |
| --- | --- | --- |
| 1 | `load_technology`, `resolve_technology`, `analyze_circuit(technology=...)` | [TOML interfaces](technology-contracts.md) |
| 2 | `explain_bias`, `trace_bias`, `shared_bias_roots` | [Bias dependencies](bias-networks.md) |
| 3 | Coupled gate/source references and multi-reference controlled stacks | [Compound bias](compound-bias.md) |
| 4 | Complementary source-output pairs, RC gate feeds and paired output networks | [Output composition](output-composition.md) |
| 5 | Exact wrapped passive projection and bounded BJT geometry | [Interfaces](technology-contracts.md), [BJT](bipolar-recognition.md) |
| 6 | `directed_stage_paths`, additional typed gate-drive/passive edges | [Directed graphs](stage-graphs.md) |
| 7 | `control_loop_candidates`, `common_mode_controls` | [Directed graphs](stage-graphs.md) |
| 8 | `prepare_digital_front`, `mode_views` | [Early digital boundaries](digital-front.md), [modes](modes.md) |
| 9 | Reviewed state cells, transition query and partial sequential HDL | [State contracts](sequential-logic.md) |
| 10 | Reference-relative device limits and reviewed transfer prerequisites | [Device requirements](domain-qualification.md), [transfer contracts](domain-transfer.md), [BCD research](bcd-exploration.md) |

The initial priorities were **bias dependencies (2), cascoded source-output
composition (4), and heterogeneous paths (6)**. Reusable interfaces (1 and the
first part of 5) make these useful on more technologies. Each target ends
in a circuit question answered with inspectable evidence.

The [decomposition paper](https://arxiv.org/html/2012.09051v2) supplies structural
predicates and some remaining bias compositions; [FUBOCO](https://arxiv.org/html/2101.07517v2)
motivates composition through functional interfaces. Source inspection determines
which missing relations are useful in this corpus. A paper gap alone does not
establish a missing relation in a particular circuit.

## 1. One reusable contract for an opaque device family

**Question:** can a recognized transistor wrapper participate consistently in
analog, power, recurrence and logic rules without opening its implementation?

The body/well correction shares the semantic D/G/S/B/PW/NW resolver. The next
step is one reviewed technology contract that supplies ordered external pins,
device family/polarity, supported abstractions and provenance to its consumers.
An exact cell/model identity plus an explicit interface variant selects the
contract. This replaces repeated, potentially inconsistent preparation maps;
it does not require per-instance bias labels.

**Use:** three-terminal MOS wrappers, six-terminal D/G/S/B/PW/NW wrappers,
IHP/SKY devices and profiled DMOS. Required topology roles are D/G/S. B defaults
to S only when absent; explicit B, PW and NW remain separate. Thermal terminals
remain thermal. Preserve original model identity and literal canonical pins.

**Acceptance:** the same instance gives consistent terminal bindings to every
consumer; wrong arity, duplicate roles, malformed explicit B and ambiguous
variants fail visibly. A topology contract must not silently authorize an ideal
Boolean channel, voltage rating or well connection. Adapt existing canonical
external signatures and capability profiles before introducing another registry.

## 2. Automatic bias provenance and dependency networks

**Question:** which reference, external current input or signal-dependent
branch controls each stage, and which blocks share that dependency?

Compose existing automatic current-feed and mirror facts into producer-to-gate
consumer relations. Trace shared roots, intermediate branches, external current
boundaries and closed dependency cycles. Expose a query such as “what depends
on this reference?” and retain unresolved branches rather than assigning every
gate a fixed-bias role.

**Use:** `additional/infineon-vcomp-amplifier`,
`loadbench/SymmetricalOpAmp12`, `loadbench/SymmetricalOpAmp13`, and
`heldout/adb/buf_ppsf_bs`. The buffer supplies IREF, VBN/VBP and distinct local
reference/consumer paths; the symmetrical op-amps supply coupled gate/source
references. These are not all independent fixed current sources.

**Acceptance:** no manual current-input annotation; exact reference and consumer
members survive renaming; signal-fed and cyclic references remain explicit.
A gate reference, mirror connection or diode tie does not establish a constant
current, a fixed voltage or a mirror ratio.

## 3. Compound bias generators and exact mirror control roles

**Question:** what additional control/reference relationships distinguish a
compound bias generator or mirror after its basic connectivity is recognized?

Add bounded composition rules for selected multi-reference generators and
complex mirror arrangements. Audit the paper's multi-bias construction and
variant predicates against actual terminal witnesses, then expose useful input,
reference, output and internal control roles. Keep the existing load Algorithm 3
interpretation; this proposal does not replace it with stricter load equations.

**Use:** inspect `loadbench/SymmetricalOpAmp12/13` and related LOADBench
instances first. The saved baseline already recognizes 140 strict mirrors whose
variant is `unclassified`; these are not 140 missed mirrors. Pairwise mirrors
sharing a reference are already available as overlapping tags.

**Acceptance:** add a composition only after an exact source witness and
one-connection counterexamples are recorded. Variant names must follow their
predicates and add a useful interface or dependency. If a particular paper
pattern has no witness, retain it as a source-acquisition hypothesis. Do not
infer current ratios from topology alone.

## 4. Cascoded push-pull source-output and capacitor gate-feed composition

**Question:** where is a source-driven output when its drain paths reach the
rails through other transistors and its gates have distinct bias/capacitor feeds?

Recognize complementary source-output branches through channel stacks, then
attach their exact resistor and capacitor gate-feed paths. Compose the two
outputs when the circuit supplies a differential arrangement. This extends the
already delivered local super-follower feedback/feed relation.

**Use:** `heldout/adb/buf_ppsf_bs` has 39 devices and a confirmed omission.
XNM0/XPM0 share VOP; XNM2/XPM2 share VON. Their drains reach supplies through
upper devices; C1/C3/C5/C7 connect outputs to upper gates, with separate resistor
bias feeds. Existing tags describe local devices and biases but do not compose
these source-output structures.

**Acceptance:** preserve exact D/S orientation, upper/lower device membership,
gate feeds, output attachments and body/well provenance. Moving a capacitor,
changing stack polarity or merging outputs must change the corresponding
relation. The initial result describes connectivity; unity gain, bootstrapped
overdrive, class-AB operation and charge evolution require additional evidence.

## 5. Typed passive interfaces and bounded bipolar structures

**Question:** which useful feedback and reference relations are hidden by an
opaque primitive wrapper or unsupported device family?

First resolve documented resistor/capacitor interfaces without expanding their
internals. Distinguish conduction terminals from substrate pins. Preserve
resolved values and parameter context where available, enabling bounded divider
and sensing descriptions. Then add explicit bipolar C/B/E/(substrate) contracts
and small local diode, reference-branch and shared-emitter structures.

**Use:** `ldo/sky130_ldo_rl` and its parent contain unresolved XCfb/XRfb and
output-load wrappers; the Mabrains LDO provides an explicit resistor divider.
The public `vdmos-100W.sp` includes declared NPN/PNP models and local Q3–Q6
structures. Infineon bandgap Q0–Q3 remain an interface-evidence task until the
LATPNP contract is authoritative.

**Acceptance:** a three-terminal resistor's substrate is not a conduction end;
capacitors do not establish DC continuity. Ratios require resolved values, and
an unloaded divider formula requires the corresponding loading assumptions.
BJT topology alone does not establish PTAT/CTAT generation, temperature
compensation or complete bandgap operation. Parsing stays canonical-owned.

## 6. Composable typed paths and loop evidence

**Question:** how does a selected input, stage output or control reach another
block, and what conditions does that complete route require?

Extend the existing relation graph and `typed_paths` API to compose heterogeneous
relations: direct wires, current transfer, resistor/capacitor coupling, switches,
output-stage connections and source/probe boundaries. Output-composition tags
are presently queryable but are not projected into all relation-edge/path
queries. Retain each edge's meaning and accumulate conditions for the route.

**Use:** Infineon ADC comparator, Gilbert mixer, `align/cm_ota`, the cascoded
buffer, and both RL LDO scopes. The parent LDO's literal feedback occurrence
and source-separated occurrence must yield different evidence. Vprobe1's AC
excitation and Vprobe2's DC-zero condition cannot become a wire in every analysis.

**Acceptance:** source-to-destination witnesses must be reconstructable, with no
invented transconductance direction or negative-feedback sign. A capacitor
cannot close a DC path; a current-transfer relation cannot masquerade as a gate
drive. Keep conflicting drivers and overlapping structures visible. Reuse the
existing graph rather than build a second connectivity engine.

## 7. Common-mode sensing, comparison and actuation composition

**Question:** how are output signals sensed, compared with a reference and used
to control the main amplifier's common mode?

Begin with a sensing-to-error-stage-to-control-output relation. Add actuation
and closed-loop composition only when the enclosing amplifier occurrence is
available. Retain signal polarity, passive weighting evidence and the exact
devices reached by the control output.

**Use:** `parallel/cmfb_002_5t_pmos_input` contains RMP/RMN feeding `cm_sense`,
comparison against `vref`, and output `vcmfb`. Its controlled amplifier is outside
the selected DUT, so this source presently supports only the open control
interface. An enclosing source must be located for closed-loop acceptance.

**Acceptance:** unequal or unresolved resistors cannot imply arithmetic
averaging, and symmetric names are not value evidence. A `tccmfb` local pattern
does not by itself prove an external feedback loop. The earlier screen inspected
46 formal cascode tags and found no missing complementary/CMFB compound witness
among that evidence; acquire one before prioritizing that additional predicate.

## 8. Mode-conditioned analog decomposition

**Question:** which structural paths and bias dependencies remain available
for each justified digital control state?

Compose the delivered driver, clamp and conditional-switch facts into a view
of the circuit under explicit control conditions. Track paths that open, close
or become contested, and distinguish valid modes, unsupported combinations and
unknown controls. A known logic-library function can supply control relations;
a signal name cannot.

**Use:** chopper `parallel/sw_002_chopper_diff`, switched-capacitor CMFB,
Infineon vcomp's enable/clamp connections, and class-D control boundaries.
Gilbert upper branches can supply oriented conditional current-routing facts
when their channel assumptions are explicit.

**Acceptance:** preserve alternate feeds and competing drivers. A gate-to-rail
clamp does not establish whole-block shutdown. Evaluate all control combinations
under the selected channel model; do not assume complementary or nonoverlapping
clocks. Switch connectivity does not determine sampled voltages, stored charge,
dead time or switching transients.

## 9. Library-first state recognition and sequential HDL

**Question:** can a known latch or flip-flop become a justified stateful HDL
component, with the unexplained circuit remainder still visible?

Extend the existing library-first combinational workflow with a bounded state
contract: state variables, next-state/output equations, clock/event semantics,
reset/set precedence and invalid input states. Verify a small known library
cell against an independent upstream transition reference before exporting it.
Add transistor-level state inference later, for explicit bounded patterns.

**Use:** acquire pinned latch/flip-flop definitions and upstream HDL from the
available logic-library sources. Existing recurrent level-shifter cores,
comparator and ring/class-D cycles are useful boundary cases; they do not
automatically supply a digital state machine.

**Acceptance:** exhaustive bounded transition comparisons, reset/hold cases,
unknown/high-impedance/contention treatment and explicit initial-state limits.
Do not translate every cycle into a latch or a free-running ring into a Boolean
state machine. Keep metastability, oscillation, analog regeneration time and
dead-time guarantees outside the first export contract.

## 10. Qualified local-domain and BCD transfer contracts

**Question:** under what explicit conditions may information cross between
floating or unequal supply domains containing different transistor families?

Build on delivered device capabilities, local reference evidence and recurrent
branch/control facts. Add contracts for local high/low references, body/well
requirements, supported channel behavior and specific domain-crossing functions.
Keep numeric offsets, topology evidence and behavioral authority distinct.

**Use:** pinned SKY I/O and IHP LevelUp/LevelDown cells and authored floating
reference cases exercise local-domain evidence. The half-bridge stresses
controlled power-output paths; the bootstrap buffer stresses source-following
and capacitor-coupled gate interfaces. Neither establishes a floating power
domain. Discrete VDMOS examples exercise device families. These sources do not
yet provide a qualified integrated DMOS/CMOS BCD witness; finding and preparing
one is part of this lane.

**Acceptance:** a gate's truth function is interpreted in its local domain.
Cross-domain propagation requires a reviewed transfer contract, with unsupported
well, supply or model conditions reported explicitly. Device naming alone cannot
establish voltage ratings, safe operating area, isolation, dead time or safe
power sequencing. Start with interfaces and bounded transfer behavior rather
than attempting a complete high-voltage simulator.

## Parallel organization and review

These are work streams, not a request for ten simultaneous edits to shared
pipeline files. Bounded subagents own producer/query modules; one integration
owner controls shared registration, dependency metadata, public exports and
ontology. Additional work starts as capacity becomes available.

| Stream | Targets | First concrete deliverable |
| --- | --- | --- |
| Analog relations | 2, 4; then 3 | Bias-dependency query and the actual missing buffer composition |
| Interfaces and passive devices | 1, 5 | One opaque device contract consumed consistently; resolved RL passive roles |
| Paths and feedback | 6; then 7 | Comparator/LDO route explanations; open CMFB sensing/control interface |
| Conditional and stateful behavior | 8, 9 | Exhaustive chopper mode views; one separately verified library state cell |
| BCD exploration | 10 | Explicit local-domain crossing prerequisites and one additional qualified source target |
| Independent soundness and usability | All | Review claims/counterexamples and whether a circuit question is newly answerable |

Rules already retain tags, witnesses, scope and some rejection explanations.
Extend those existing surfaces as needed: share a predicate when multiple
consumers need the same fact, expose missing prerequisites, and keep a supported
weaker relation when stronger composition fails. Avoid a general framework
rewrite before a concrete rule needs it.

For every implemented slice, freeze source-based expected members/interfaces
and deliberate counterexamples before the feature run. Review incorrect
emissions (including candidates), omitted useful relations and correct abstention
separately. Check body/rail variants, alternate feeds, branch/device ownership,
renaming and downstream measurements as relevant. A finite suite supplies
bounded evidence; it does not prove universal absence of false matches.

The 131-entry development corpus and already-used held-out scopes are regression
material. Additional family variants are not automatically independent validation.
Acquire new source scopes through the ASS circuit-database inventory (local record: `../../testbench-research/CIRCUIT-DATABASES.md`)
for specific hypotheses, recording lineage and expectations before recognition.
Soundness and usability reviewers should remain independent of the feature
author wherever staffing allows.
