# Netlist Decomposition

Evaluation and research record paths below refer to local, unshipped evidence.
See [local evaluation and publication](local-evaluation.md).

Recognize which devices form a stack, a bias, a mirror, a differential pair or
an amplification stage from connectivity, with the evidence for each tag
attached. Circuit use and electrical operating conditions remain separate:
a comparator can contain an ordinary differential amplifier.

This unit reads canonical `Circuit` and `Device` objects from the sibling
`spice-canonical` distribution and returns overlapping `BlockTag`s. Each tag
carries its member devices, their roles, the nets involved, its hierarchy level,
and the rule that produced it, so a match can be argued with rather than
believed.

The [recognition pipeline](pipeline.md) makes each scheduled computation explicit,
including prerequisites, pruning, intermediate findings and saved pass history.
`run_decomposition(...)` exposes that history alongside the usual tag view.

```python
from netlist_decomposition import decompose, suppress_false_stacks

tags = decompose(circuit, vdd_nets={"VDD"}, vss_nets={"VSS"})
for tag in suppress_false_stacks(tags):
    print(tag.kind, tag.level, tag.rule)
```

Three ideas carry the rest of these pages:

- **Evidence and abstraction stay explicit.** Analog tags describe connectivity
  and declared device polarity. Combinational HDL additionally uses an explicit
  powered binary switch model or a reviewed library contract. Device names and
  waveforms are not recognition evidence.
- **Supply authority is explicit.** `decompose` takes `vdd_nets` and
  `vss_nets`; automatic power discovery separately retains literal reference
  paths, numeric source constraints and reviewed interface roles. Topology-only
  pairs do not silently become recognition rails or powered Boolean assumptions.
- **Tags overlap and are not a partition.** One device is normally a
  `normal_transistor`, a one-device `transistor_stack`, and a member of larger
  blocks at the same time. The paper explicitly retains useful level-2
  assignments; our broader higher-level relations also preserve overlapping
  evidence as a documented extension.

## What is implemented, and what is not

The reference is Abel, Neuner and Graeb (2021), *A Functional Block
Decomposition Method for Automatic Op-Amp Design*. **This is not the full paper
decomposition, and does not claim to be.**

Implemented: hierarchy level 1 (Eq. 7/8), transistor stacks (Eq. 9), voltage and
current bias and current mirrors via Algorithm 1, the Eq. 19 deletion of
irrelevant multiple assignments, differential pairs and cascode pairs
(Eq. 13–17), the analog inverter (Eq. 18), non-inverting and inverting
transconductances, loads via Algorithm 3, stage biases, amplification stages and
circuit bias via Algorithm 2 (Eq. 30–37), and the compensation and load
capacitors (Eq. 38/39). Source followers, automatic tail-current paths and
shared-source cross-coupled pairs are deliberate extensions with no paper
counterpart. The latter reports
reciprocal gate/drain connectivity without inferring latching or oscillation.
Tail-current paths expose MOS stacks, ideal sources and boundary terminals
without requiring manually supplied bias roles.

[Current mirror branches, blocks and bias](current-mirror-bias.md) separates
the renamed structural tags from `current_mirror_bias`, whose reference is
supplied at a diode-input cell boundary or by a supply-isolated polarization
branch. External drive and electrical operation remain unproved.

`differential_input` and `amplification_stage_candidate` compose this automatic
path evidence without asserting the paper's bias predicate. A separate
`current_mirror_block_candidate` exposes mirror connectivity excluded by that stricter
predicate. `measurement_candidates(tags)` returns reviewable measurement
options, original evidence and unresolved context; see
[recognition evidence and circuit use](recognition-evidence.md).
Later-stage candidates can follow a simple mirror or use separately supported
feed segments. `stage_signal_connection` records local producer/consumer
attachments, including alternative parents and feedback; these are not a
global serial-stage ordering.

Parallel same-polarity input units with distinct supported source feeds can now
compose separate stage candidates when they share both control nets. The paper
transconductance rules remain unchanged. Native E/G
[voltage-controlled transfers](controlled-sources.md) expose their exact control
and output pairs and conditional source-response options, retaining symbolic
coefficients without evaluating behavioral equations.

Passive extensions recognize isolated primitive series RC paths and candidate
two-resistor dividers. `driven_rail_mos` records a neutral stage-to-device
connection. Literal feedback and a renewed check of the complete amplifier
route can support conditional pass-device and regulator-loop candidates;
interstage RC paths can support a compensation-network candidate. These retain
return provenance, loading and unresolved electrical interpretation. A complete
regulator-loop interface enables conditional load/line regulation, dropout,
load-step and loop-response options. No feedback sign, reference generator,
stable operation or exclusive circuit family is inferred.

The output-relations report (local record: `../evaluation/OUTPUT-RELATIONS-2026-10-04.md`)
records this adopted scope. All 118 development cases analyzed and passed
renaming checks. A subsequent frozen reserve evaluation (local record: `../evaluation/reserve-review-2026-10-04.md`)
adds the two Infineon definitions, preserving its first-use result separately.
Development counts and partial prospective expectations do not establish
independent electrical or recognition accuracy.

The control-context continuation (local record: `../evaluation/CONTROL-CONTEXT-2026-10-04.md`)
exposes member gate nets outside signal inputs, literal control-to-rail MOS
connections, and unresolved devices after stage recognition. Measurement options
carry these as immutable context records, preserving stage identities and
original bindings. Unknown terminals stay unlocated circuit context; that
context alone cannot establish digital function, shutdown states or fixed bias.

The parallel continuation (local record: `../evaluation/PARALLEL-2026-10-04.md`) adds
[resistor-loaded stages and source coupling](resistive-recognition.md),
[feedback, switching and cycle relations](feedback-switching.md), and
[combinational logic/Verilog](logic-recognition.md). Known-library functions
require explicit contracts; bounded transistor recognition checks every binary
input assignment under a stated ideal-switch model. HDL carries provenance,
name maps, unresolved boundaries and a complete/partial distinction.

Not implemented: op-amp classification above hierarchy level 4 — the paper's
final composition step; the exact load definitions Eq. 24/25 and the multi-bias
Eq. 26 structure; bias-dependent stack and current-mirror variant names
(cp, mp1, mp2, vr1, vr2, ccm, 4cm, wcm, wscm, iwcm); complementary and CMFB
transconductances over cascoded pairs; cascoded source followers; and Section
4.6 false-stack suppression beyond the differential-pair cases.
[Abel et al. (2021) alignment](paper-alignment.md) states each of these
precisely, including the two places where the implementation reads the paper's
prose rather than its equations.

## Start here

| If you want to | Read |
| --- | --- |
| know exactly which paper rules run, and how each was read | [Abel et al. (2021) alignment](paper-alignment.md) |
| know what a tag kind depends on, and in which pass it appears | [Functional decomposition rule dependencies](rule-dependencies.md) |
| know the conventions — member ordering, polarity, declared rails | the *Conventions* section of [Abel et al. (2021) alignment](paper-alignment.md) |
| distinguish structural evidence from application and testbench context | [Recognition evidence and circuit use](recognition-evidence.md) |
| inspect correctness/coverage commitments and the next development targets | [Rule quality and next work](rule-quality.md) |
| compare parallel research iterations against tasks on available circuits | [Research map and parallel iterations](research-roadmap.md) |
| save one analysis and trace typed connections without rerunning recognition | [Analysis and queries](analysis.md) |
| export findings in canonical tables and create a readable SPICE inspection view | [Reading exports](reading.md) |
| inspect current-input branch correspondence | [Current-transfer relations](current-transfer.md) |
| trace a reviewed logic function into a conditional rail clamp | [Control-driver evidence](control-drivers.md) |
| study DMOS, floating references and level-shifter boundaries | [BCD exploration](bcd-exploration.md) |
| discover local reference paths and preserve device/body/isolation roles | [Power and device evidence](power-evidence.md) |
| understand optional B/PW/NW and the automatic B=S convention | [Body and well interfaces](body-well-interfaces.md) |
| inspect recurrent branches and conditional effects on analog interfaces | [Level-transfer inspection](level-transfer.md) |
| inspect source-output feeds and distinct gate drivers | [Output composition](output-composition.md) |
| inspect native E/G control/output pairs and source-response options | [Voltage-controlled sources](controlled-sources.md) |
| recognize simple logic and export its justified HDL islands | [Logic recognition and HDL](logic-recognition.md) |
| inspect resistor loads, source coupling and input explanations | [Resistor relations](resistive-recognition.md) |
| inspect local feedback, switching and signal cycles | [Feedback and switching](feedback-switching.md) |
| know what the unit refuses to do | the *Exclusions* section of `ONTOLOME.md`, next to this directory's parent |

## Development state

`ONTOLOME.md` records this unit's development state as **prototype**, and that
is meant literally: the rules here are runnable evidence for the hypothesis that
explicit, inspectable structural evidence can support useful functional
interpretation. Matches, false positives, missed structures and dependency
friction are all expected to change rules, passes, the sibling canonical
contract, or the unit's boundary. The tag taxonomy is an implementation, not a
settled claim of completeness.

The corresponding promise is narrow and worth stating: a tag is only emitted
where its full structural predicate holds. Where the predicate is weaker than
the paper's, the kind says so in its name — `differential_pair_candidate` is a
candidate, and the *Exact versus candidate names* section lists every such case.

```{toctree}
:maxdepth: 2
:caption: Netlist Decomposition

paper-alignment
recognition-evidence
rule-quality
local-evaluation
research-roadmap
pipeline-next-concepts
analysis
reading
canonical-reader-input
current-transfer
control-drivers
bcd-exploration
power-evidence
body-well-interfaces
technology-contracts
bipolar-recognition
bias-networks
pipeline
current-mirror-bias
compound-bias
stage-graphs
controlled-sources
domain-qualification
domain-transfer
digital-front
modes
sequential-logic
level-transfer
output-composition
domain-soundness-review
domain-usability-review
resistive-recognition
feedback-switching
logic-recognition
rule-dependencies
api
```
