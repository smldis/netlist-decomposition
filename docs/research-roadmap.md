# Research map and parallel iterations

Evaluation and research record paths below refer to local, unshipped evidence.
See [local evaluation and publication](local-evaluation.md).

2026-10-05. This organizes research around the pipeline and circuits available
in ASS. The initial map was a read-only study of the verified 131-entry baseline.
The user subsequently authorized all four lanes in parallel and added a BCD
exploration lane. The implementation record (local record: `../evaluation/ITERATIONS-2026-10-05.md`)
distinguishes the delivered analysis/current-transfer/control slices from the
remaining evidence-gated experiments. Electrical simulation has not run.

The subsequent [ten pipeline concepts](pipeline-next-concepts.md), now authorized
and implemented in bounded parallel slices, continue the domain/output and body/well work. They separate
confirmed omissions from missing source evidence and organize independent
soundness/usability review around parallel streams.

The central research question is: **which circuit questions can explicit
connectivity, library authority and composition answer reliably, and which
missing facts prevent a stronger answer?** Usability means finding interfaces,
tracing typed connections, understanding control conditions, exporting justified
HDL and selecting measurement starting points. It is measured by those tasks,
with the evidence and remaining uncertainty visible.

## Current pipeline and research boundaries

```mermaid
flowchart TD
    S[Source netlists and declared model, interface and rail settings]
    P[Survey preparation: canonical extraction, DUT selection and expansion]
    HP[Separate library workflow: canonical definitions and instances]
    C[One canonical Circuit]
    H[Preserved definitions and cell occurrences]
    L1[Pass 1: normal and diode MOS]
    L2[Pass 2: stacks, biases, pairs, passive and switching facts, static CMOS logic]
    L34[Pass 3: coupled level 3 and 4 composition, routes, feedback and context]
    T[Immutable overlapping tags]
    Q[Measurement options from existing tags]
    E[Pair explanations from existing tags]
    A[Optional immutable analysis and typed queries]
    G[Separate library-aware logic recognition and definition verification]
    V[Combinational HDL, net map and explicit remainder]
    S --> P
    P --> C
    S --> HP --> H
    C --> L1 --> L2 --> L34 --> T --> Q
    T --> E
    T --> A
    E --> A
    C --> G
    H --> G --> V
    G --> A
```

There are **three execution passes and four tag levels**. Stage and bias
dependencies keep levels 3 and 4 together. Context currently runs inside stage
resolution; final feedback attachments and CMOS cycles are appended afterward.
`max_level=3` completes that whole pass and then filters its returned view.
The exact pipeline review (local record: `../evaluation/research-2026-10-05/pipeline-and-iterations.md`)
records the nested order and source files.

Preparation currently lives in the evaluation adapter, using canonical's public
APIs; `decompose` accepts an already prepared `Circuit`. The default pipeline
emits static transistor-level `logic_gate` tags. Known-library recognition and
HDL use a richer API. The optional analysis consumer now retains these results,
source evidence and explicit scope correspondence; explanations can consume
existing tags. Standalone convenience explanation calls still run recognition.
The core `decompose(Circuit)` contract remains useful and unchanged.

| Boundary | Implemented evidence | Research question |
| --- | --- | --- |
| Preparation → circuit | Source hashes, instance paths, model/wrapper maps, declared rails, unresolved leaves | Can one analysis preserve both flattened analog and hierarchical library identities, including missing interfaces? |
| Devices → local structures | Normal MOS, stacks, strict/candidate pairs and mirrors, automatic current feeds, passives, switches, static Boolean functions | Which predicates remain sound and sufficiently complete on arbitrary circuits outside the paper's op-amp assumptions? |
| Structures → compositions | Stages, direct routes, resistor/capacitor relations, local feedback and cycles | Which useful current-transfer or conditional connections are still missing, without changing a topology fact into an operating claim? |
| Logic → analog controls | Logic functions and literal control-to-rail connections exist separately | What exact driver function reaches a control, with what supply, well and loading assumptions? |
| Evidence → user task | Tags, measurement options, pair explanations, separate HDL results | Can a caller answer a circuit question from one inspectable analysis without manually joining or rerunning these surfaces? |

The decomposition paper is the structural baseline; FUBOCO supplies the related
functional-interface composition perspective. Neither certifies the operation
of every arbitrary matching netlist. Preserve the distinction between paper
predicates, our extensions, Boolean assumptions and electrical evidence.
Primary-source comparison (local record: `../evaluation/research-2026-10-05/research-basis.md`).

## What the available circuits can establish

The saved baseline contains **131 local circuit entries**, including 101
LOADBench op-amps. All analyzed and passed the saved renaming checks without
truncation. This research rechecked the saved run against **18 runtime files,
five canonical files and 131 input files**, with no digest mismatch. See the
machine-readable inventory (local record: `../evaluation/research-2026-10-05/circuit-inventory.json`).
The existing 247 partial structural annotations and 3,709 controls establish
specific checked claims, not whole-circuit accuracy. Source intent, topology
lineage and overlapping tags prevent treating entry counts as independent
recognition successes.

The following comparison concerns structural/API tasks. A local netlist is not
thereby ready for simulation; model resolution, operating conditions and bench
semantics remain separate. Detailed source-level evidence is in the
circuit usability review (local record: `../evaluation/research-2026-10-05/circuit-usability.md`).
The 18-task comparison sheet (local record: `../evaluation/research-2026-10-05/task-matrix.csv`)
records a concrete question, current status, proposed iteration and acceptance
condition for each selected scope. These are source/evidence assessments, not
timed user studies. The authored library chain is separate from the 131 corpus
entries.

| Available circuit | Useful now | Concrete remaining obstacle | Best next experiment |
| --- | --- | --- | --- |
| LOADBench and five ALIGN OTAs | Input, mirror and stage interfaces; direct routes and measurement options | Many overlapping interpretations require inspection; a successful reference comparison is not independent truth | Reusable queries on simple and multistage examples; target paper gaps only after locating an actual witness |
| Infineon ADC comparator | Four candidate stages, including the three resistor-loaded stages; four capacitor links and two direct stage links | The caller must preserve direct versus capacitor-mediated connections; seven unresolved leaves remain | One source-linked path explanation distinguishing `C0/C1/C2/C4` from direct `q3/a3` connections |
| Infineon bandgap / vcomp amplifier | Automatic feeds, conditional stages and literal control/rail connections | All five Infineon scopes emit zero static logic gates: well pins are not declared equivalent to supplies; helper `Q1` interfaces remain unresolved | Audit actual driver evidence and report blocked proofs; never manufacture digital certainty from a cell name or bulk-pin name |
| Four SkyWater cells and four-cell chain | Verified functions and complete binary HDL; upstream-model comparisons passed | Library-aware results and the default structural pipeline are separate workflows | Positive test for one analysis entry point, preserving cell occurrences, truth functions and export provenance |
| Gilbert mixer | Resistor-coupled RF inputs, separate feed evidence, upper input structures and two rail load resistors | No stage tag describes the whole mixer; RF drain-to-upper-source connections are not gate-driven stage edges | Record exact current-transfer interfaces on `drfp/drfn`, retaining RF/LO distinctions; require no multiplier or gain claim |
| Chopper / switched-capacitor CMFB | Four / eight complementary channel pairs; sixteen capacitor attachments in the latter | Gate connections alone do not establish clock complementarity, phase or stored-charge behavior | Conditional connectivity queries with explicit control assumptions; unknown phases remain unknown |
| Current-starved ring VCO | Five-core cycle with feed witnesses; two buffer logic gates | The ring is not a combinational function; initialization and oscillation remain unproved | Export only the justified buffer portion, preserve its cut input, and explain why the ring remains outside HDL |
| ALIGN ring oscillator | Represented channel geometry | PMOS sources use `vctl`, which is not a declared high rail; no static logic proof follows | Positive example for explaining an unproved supply/feed prerequisite; do not simply relabel `vctl` a rail |
| Analog-pmic / Mabrains LDOs | Literal direct/divided loop candidates and regulator measurement options | Feedback sign, operating point and measurement conditions remain unresolved | Query the complete loop evidence and list the missing bench facts |
| Open RL LDO and parent fixture | Automatic current input; parent distinguishes a direct feedback occurrence from a source-separated one | Two opaque passive wrappers in the open core; probes and scope affect represented feedback | Compare the same core at both scopes; preserve missing feedback and opaque boundaries rather than hiding them through preparation |
| Super follower / continuous CMFB | Literal source-output feedback / a resistor-combining junction attached to a stage input | Local feedback does not prove a complete buffer; resistor connection does not establish averaging | Typed local-loop and combining-path queries with exact endpoints and unresolved interpretation |

Two especially useful contrasts are already present: the SkyWater chain versus
Infineon's incomplete logic evidence, and the open RL LDO versus its parent
fixture. They test both a successful answer and justified refusal. Merely adding
an orchestration layer cannot resolve missing well, model or terminal facts.

## Compare the possible iterations

These are qualitative priorities based on the present cases, not measured
effort estimates or numerical scores.

| Candidate iteration | Immediate usability | Evidence readiness | Main risk / decision |
| --- | --- | --- | --- |
| One analysis result and typed queries | Broad: comparator, LDO, CMFB, VCO and library chain become easier to inspect | Existing outputs suffice for the first prototype | Recommended first; preserve distinct scopes, edge meanings and unresolved facts |
| Current-transfer composition | Focused, substantial gain for the Gilbert mixer and later analogous arrangements | Exact source connectivity and feed witnesses are already available | Run in parallel; begin with a neutral relation, then assess any stronger stage interpretation |
| Logic provenance and conditional control effects | High potential for mixed-signal bias/control understanding | SkyWater is a positive; Infineon currently exposes missing prerequisites | Begin evidence/profile audit now; join control effects only when the driver and rail conditions are justified |
| Targeted paper coverage | Useful when it adds a missing interface or relation in an existing op-amp | Existing corpus is available, but each missing variant needs a located source witness | Keep an audit lane; prioritize useful recovered evidence over variant naming alone |
| Additional circuit families | Useful for a named omission or a needed independent counterexample | ASS has further source inventories; netlisting/model readiness varies | Acquire per hypothesis, with lineage and prospective expectations recorded |
| Sequential or dynamic HDL | Eventually useful for latches, comparators and switching controllers | Current cross-coupling/cycle tags do not supply a transition-system contract | Later iteration: specify state, reset, clocks and invalid conditions before claiming equivalence |
| Executable analog benches | Moves from structural usefulness to measured engineering behavior | Current outputs are options, with operating/fixture requirements still open | Separate later experiment; do not count structural recognition as bench qualification |

## Authorized parallel schedule and implementation status

Lanes A–D now have runnable deliverables: [analysis and typed queries](analysis.md),
[current-transfer relations](current-transfer.md),
[library/control evidence](control-drivers.md), and
independent task/coverage qualification (local record: `../evaluation/ITERATIONS-2026-10-05.md`).
The bounded conditional switch and authored logic-to-clamp compositions also
implement the evidence-ready parts of iteration 2. Missing Infineon evidence,
sequential behavior and electrical qualification remain visible prerequisites.
The following schedule retains the research questions and acceptance criteria.

Each iteration ends with a usable circuit example and reviewed evidence. The
lanes proceed independently where their inputs already exist; integration is
serial so conflicting edits cannot silently change shared predicates.

### Iteration 1: make existing evidence usable and expose the next missing relation

| Lane | Bounded deliverable | Acceptance on available circuits |
| --- | --- | --- |
| A — Analysis and queries | Prototype an optional analysis entry point and queries over one saved result; preserve source/occurrence correspondence | Explain comparator direct/capacitor paths and both RL LDO scopes without losing any witness, measurement binding or unresolved leaf |
| B — Current-transfer relations | Describe RF drain-to-upper-pair source attachments and load/feed correspondence | Gilbert `XRFP.d=drfp=XQ1.s=XQ2.s` and `XRFN.d=drfn=XQ3.s=XQ4.s`; wrong-branch and reused-device variants must fail |
| C — Library and control evidence | Reusable reviewed cell profiles; driver-provenance query; inventory missing well/interface facts | Preserve complete SkyWater-chain evidence; explain Infineon's zero-logic result and VCO's buffer-only HDL without upgrading unknowns |
| D — Independent qualification | Freeze task expectations and counterexamples before feature runs; review existing load/feed/route assumptions and selected paper gaps | Separate wrong emissions, missed expected relations, correct abstentions and newly answerable questions; inspect every semantic delta |

A thin consumer of canonical preparation, decomposition and logic results is the
first architectural experiment. Compare it with extending `decompose` only if
the prototype exposes unavoidable repeated recognition or inconsistent
identities. Parsing remains canonical-owned; library authority and analog
assumptions remain explicit. This thin consumer is now the adopted prototype
mechanism; canonical parsing and the core decomposition interface were not replaced.

One integration owner controls shared pass registration, stage composition,
dependency metadata, public exports and ontology. Other lanes own bounded
producer/query modules and separate expectations. Candidate file assignments
and the alternative core-API design are in the
pipeline review (local record: `../evaluation/research-2026-10-05/pipeline-and-iterations.md`).

### Iteration 2: combine verified relations under explicit conditions

Continue A with hierarchical/flattened evidence joins; continue B with typed
current, capacitor and switch paths; advance C to control-condition predicates
and clamp connections only after driver evidence is available. D independently
reviews these compositions and the effects on measurement interfaces.

Use the comparator and CMFB for typed paths, the mixer for current transfer,
and a verified logic-to-control fixture for the positive conditional-clamp
case. The delivered mixed fixture is explicitly authored, with frozen expected
driver and clamp relations; it is not a newly acquired circuit-family witness.
Keep Infineon as a real boundary
case until documented supply/well and cell evidence closes its gaps. An enabled
clamp path does not force a contested analog node to a rail or establish
whole-block shutdown. Switch-state connectivity does not establish clock
nonoverlap, sampled values or charge conservation behavior.

Iteration 1 B and the initial C audit can start together. Conditional effects
depend on C's accepted driver evidence; they do not block A's usable queries or
B's literal current-transfer relation.

### Iteration 3: choose expansion from measured task failures

Use the omission records to select a small number of cascoded complementary/
CMFB, multi-bias, complex-mirror or standalone-root cases. First locate the
needed structure in LOADBench, ALIGN, RAFFC or the ASS source inventory; no
claim is made that every named family already contains every missing variant.
Run a separate electrical-preparation experiment only for a circuit with the
required model/bench context. Sequential HDL becomes a separate lane once a
reviewable state contract and an independent transition reference exist.

### Lane E: BCD, mixed device capabilities and floating domains

The [BCD exploration](bcd-exploration.md) exercises three pinned public
high-voltage CMOS level shifters separately from the baseline corpus, and
authored floating-domain counterexamples. It exposed and corrected unproved
Boolean propagation across supply domains. The subsequent
domain/output iteration (local record: `../evaluation/DOMAIN-ITERATION-2026-10-05.md`) implements
device capability profiles, automatic local reference evidence, recurrent
branch/control queries and output composition. Independent soundness and
usability roles review these additions. Four fresh source scopes and two VDMOS
extraction probes remain distinct from the development regression. Qualified
level-transfer/state contracts remain a next experiment; the source inventory
does not yet establish a simulation-ready mixed DMOS/CMOS circuit.

## Common acceptance record

For each circuit/task pair, record the source and preparation assumptions, the
question, expected members/terminals or expected abstention, current answer,
proposed answer, changed evidence and verification method. Use these outcomes:

- **Supported now:** the current evidence answers the specified question.
- **Manual assembly:** sufficient facts exist, but callers must join them.
- **Missing rule:** source-inspected connectivity is present and the relation is
  inside the proposed contract, but the pipeline does not emit it.
- **Missing evidence:** an interface, library authority, supply/well relation or
  operating condition is unavailable; a new rule alone cannot fix it.
- **Outside the current abstraction:** timing, stored charge, startup or other
  behavior needs a separately justified model.

Correctness is a gate: an incorrect emitted relation, including a candidate,
must be corrected before accepting an iteration. Coverage is checked separately
against frozen expected relations. Keep unmatched useful facts visible, and
do not weaken a predicate merely to increase a count. Check renaming, malformed
terminals, polarity/body variations, wrong branches, ownership reuse, opposing
drivers and missing hierarchy where relevant. Reuse an independent switch
oracle/upstream HDL for Boolean claims; use circuit-specific electrical
experiments only for explicitly chosen behavioral claims. Testbench parameters
and external current-input roles must not be conflated: bias-role discovery
remains automatic.

Run focused experiments first, then the shared 131-entry regression after
integration. Preserve original failed expectations and source lineages. Pytest
and the optional OTA verifier remain reserved for the user. Each executed lane
records its scope, source hashes and checks in the implementation record.

## Evidence and research sources

- Current verified implementation and results (local record: `../evaluation/PARALLEL-2026-10-04.md`)
  and [rule-quality commitments](rule-quality.md).
- Pipeline/architecture review (local record: `../evaluation/research-2026-10-05/pipeline-and-iterations.md`),
  actual-circuit usability review (local record: `../evaluation/research-2026-10-05/circuit-usability.md`)
  and primary-literature comparison (local record: `../evaluation/research-2026-10-05/research-basis.md`).
- ASS circuit-database research (local record: `../../testbench-research/CIRCUIT-DATABASES.md`)
  and source inventory (local record: `../../testbench-research/circuit-corpus/INVENTORY.md`).
- [Abel et al. decomposition, §§4 and 7](https://arxiv.org/html/2012.09051v2),
  [FUBOCO, §§2–3](https://arxiv.org/html/2101.07517v2), and
  [ACST source](https://github.com/inga000/acst).
