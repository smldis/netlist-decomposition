# Netlist Decomposition Ontology

This is the ongoing self-study of the component rooted here. Briefly inhabit
its perspective as you work: what are you learning about what it is, why it
exists, and what it might become? Help this account evolve when you have
something useful to add.

## Purpose and scope

Netlist Decomposition recognizes MOS, bounded bipolar and passive structures,
conditional signal/output-feedback relationships, and bounded library state and combinational logic with an
explicit HDL abstraction in a canonical SPICE circuit using explicit
tagging sets, dependency metadata, and composition passes aligned in part with
Abel, Neuner, and Graeb (2021).

## Mode of being

**Development state:** `prototype`

Its present runnable rules study whether explicit, inspectable structural
evidence can support useful functional interpretations over the canonical
netlist contract. Matches, false positives, missed structures, and dependency
friction may justify revisions to rules, passes, the sibling contract, this
unit's boundary, or its ontology. The current paper alignment and tag taxonomy
are evidence-bearing implementations rather than a claim of completeness;
changes should retain explainable outputs and proportionate regression tests.

## Current contracts

Owner direction, 2026-10-18: stop using AnalogToBi and its derivative rows in
active engineering-reference evaluations. Frozen selections, source payloads
and prior results remain historical evidence. Active local selection now keeps
the six other previously selected LDOs plus the separately reconstructed
`curated_2335` exception. Selection policy does not enter source-independent
recognition predicates or imply that the remaining cases are electrically qualified.

The curated exception restores a real amplifier definition and occurrence-local
net identities, removes duplicate local device names, and corrects the outer
M1 gate and unused VB2 port against the supplied Cadence screenshot. The
amplifier tail is distinct from the driver's diode/control node; its internal
VB1 is also private, distinct from the former root bias port. The initial
reconstruction exposes the three visible signal pins and explicit supplies.
The owner subsequently removes root M1 and its VB1 port and exposes the former
driver_feed net as IB2 (M2.S and M5.G); the amplifier's private VB1 remains.
The next owner-directed variant removes only the amplifier input resistor RRF,
exposes its former net1007 as an explicit `ibias` pin and feeds that pin from
a new shared mirror network, initially retaining all amplifier MOS and RR0. A new
root IREF port expects an external current sink: a diode-connected PMOS feeds
PMOS copies sourcing IB2 and the amplifier, plus an NMOS reference/output pair
sinking IB1. IB1 and IB2 become internal root nets. The six added MOS devices
retain independent symbolic W/L; current levels and ratios are not selected.

The owner then removes the positive-feedback path's RR0_L18 and PMOS MM2_L16.
That 35-device revision recovers the internal qualification chain but retains
MM1_L15 as an unused output. The owner next bypasses the two intermediate
mirror stages: removes MM0_L14, MM10_L11, MM0_L13, MM1_L12 and unused MM1_L15,
and connects opamp ibias directly to MM2_L10.D/G and tail MM4_L5.G. Root ports
and the shared bias generator are unchanged; obsolete net10 and private VB1
disappear. Independent native hierarchy, amplifier, bias and flat exports match
the current 30-device/110-terminal template and exact five-device/net-binding
delta. The ten-device opamp retains its current-input interface. Earlier
revisions are preserved; mirror branches retain continuous native gate wires.
The unchanged algorithm now returns five bias records: three direct shared
PMOS outputs, plus the IB1 and opamp-tail mirrors propagated at depth one.
Immediate parents and whole-group output exclusion are checked. Updating this
case alone leaves the active seven-case selection at 26 records, three
propagated. The other six analyses retain their earlier execution evidence;
they were not rerun. Previous cascade current ratios are not transferred to
the simplified path as an electrical equivalence claim.
These observations concern wiring, provenance and bounded recognition. The
amplifier internals come from the separate source sidecar, without an internal
Cadence view; undrawn body contacts retain their source bindings. Actual
process models and 55 size/passive-value bindings remain missing and explicitly
required. Current targets, compliance and startup remain unverified. No
electrical simulation or functional qualification is claimed.

A bounded hierarchy comparison of the earlier 37-device variant reproduces the
same four bias pairs in the six-device bias definition and the expanded whole
circuit. Root-only analysis cannot descend into XBIAS. Definition-local and
whole-circuit analysis recover the same structural mirror pairs, but two opamp
mirrors become candidates when caller gate loads are visible. The internal
MM0_L14 reference group is rejected because its attached region reaches the
MM1_L15 output through MM2_L16.G; this prevents the seeded promotion path to
later internal opamp mirrors even in the expanded view. This exposes a limit
of the output-independence/propagation mechanism, separate from hierarchy
representation. The current engine indexes one Circuit; source hierarchy is
preserved alongside its derived expanded analysis view. No new hierarchy
traversal or feedback-generator recognition contract is adopted by this probe.

Owner direction, 2026-10-18: recognition is an explicit pipeline of named passes,
with canonical connectivity as stable input and overlapping findings as its
derived representation. The executable schedule now replaces hidden resolver
sequences inside the three composition runners. Each pass declares its phase,
prerequisites, add/rewrite effect and any taxonomy-completion boundary. Local
algorithm fixed points remain local; pass position is distinct from hierarchy
level. Algorithm 2's mutually dependent core remains together, while later
supported-stage, signal and output/context relations have individual passes.

`run_decomposition` returns immutable pass changes and intermediate finding
snapshots; `decompose` preserves its tuple interface using the same manager.
Pruning retains removed evidence in the history. Completed taxonomy membership
cannot be changed by later passes, except for property enrichment. Stop points
produce explicitly partial evidence. Fresh analyses save `recognition_runs`;
older or bare supplied snapshots acquire no invented history. History replay
checks final-tag consistency, not authenticity or electrical correctness.
The pipeline refactor retained the prior recognizer order and predicates, with
owner-run regression checks authored; syntax and catalog checks alone do not
establish behavioral equivalence. The propagation extension adopted below is
a separate qualification change. Prototype maturity is unchanged. Details are maintained
in [the pipeline guide](docs/pipeline.md).

Owner adoption now adds `mirror_bias_propagation` after direct qualification
and before level-2 completion. An already qualified bias output must equal a
missing mirror's reference input. The shared whole-region validator may inherit
specific external diode ports from those parents, while continuing through
their complete circuitry and excluding every downstream group output. Neither
an upstream output nor an inherited port becomes a new cut point. Other signal
ports, unsupported interfaces and floating controls retain their vetoes.
Supply nodes are not propagation edges. This extends qualification without
changing structural mirror/stage predicates or the capless scope exclusion.

The pass uses a finite seeded closure in waves, retaining existing direct
records and adding at most one qualification per missing structural witness.
Propagated records retain immediate parent and originating direct-bias IDs,
depth, external-port nets and external-drive uncertainty. Parents reflect the
proof available at qualification, not an exhaustive dependency graph; unseeded
cycles cannot establish their own origin. The motivating externally supplied
cascade gap follows from the former own-diode-port-only exception. The authored
unit controls remain reserved for the owner's execution.

The owner's subsequent request authorized a narrow rerun over the same 16
preserved LDOs and refreshed native schematic annotations. All 16 execute:
the 25 direct bias records remain unchanged, and propagation adds three records
(TT OTA, AnalogToBi 2335 and 2434), for 28 records in seven cases. All 140
structural mirror relationships and other tags are unchanged against execution
with propagation disabled. An independent raw-incidence audit checks complete
closure, group-output exclusion and parent/external-port provenance for the
28 records. Seven complete native captures retain 199 devices/715 terminals;
raw-source/native-export and annotation-membership checks pass. These establish
bounded execution and structural coverage, not electrical or human functional
acceptance. In TT, the newly qualified output also touches the pass-gate node:
branch bias provenance must not label that whole node signal-free or fixed.
Historical results and images remain intact; no designer-effort benefit is measured.

Owner review, 2026-10-18, names Algorithm 1's former `current_bias` kind
`current_mirror_branch` and its former `current_mirror` kind
`current_mirror_block`; the connectivity extension becomes
`current_mirror_block_candidate`. These structural predicates do not identify
exclusive bias or signal roles. Roles/counts and live consumers use the new
spellings; frozen analyses keep their recorded evidence and are not migrated.

Direct `current_mirror_bias` qualification uses a reference-origin convention:
an actual diode-input cell port, or a complete current-polarization region
connected outside itself only to declared supplies and MOS bias-gate consumers.
The owner explicitly accepts the port alternative with external drive unknown.
Terminal closure retains feeding resistors, capacitors and body/well contacts;
another non-supply port, unsupported interface or undriven internal gate prevents
isolation. Witness kind, included polarization devices, bias exports and supply
contacts remain inspectable. This topology convention does not prove fixed
current, absence of every signal dependence, startup or operation. Stage
recognition continues to use the structural kinds rather than silently acquiring
this new qualification. The implementation and owner-run behavioral controls
are described in [the mirror guide](docs/current-mirror-bias.md); agent checks
were initially limited to syntax and dependency-catalog consistency.

The owner's output-independence refinement additionally requires the entire
input-side region to avoid every current-output node and output-branch device
of the same reference group. Groups collect all strict and connectivity-only
outputs sharing the ordered reference, its input net and common source, before
qualification; a sibling output cannot be omitted because it failed first.
Supplies and gate-only fanout retain their existing cut-point roles. Accepted
records expose group outputs/witnesses; rejected traversal prefixes identify the
first reached output. Self-feedback reference generators can fail this chosen
condition without being incorrect circuits. Structural mirror and stage rules
and the capless scope exclusion remain unchanged.

Reviewing the complete capless schematic against the existing predicates exposes
a coverage limitation: branch recognition permits unequal sources, whereas
mirror-block recognition requires equal source nets and does not follow source
degeneration through resistors. A branch without a block is therefore possible.
Owner clarification, 2026-10-18: the capless biasing technique is outside the
rule's scope. Its non-match is acceptable and does not make the rule incorrect;
out-of-scope implementations are not completeness requirements. Extending that
scope is optional future work, not a required correction. Missing bias
classification must not be interpreted as evidence of a signal role. Prototype
maturity is unchanged.

The owner's subsequent LDO applicability question prompted a narrow recognition
probe over the 16 preserved selected circuits, without pytest, the OTA verifier
or simulation. All execute; 29 pairwise bias-mirror records occur in eight cases.
Independent literal-incidence inspection confirms their emitted gate-only/port
boundaries, not their functional accuracy. The NMOS-pass case selects its
external-reference mirror and rejects signal-fed references. Direct tracing
recovers the capless beta-multiplier's eight-device isolated region, but the
upstream mirror predicate supplies no corresponding bias block. In the buffered
reference case, closure also absorbs a 16-device reference-amplifier subsystem
behind its active-load mirror. This exposed the distinction between a
current-polarization branch and an entire internally referenced signal loop.
The subsequently adopted output-independence condition rejects that internal
mirror and three self-feedback reference records: the repeated 16-case probe
retains 25 pairwise records in seven cases. Seven targeted topology probes pass;
an independent literal-incidence audit confirms exclusion of every group output
for all retained regions and actual output overlap in the four removed regions.
The structural mirror pairs are unchanged. These observations support the new
boundary on the inspected inputs, not whole-corpus accuracy, fixed-current or
exclusive signal/bias claims.

- Python API: `netlist_decomposition`, including `decompose` and
  `suppress_false_stacks`, plus `measurement_candidates` returning immutable,
  serializable measurement options with structural evidence and missing context.
- Input contract: `Circuit` and `Device` objects from the separately packaged
  `spice-canonical` unit.
- Output contract: immutable functional tags and dependency metadata.
- Agent assistance: the generic `circuit-understanding` skill relates supplied
  connectivity and optional findings to compact, traceable interpretations.
  It preserves candidate uncertainty and distinguishes parallel branches from
  serial gain sections; it establishes neither simulation results nor an
  electrically qualified circuit model. Source-owned skill text is separate
  from private benchmark inputs, outcome expectations and judge evidence.

- Logic contract: exact cell/pin/function/power contracts or exhaustive bounded
  static-CMOS switch reasoning, immutable recognition results and partial or
  complete combinational Verilog with name maps, provenance and explicit
  unresolved boundaries. A definition fingerprint alone cannot verify a
  supplied function; the represented cell's table is rederived and compared.
- Explanation contract: `explain_pair` and `explain_recognition` reuse actual
  predicates and emitted witnesses for input-to-stage promotion, including
  exact constituent pairings in compound transconductances. Their `*_from_tags`
  variants consume existing evidence without repeating recognition.
- Analysis contract: an optional immutable `CircuitAnalysis` holds canonical
  snapshots, tags, explanations, measurement options, scoped logic/control
  views, source evidence and explicit hierarchy correspondence. Saved queries
  do not parse or rerun recognition. Supplied bare snapshots are explicitly
  trusted producer evidence, with reference/digest validation rather than an
  assertion that arbitrary supplied tags were independently rederived.
- Control contract: reviewed library profiles reverify represented definitions;
  bound driver queries preserve transitive function, authority and physical
  binary prerequisites. Conditional CMOS clamp paths require channel-model and
  local supply evidence, preserve competing attachments, and establish neither
  forced node voltage nor shutdown.
- Maintainer operations: deterministic dependency-table generation and an
  optional real-workspace OTA check; source-traceable corpus experiments and
  partial annotation checks under local, ignored `evaluation/`. Owner direction,
  2026-10-06: its downloads, reports, manifests and results stay outside Git
  history and distribution. Public guides retain maintained interpretations
  and limitations; they do not ship or link readers to those local artifacts.
- Technology contract: optional data-only TOML binds exact opaque family/variant
  interfaces without inspecting definitions. Literal and functional views remain
  linked by immutable occurrence bindings; original region contacts are retained
  outside conduction. Family, polarity, channel and voltage authority are distinct.
- State contract: exact reviewed library interfaces and event/reset semantics can
  yield partial sequential HDL. Bounded binary transitions are compared with
  pinned upstream HDL; unknown controls, initialization and omitted circuitry
  remain explicit. General transistor recurrence does not imply a state model.

Input-only agent use reveals that a complete evidence artifact and an effective
reasoning input serve different needs. Small typed connectivity packets can
support useful interpretations without all candidate and measurement records;
larger records do not prevent a model from confusing unresolved electrical
qualification with an absent physical feedback return. Current-source terminal
direction also remains distinct from the generic role of a bias "feed".
These are observations from bounded local trials, motivating compact projections
and stricter mechanism-specific evaluation; they do not change the lossless
annotation contract or establish scaling to larger circuits.

A controlled 24/25-MOS pilot preserves the same source and parameter context
across four inputs. Source-reviewed compact relations improve mechanism coverage;
the current automatic selection does not show that improvement consistently, and
raw findings increase cost without yielding complete answers. Even reviewed
relations leave subjects making terminal, polarity and intermediate-current
errors. This distinguishes recognition/selection fidelity from a consumer's
ability to use correct evidence. Typed terminal-role witnesses and conditional
cause-and-effect chains are possible next projections; byte reduction alone does
not address these observed failures. The two development circuits, three repeats
and one model judge do not establish general benefit or linear output scaling.
Consumer comparisons prioritize demonstrated circuit understanding: a normalized
mechanism score is shown with major errors and complete-task acceptance beside
it. Cost and input/output size are secondary measures; compactness does not
compensate for missing or incorrect circuit relationships.
The required depth remains a reviewable task choice: a causal functional
explanation and complete explicit terminal coverage need different deliverable
detail. Historical scores record one rubric; they do not settle that choice.
Owner direction, 2026-10-07: understanding also includes how to use a circuit
through its declared subcircuit interface. Consumer testcases must expose an
ordered pinout and available surrounding constraints; reference explanations
cover supply and bias connections, input conditions, output loading and feedback
polarity, with unavailable electrical limits explicit. The current two cases
already have this boundary, but the completed mechanism rubric did not assess
external use systematically. Future scoring must include it without treating
historical scores as evidence of that capability. This adds a consumer-evaluation
requirement, not simulator qualification or a new canonical parsing responsibility.

The LDO consumer-evaluation extension (owner direction, 2026-10-09) registers
the local research collection while selecting source-reviewed subcircuit
boundaries separately from catalog cards and derivative sizing rows. The
preparer now supports variable case/checklist sizes and separate operation/use
dimensions. Literal terminal witnesses are checked before recognition; full
source parameters and hierarchy accompany every comparison arm. Incomplete
followers and externally opened loops test whether a consumer identifies missing
closure instead of inferring regulation from a label. Reviewed summaries and
initial scoring gates are model-authored research expectations, not human
engineering acceptance or simulated behavior. Matrix preparation is distinct
from measured model trials. This extends local consumer evaluation without
changing recognition contracts or prototype maturity.

The subsequent LDO expansion separates corpus-wide feature discovery, case
selection and expectation authoring. Source labels, checked connectivity,
schematic corroboration and unavailable evidence have different authority.
Schematics can expose a stale or incomplete deck; they cannot silently supply
mandatory facts absent from a text-only subject's shared input. A narrow local
evaluation transcription now makes the paper dataset's repeated device names
and missing subcircuit declaration inspectable through physical-line identities
and an explicit port-file boundary. Reviewed native definition closures similarly
retain their raw source alongside their selected ranges and model contracts.
Absent electrical values stay absent. These research adapters precede canonical
extraction and do not add raw parsing or simulator editing to the recognition
library's responsibilities.
Visual/source review also reveals a stronger limitation than missing sizing:
substituting amplifier payloads can merge their internal nets with an outer
regulator's nodes, while its block diagram still depicts an isolated amplifier.
A useful understanding evaluation must therefore reward identifying the actual
joins and the resulting uncertainty, rather than recognizing an intended
architecture and silently repairing its source. This is an observed corpus
defect and consumer requirement, not evidence that a recognizer should recover
the unpublished intended circuit.

Human review of the understanding evaluations now composes frozen source
netlists, available schematic assets, model-authored expectations and individual
Luna strategy/repeat outputs in a separate local report. Historical scores keep
their original rubric, and native isolation evidence remains distinct from
semantic correctness. Review exposed an inventory mistake: retained Analog-DB
schematics had been omitted from the frozen feature matrix. A supplementary
asset inventory corrects the human reading surface without claiming that the
earlier expectation author saw those visuals or changing the frozen experiment.
This reinforces a commitment to versioned, challengeable expectations rather
than treating an authored reference answer as established electrical truth.
Human use also exposed the inadequacy of wire/placement previews for schematic
review: missing symbol geometry prevents reading device roles. The reading
surface now uses native Xschem renders with explicitly resolved, hashed symbol
dependencies; authoring-time preview evidence remains separately frozen.

Owner correction, 2026-10-07: top-level `.PARAM` assignments in the inspected
source fixtures are operative bindings used by instance parameters, not merely
subcircuit formal defaults. Omitting them from a reading packet loses supplied
sizing, multiplicity, bias and passive/source values. The topology-focused trials
permitted that loss and do not establish an equivalent-information optimization
or complete understanding of the sized circuit. A compact consumer must preserve
those bindings and their scope, or traceable resolved values; their absence in a
saved canonical scope is a handoff gap to expose rather than numerical ignorance
to attribute to the source. Canonical now carries ordered `.PARAM` assignments
in each declaring scope and groups file-scope assignments into one root table.
This unit preserves that optional field in saved profiles; parameter-free circuit
digests remain compatible with older saved analyses. A selected definition cannot
recover enclosing globals from its own `Circuit`: consumers need the netlist
context, and old snapshots without declarations cannot reconstruct them. No
parameter resolver is adopted here.

A review of the input-only trials exposes three distinct questions: whether
recognition is faithful, whether its consumer projection preserves and selects
useful information, and whether the downstream task can use that information.
The present compact JSONL projection flattens overlapping levels; a level cutoff
is not a functional-importance contract. The paper-scoped residual `circuit_bias`
can coexist with an extended candidate's load ownership, so unqualified export
can suggest contradictory roles. This is an observed handoff ambiguity, not a
revision of paper recognition. A possible next consumer view would compose
blocks, interfaces and relations while retaining projection scope, witnesses
and conditional operating assumptions. Small near-ceiling prose tasks and
aggregate acceptance do not establish the usefulness or futility of that view;
source-complete fixed-carrier comparisons remain needed.

Tag predicates describe structures, not exclusive application classes. A
comparator can contain an ordinary differential amplifier; intended use and
operating conditions are separate evidence. The shared-source
`cross_coupled_pair` extension describes reciprocal gate/drain connectivity
without asserting regeneration. Differential pairs and their weaker candidates
exclude cross gate/drain connections; the full pair still requires recognized
tail current bias. All three pair projections share one valid input-geometry
predicate, including complete unambiguous normal MOS terminals and a common
source outside declared supply rails. Bulk equality is not required; undeclared
names alone establish no rail identity. A candidate permits missing current-feed
proof, not contradictory connectivity. Incorrect candidates and incorrect
stronger tags are both defects. Correctness and useful relation coverage are
joint maintenance responsibilities (user direction, 2026-10-04); passing a
fixed corpus does not establish completeness. Known omissions must remain
visible and motivate extensions with positive and counterexample evidence.

Current-feed discovery is this unit's responsibility: callers should not have
to annotate external bias roles manually (user direction, 2026-10-04).
`tail_current_path` automatically relates source-coupled normal input geometry
to MOS-stack paths, ideal current sources and declared boundary terminals. It
separates gate controls from current-carrying connections and records whether a
control is a declared port and whether it has any non-gate connection. An
undeclared, gate-only net is evidence of missing local drive, not proof of an
internal origin or of steady bias. Paths with distinct return endpoints remain
visible even when their device sets overlap.

`differential_input` makes this automatically supported input geometry explicit.
The broader input view reuses the paper view's cascode, transconductance and load
matchers to compose `amplification_stage_candidate` with its current paths and
unresolved operation. It does not invent a bias device at a boundary terminal.
Two disjoint same-polarity input units sharing both input nets can now compose
separate candidates when their supported common-source interfaces differ. This
explicit parallel-input relation relaxes Eq. 20 only for the candidate view;
it does not assert electrical independence or fixed bias.
The two views preserve the distinction between recognized Algorithm 1 bias
and automatically discovered current-feed geometry. Candidate stages do not
enter the paper's stage numbering, circuit-bias exclusion or capacitor rules.
Input devices are excluded from another input unit's load and false inverter
stacks; serial paper stages cannot reuse their driver or ancestor devices.

Later-stage candidates now describe direct signal stacks and paths through a
simple mirror. Feed stacks may be covered by separate contiguous bias or mirror
output-branch evidence; each witness retains its kind and tag reference. A path
starts from differential-stage evidence and must admit a route with disjoint
devices and no secondary control directly driven by an upstream stage output.
Existing formal stages receive that same route check. These checks establish
neither independent fixed bias nor useful gain; indirect signal-derived feed
controls and branched current paths remain possible.

`stage_signal_connection` records local producer/consumer net attachments.
One candidate describes local hardware regardless of how many routes reach it.
Multiple parents and feedback remain visible. Local edges do not establish a
globally valid serial ordering: combining them requires renewed path checks.
This separates discoverable structure from any later choice of a stage-count
convention, and avoids duplicating a physical candidate for each upstream proof.

Passive relations preserve represented boundaries. `series_rc` requires one
primitive resistor and capacitor with an isolated junction that is neither a
declared port nor a rail. `resistive_divider_candidate` exposes a two-resistor
path from a nonrail input through a nonrail tap to a declared vss return. Tap
loading and port scope remain explicit; additional resistor branches exclude
this bounded form. Values, divider ratio and hidden passive wrappers are not
interpreted.

Literal resistor-to-rail facts now compose complete per-output resistor or
mixed MOS/resistor loads with automatically supported input units. These
candidate stages retain per-output load witnesses and current paths; their
electrical operation stays unresolved. Separate resistor attachments survive
beside formal and candidate stages without changing ownership. Source-resistor
coupled inputs retain distinct source nodes and independent branch feeds;
they are not ordinary shared-source differential pairs.

Current-transfer relations retain each resistor-coupled input drain's exact
attachment to an upper pair's source interface. Complete two-branch composition
requires separate device-disjoint feed witnesses; partial branches and rail
resistor attachments remain useful without it. These relations own no
amplification stage and establish no multiplication or fixed-bias behavior.

Neutral extensions expose source-output local feedback, two-resistor combining
subnetworks, complementary parallel MOS channels, attached capacitors and
rail-fed CMOS signal cycles. Rail-valued inputs, common switch controls and
extra loading remain visible without asserting useful operation. Cycles use
distinct signal nets and disjoint signal cores with compatible feed witnesses;
no startup or frequency follows. Capacitor-mediated stage connections stay
separate from direct-wire stage routes. These relations deliberately preserve
useful topology before a stronger application interpretation is available.

Logic recognition adds a declared abstraction boundary to the former
structure-only scope (user authorization, 2026-10-04). Known cells require an
exact explicit interface/function contract with provenance; transistor-level
recognition proves complementary pull-up/pull-down truth tables under binary
ideal-switch assumptions. MOS channel endpoints are undirected in this digital
abstraction, as real library cells use either canonical d/s orientation; analog
rules retain their oriented terminal contracts. Recognized local functions
within cycles or with uncertain output loads remain inspectable but cannot
enter combinational HDL. Safe islands expose omitted upstream logic or analog
drivers as boundary inputs. The result cannot claim a whole-circuit equivalent
when devices, output attachments or dependencies remain unresolved.

`driven_rail_mos` is a neutral connection between a stage output and a distinct
PMOS with source on vdd, or NMOS with drain on vdd. Pass-device and
`regulator_loop_candidate` interpretations additionally require literal direct
feedback or a recognized two-resistor path to one differential-stage input.
The complete amplifier route is checked again for signal bindings, device
reuse and secondary controls, reserving the proposed pass and feedback devices.
The other input is a comparison input, not an inferred reference generator.
The feedback sign, application, regulation and operating conditions remain
unresolved.

A direct loop return must have drain/source incidence in its amplifier route;
a divided return comes from the lower resistor. Tags retain that provenance
and the divider's tap loading/scope. Direct primitive output-to-return
capacitors, resistors and current sources are context attachments, outside the
owned loop members, without an assertion of load intent. An isolated series RC
path between stage outputs with a validated connecting route can additionally
be a `compensation_network_candidate`; this does not establish cancellation or
stability, or change the paper's capacitor tags.

`current_mirror_block_candidate` exposes mirror connectivity excluded by the output
gate-fanout restriction in strict bias recognition. Complete reference control
of output-branch gates remains required; dropping it admits false tail-plus-input
mirrors. The extension keeps strict bias interpretation separate from this
geometry. Its maximal-member projection and all source assumptions are explicit.

Measurement options are an interpretation surface, not simulation instructions.
They preserve originating tag kinds, evidence IDs and every bound net, including
ambiguous outputs and automatic controls, alongside the values and operating
conditions still required. They do not infer exclusive circuit purpose or
choose engineering acceptance limits.

Post-recognition context preserves stage identity while exposing member MOS
gate nets outside declared signal inputs. `stage_control_context` includes
diode/internal-output connections, literal neighboring devices and port/rail
scope; "control" does not imply an independent bias or an enable. A
`control_rail_connection` records a complete MOS channel between such a net and
a declared rail, including terminal orientation and its gate. It establishes
neither conduction nor shutdown or digital function. These observations do not
feed back into stage discovery or route validity.

`unresolved_device_context` preserves unsupported cells and unresolved
primitives. Explicitly supported MOS wrappers are not treated as unresolved.
Only represented shared nonrail incidence associates a boundary with a stage;
empty interfaces remain unlocated circuit evidence. Measurement options carry
immutable context tags separately from their originating evidence and bindings.
Stage options receive associated context, regulator options collect it from
their recorded amplifier route, and unlocated circuit uncertainty accompanies
every option without becoming local ownership. Recognizing context alone cannot
create a measurement option.
An adequately bound `regulator_loop_candidate` can yield load regulation, line
regulation, dropout voltage, load-step response and loop-response options. A
neutral rail MOS or open amplifier supplies no such option. Intended regulator
use, bias/reference behavior, loads, sweep criteria and a reviewed loop-injection
method remain unresolved; no executable bench or automatic loop cut is produced.

The distribution metadata explicitly requires `spice-canonical`; no shared
root source path supplies that dependency.

## Evidence and possible evolution

The first 2026-10-04 survey (local record: `evaluation/REPORT-2026-10-04.md`) analyzed 112 public
circuit entries, including comparator, oscillator, switched-capacitor and LDO
contexts. Its partial source annotations and ACST comparisons support specific
recognition claims, not whole-circuit classification or held-out accuracy.
Hierarchy preparation reuses canonical's public occurrence expansion and retains
opaque boundaries; the runtime input contract remains one `Circuit`.

The separately counted Analog-DB catalog experiment (local record: `evaluation/analog-db-2026-10-05/README.md`)
completes 168 process bindings of 71 entries with unchanged runtime rules,
untruncated extraction, tag-renaming invariance and saved-analysis equality.
Its first-use result distinguished successful preparation from useful
interpretation: behavioral sources and undeclared HBT interfaces were limited;
Song DACFC pairs/mirrors lacked stage composition, and three entries exposed AC
query bounds. The scoped follow-up (local record: `evaluation/analog-db-gap-fixes-2026-10-05/README.md`),
verified 2026-10-06, retains that historical evidence and addresses independently
fed parallel inputs, native E/G interfaces and visible query limits. All 168
bindings preserve previous tag semantics and measurement options; entries with
options rise from 55 to 60. The 131-entry development comparison also preserves
its prior evidence. These are repeated development results, not accuracy estimates.
HBT support is deferred by user direction, 2026-10-05. Exact model-family typing
still supplies neither an ideal switching contract nor clock-phase applicability.
Prototype maturity and the literal-input/electrical-evidence boundaries remain.

The LDO examples expose a limitation of requiring every bias to have an
internally recognized generator: a valid DUT boundary may supply its bias
externally. Automatic tail-path recognition now exposes that connection without
requiring a manual bias declaration or expanding the entire fixture. The
composition continuation (local record: `evaluation/COMPOSITION-2026-10-04.md`) now analyzes
116 development entries, including a directly current-fed boundary input,
bandgap context and charge pump, with two additional cases reserved. It exposes
conditional stage/measurement options and accounts for the 68 previously missing
LOADBench mirror sets without broadening strict bias claims. Nine former later
stages reused upstream devices and are removed. These are corrected structural
interpretations, not a target stage count derived from filenames.

The signal-path continuation (local record: `evaluation/SIGNAL-PATHS-2026-10-04.md`) adds 18
mirror-mediated and 41 direct local candidates across the same 116 development
entries without changing paper-rule tags. It covers the audited segmented and
diode feeds. The subsequent
output-relations continuation (local record: `evaluation/OUTPUT-RELATIONS-2026-10-04.md`)
implements the bounded passive, feedback/pass-device and measurement contracts
above. All 118 development entries analyze and pass renaming checks, including
two new fixtures whose partial expectations preceded recognition. Three loop
candidates expose analog-pmic direct feedback, a Mabrains primitive divider and
the RL parent fixture's directly connected occurrence. The open RL export and
the parent's source-separated probe branch do not acquire a loop. The RL fixture
reuses the existing core, so these additions are not independent topology
accuracy evidence. The two reserved Infineon definitions were subsequently
evaluated on frozen rules (local record: `evaluation/reserve-review-2026-10-04.md`) and marked
spent. Their original 48/62 partial checks remain recorded: all fourteen failures
were opaque-category expectations for correctly retained unlocated unresolved
primitives. They also exposed resistor-loaded stage gaps and excessive weak
rail-shared pair candidates, without promotion to supported input structures.
The rail-candidate correction (local record: `evaluation/RAIL-CANDIDATES-2026-10-04.md`)
removes 2,094 such candidates across 104 of the 120 cases by using supply
identity already available at candidate generation. All other tag kinds and
complete measurement records remain unchanged; nonrail external tails remain
eligible. This corrects a legacy candidate defect, not the paper's Eq. 13 rule.
The later pair-contract audit (local record: `evaluation/PAIR-CONTRACT-2026-10-04.md`)
consolidates geometry across evidence levels. It removes 16 diode-input
candidates in eight surveyed cases, closes an authored strict-rule rail bypass,
and retains valid unequal-body inputs. The
[maintained work plan](docs/rule-quality.md) records the adopted parallel
resistor, feedback/switching, explanation and logic/HDL work.
The context continuation (local record: `evaluation/CONTROL-CONTEXT-2026-10-04.md`) addresses
missing control/boundary evidence in measurement choices. The later iteration
adds bounded transitive Boolean driver queries; complex mirrors, broader passive
networks and executable benches remain open.

Detecting shutdown MOS gate clamps and identifying digital controls from known
logic-library provenance began as a user-suggested possibility. The later
explicit request adopts logic recognition and combinational HDL. The current
iteration additionally adopts conditional oriented clamp-path queries under
proved driver and channel-model assumptions. They retain opposing attachments
and unresolved analog behavior; whole-block shutdown remains unproved.

The parallel continuation (local record: `evaluation/PARALLEL-2026-10-04.md`) brings all
selected source families and four pinned SkyWater standard cells into the
survey. Its source expectations preceded recognition. Native agent review and
standalone counterexamples exposed and corrected integration issues, including
compound-stage explanation attribution and canonical positional library pins.
Passing source/HDL comparisons establishes the recorded structural and binary
claims; it does not establish universal recognition accuracy or electrical
equivalence. Development state remains `prototype`.

The [2026-10-05 research map](docs/research-roadmap.md) makes an observed
distinction explicit: useful coverage is question-specific. One circuit can
support current-path discovery while lacking evidence for a Boolean driver or
a behavioral model. Missing relations, missing interfaces or supply/well facts,
and behavior outside the chosen abstraction need different remedies. The
proposed parallel iterations compare these remedies on available circuits.
The subsequent parallel implementation (local record: `evaluation/ITERATIONS-2026-10-05.md`)
adopts an optional analysis consumer that preserves flattened analog and scoped
library evidence, with explicit correspondence rather than joins inferred from
names. It keeps the `Circuit`/tags boundary. Typed paths distinguish wires,
capacitors, resistive combining, current interfaces and conditionally conducting
switches. A path is a bounded topology query, not a newly qualified global stage
order or an electrical transfer model.

The user-added BCD exploration exposes a further distinction: channel supplies,
body/well connections and floating references are not interchangeable. Library
contracts and gate results now preserve derived channel-supply roles separately
from their full power/body interfaces. Domain joins require one supported local
channel pair; a direct connection across distinct or unproved pairs cannot
silently propagate a Boolean value. Local functions remain visible. Verified
definitions rederive channel roles, so supplied metadata cannot conceal a
crossing. The [exploration](docs/bcd-exploration.md) retains three public
high-voltage CMOS level-shifter witnesses separately from BCD device-model
availability. The domain/output continuation (local record: `evaluation/DOMAIN-ITERATION-2026-10-05.md`)
adopts automatic local reference evidence: exact common-drain source pairs and
bounded oriented channel paths, reviewed library power ports and independent
numeric voltage-source constraints. These are distinct predicates. Internal
bias roots can satisfy the topology predicate, so topology alone cannot define
a powered domain or silently enlarge the graph's declared rails. Exact numeric
constraints can relate floating references without grounding them; symbolic
sources and contradictory components remain unresolved.

Technology profiles retain oriented channel, body, isolation and thermal roles
with exact interface/model authority. Canonical polarity alone grants no ideal
channel behavior; DMOS is not authorized as bidirectional CMOS. Analysis saves
these observations by default. Supplied power snapshots retain the same trusted
producer boundary as other supplied analyses. A real VDMOS source exposed a
terminal/model parsing defect; the correction is adopted in canonical and the
containing ontology, rather than patched through decomposition's type mapping.

The [body/well interface refinement](docs/body-well-interfaces.md) adopts the
user's 2026-10-05 convention: B, PW and NW are independent optional roles, and
an absent B automatically means effective B=S. An explicit body wins; a
malformed exposed body is not absence. A shared named-MOS resolver and exact
technology profiles preserve effective body with its provenance beside physical
terminal incidence. Power, recurrence, analog output, Boolean and clamp
consumers now agree on this convention. Existing D/G/S-only predicates retain
their structural scope; no canonical pin or hidden wire is inserted. This
experience distinguishes a chosen interface convention from inferred electrical
authority: the source tie alone grants neither powered operation nor channel
capability. Exposed PW/NW remain separate; local Boolean channel tables can be
retained while unproved well domains block HDL and qualified clamp use. A
registry shared by exact opaque interfaces is now adopted in the subsequent
pipeline expansion below. Maturity is unchanged.

Useful composition also need not wait for an electrical model. The default
pipeline now retains exact source-output feedback/feed and distinct output-gate
driver incidence, including an internal subnetwork rather than only an isolated
buffer. Optional recurrence queries expose disjoint branches, independent
control functions, local reference facts and competing attachments. Conditional
control effects project qualified clamp/switch evidence onto existing analog
interfaces. None establishes output gain, stable state, voltage translation,
timing or whole-block shutdown. The new source studies reinforce that useful
coverage is question-specific, and that malformed evidence is a defect even at
weaker authority. General transistor-derived level-transfer/state models and an actual mixed
DMOS/CMOS electrical case remain open; maturity remains `prototype`.

The [ten-concept expansion](docs/pipeline-next-concepts.md) adopts the user's
TOML interface decision and recognizes exact known library cells before analog
passes. Masking retains occurrence/port boundaries; unknown cells remain opaque.
The functional projection allows resistor/capacitor wrappers to recover existing
passive relations while preserving substrate contacts in literal evidence.
Every wrapped family may declare separate PW/NW/substrate contacts. Omission
from conduction is not deletion from domain evidence. Native family authority
cannot be contradicted by a catalog entry, and catalog channel permission is
scoped to a resolved occurrence and complete variant.

Automatic bias networks now separate gate consumers, reference groups, current
input boundaries, signal-derived dependencies and cycles. Resistor and capacitor
coupling retain different kinds. Coupled gate/source references and bounded
multi-reference controlled stacks expose useful geometry without assigning
unproved mirror variants or fixed ratios. Cascoded complementary source-output
branches and their RC gate feeds recover the confirmed buffer omission.

Directed stage graphs add another consumer of existing interfaces. SCCs delimit
search regions; cycles require compatible active-core ownership, disjoint
coupling witnesses and consistent guards. Shared current-feed support may remain.
An internal mirror/output control must not invent a loop around its whole stage.
DC and AC projections distinguish capacitors and independent source excitation.
The power-evidence interpreter now reads exact numeric DC/AC clauses retained
by canonical; symbolic and transient clauses remain unresolved. The RL probe
experience justified extending this existing evidence boundary instead of
duplicating source interpretation inside a graph query. No canonical net merges.

An inspected LDO exposes incomplete reuse of those constraints: its zero-DC
probe is traversed by the directed graph but blocks the literal divider-to-output
join in regulator composition. A separate DC diagnostic identifying the probe's
endpoints recovers the regulator candidate and its measurement options. Shared,
mode-specific connection witnesses are a possible remedy; probe identity and
injection context must survive. This is a consumer-boundary research question,
not an adopted source rewrite or a new recognition contract.

Native voltage-controlled sources now supply a neutral transfer relation with
their exact control/output pairs, output quantity and literal gain. A known
numeric zero coefficient is excluded; symbolic coefficients remain conditional
and unevaluated. These relations support source-response starting points and
nonrail graph projection without claiming transistor gain, bandwidth, extra
expression dependencies or sampled state. Arbitrary behavioral expressions and
opaque model interfaces remain outside this bounded contract.

The full Analog-DB experience also separates two query budgets: eight passive
hops and 256 cycles now enumerate every represented query in that survey,
including 200 distinct AC loop witnesses in one entry. Limits remain configurable
and explicit. Inspector status distinguishes bounded partial enumeration from
completion over projected interfaces; neither claims whole-circuit completeness.

The amp_030 reading view (local record: `evaluation/analog-db-gap-fixes-2026-10-05/amp_030-readable/README.md`)
makes this distinction concrete: three local MOS gain stages occupy two serial
levels; symmetry groups the output pair into one differential second stage.
Six AC cycle records describe two Miller routes under alternative
interfaces. The native servo is represented, but symbolic source offsets still
block its closed-loop interpretation. A source-traceable reading copy can resolve
literal defaults without silently binding the saved analysis. Reusable parameter
context is a possible next remedy; no such authority or resolver is adopted here.

Owner review (2026-10-06) asks that physical stages ultimately be understood
through short-circuit transconductance, keeping folding/cascode current paths
within one gain section. In the inspected Miller composite, the first section's
drain voltages drive separate supply-source output devices' gates, supporting
two serial sections rather than a folded-cascode interpretation. Three emitted
tags describe one input stage and two output stages. Owner clarification keeps
these local stages distinct while allowing symmetry-based differential grouping;
stage counts must state their grouping and serial depth. This is
structural evidence only; numerical transconductance at a reviewed operating
point/output clamp has not been measured or adopted as an engine contract.
An overall transconductance also exists for a multistage amplifier; nonzero
`gm` alone cannot choose boundaries. Signal ports and current-routing versus
internal-voltage-drive evidence must accompany that proposed electrical test.

Switch modes combine explicit binary query conditions, qualified saved drivers
and permitted channel models. They preserve uncertain regions, parallel feeds,
overlap witnesses and capacitor endpoints; they do not solve charge or timing.
Newly derived analysis logic retains its bound control view automatically,
avoiding a second user binding step. Bare supplied results retain their trusted
snapshot boundary. Relative-voltage checks likewise consume independent source
constraints and declared terminal limits, including floating offsets and original
region contacts; satisfied static limits do not imply complete device operation.
This iteration reinforces a central architectural lesson: useful relations must
survive between consumers without being silently promoted to stronger authority.

Reviewed opaque transfer contracts now separate a declared Boolean function from
its input/output local domains and static operating prerequisites. Positive supply
ranges, body-reference chains and relative return offsets must be established
from independent source evidence before contract evaluation. Incomplete real
library requirements remain unresolved even when upstream HDL establishes the
function. Results do not enter global Boolean propagation or HDL automatically.
The acquired GF180 asymmetric LDMOS headers provide exact external D/G/S/B
interfaces for both polarities; they preserve oriented family identity without
inventing ratings or establishing a complete mixed BCD circuit.

## Reading artifacts

Owner direction, 2026-10-06, adopts a consumer of the namespaced canonical
transport: `annotate_analysis` exports an inspection projection under
`private.netlist-decomposition` version 1. Root-scoped tables retain producer
basis, provenance, overlapping findings, membership, roles, nets, properties,
pair explanations and conditional measurements. A device column links every
membership. Rules and tagging levels are recorded; precise execution-pass
history is unavailable and is never invented. Other namespaces and structural
snapshots survive. The saved analysis remains the reconstructible query artifact.

`render_reading` consumes either that analysis or a canonical artifact and
produces a full/compact SPICE reading view plus a reversible identity manifest.
Each root occurrence appears once, with an explicit record for unsupported
serialization. Canonical call resolution supplies primitive/cell authority;
normalization never turns an opaque cell into a primitive. Cell formal order,
original models, all represented terminals and unresolved boundaries survive.
Human groups are separate supplied interpretations, not selected partitions or
new recognition. Numeric/direct-reference bindings require their own basis;
defaults and general expressions are never silently evaluated. The persisted
producer digest detects core edits preceding reload, unlike the envelope's
in-memory attachment guard; it authenticates neither evidence nor source.

This reading serializer revises an overly broad possible interpretation of the
simulation-input exclusion: inspection text belongs here because it explains
existing findings without editing the authoritative deck or creating a bench.
Raw parsing remains canonical-owned, with no duplicate recognition engine.
Original decks retain simulator authority; model bodies, execution directives,
definition bodies and richer query evidence are explicit reading omissions.

Local saved witnesses retain 16/24/14 devices and 50/70/42 terminals across a
literal regulator, differential Miller composite and probe-separated LDO.
The explicit Miller reading context resolves 44 parameter fields without
rebinding its saved analysis. The LDO's distinct zero-volt-probe nets and missing
closed regulator interpretation remain visible. These are preservation/reading
observations, not electrical equivalence or independent recognition accuracy.
Regression checks supplied for owner execution cover overlapping membership, opaque terminal
order, binding provenance, collisions, external-edit basis and unknown schemas.
Touched Python files compile; decomposition pytest and the OTA verifier were
not run. The composed documentation build retains its eight existing warnings.
Prototype maturity remains unchanged.

## Contribution to the parent

The unit contributes explainable structural-to-functional analysis over the
canonical netlist boundary, including explicitly scoped combinational and known-library sequential HDL.

## Canonical reader inputs

Owner direction, 2026-10-17, aligns reading exports and agent guidance with
canonical's UTF-8/LF table grammar. Parsing and file spelling remain canonical
responsibilities; Python annotation-host keys and namespace schemas stay stable.
The adapter now records canonical's object-based core digest with an explicit
hash scheme, so future presentation changes need not invalidate new evidence.
Historical records without a scheme retain a frozen text-hash verification
path; reserialization alone does not reauthor their basis. Unknown schemes
fail explicitly. These are serialization and evidence-compatibility changes,
not new recognition behavior or measured circuit-understanding benefit.
The new file spelling requires the corresponding canonical review revision;
the prototype version constraint alone does not select it.

The circuit-understanding skill owns the reader's interpretation of the supplied
representation as well as its circuit explanation. Owner direction, 2026-10-10,
makes this explicit after a saved reader answer treated the canonical `pin`
column header as an external terminal. Embedded format guidance distinguishes
table syntax, declared ports, device/incidence views, scope/call bindings and
producer annotations. An unresolved producer operation claim remains distinct
from a conditional reader deduction. This is a skill correction, not a change to
canonical grammar or recognition; existing evaluation snapshots retain their
original instructions. A two-case diagnostic retry corrected fabricated header
ports in both answers while a feedback-sign error persisted. Representation
reading and electrical interpretation can fail independently; broader accuracy
effects remain unestablished.

Owner direction, 2026-10-10, adopts a generic canonical reader-input adapter
over saved evidence. `render_canonical_reading` owns `private.ndecomp` version1
shared decomposition-tag records and optional device/net role columns, with
reversible candidate references. Algorithmic output is called decomposition
tags; the consuming LLM's conclusions are reader findings. The legacy inspection
schema stays intact. Exact non-candidate predicates must be correct; electrical
operation does not follow merely from an exact structural predicate.

The source hierarchy remains the implemented starting choice, while its merit
against flat reader inputs remains explicitly open. Canonical's real call
bindings establish correspondence to the saved expanded analysis; strings are
outputs of this process, never a guessed hierarchy. Reused definitions require
occurrence-qualified inline roles. The adapter checks exact leaves, terminals
and raw parameters rather than duplicating extraction or recognition. A caller
with only a flat snapshot gets an explicitly flat export. This experience
separates preserved source scopes, expanded analysis identity and useful reader
presentation instead of treating flattening as irreversible source loss.
Shared electrical identity alone does not justify repeating an instance's tag
roles across sibling definitions on the same supply rail. Inline net placement
requires a member-terminal witness in that branch or a descendant; shared tag
records retain all roles. A first large projection exposed excessive repeated
references, showing why correct connectivity and useful presentation need
separate checks.

Optional exact-cell parameter omission is a declared information change and
reauthors its own projection basis. Owner correction, 2026-10-10: layout/stress
fields can be omitted even when they contain expressions, and literal `nf=1`
can be omitted. Rules explicitly opt into raw symbolic omission; no evaluation
or general parameter resolver is introduced. W/L, m/mult, non-unit/unresolved nf,
unknown fields/cells and ambiguous occurrences stay. Retained-field/declaration
references protect matching names to a fixed point; dependencies only among
jointly omitted fields do not force those fields into a reader input. The earlier
whole-occurrence symbolic guard served conservatism but obstructed this reading
purpose. The complete source and removed raw values remain outside the prompt;
the projection does not establish simulator equivalence. Foreign annotations cannot follow a
core mutation without their producer. Optional enrichment exposes existing
mode-qualified stage attachments and saved bias boundaries, ideal exact-zero
R/V constraints without merging nets, and conditional literal unloaded divider
ratios. These projections do not adopt general expression resolution, broad
transfer signs or actual regulation. Local stage-tag counts remain distinct
from serial depth and physical groupings.

The local `prepare-canonical` workflow preserves the historical suite and
expectations and prepares core, separate-tag, inline-tag and explicit enrichment/
filter interventions. Separate and inline share all saved tag evidence without
an arbitrary cap. Tag selection for reader usefulness remains open. Preparation
checks source correspondence, core/evidence parity and persisted references;
it establishes neither empirical reader benefit nor electrical qualification.

Launching the format comparison exposed a native prompt-character limit before
inference on a large enriched input. Benchmark coverage now distinguishes planned
subjects, audited answers and valid semantic judgments. Explicit incomplete-run
options can judge and score the available answers while retaining missing/invalid
trial IDs and the full planned pass denominator. A rejected input is observed
runner/format incompatibility, not a fabricated semantic score or evidence of a
reader's circuit error. Conditional semantic means and end-to-end acceptance
remain distinct. This replaces the assumption that complete JSON collections are
necessary to learn from a format comparison; strict collection is still the default.
Human monitoring exposed another distinction: a process can finish successfully
while its final answer fails JSON collection. A completed rejected answer must be
shown as an output failure with retained diagnostics, never as pending inference.
Likewise, completed judge attempts can leave most judgments unavailable after
service access failures. Such a run remains an incomplete comparison. Recovery
preserves valid judgments and original failed attempts, and retries only missing
judgments after a bounded access check; failures are not circuit-reader errors.

## Exclusions

It does not parse raw netlist syntax, edit simulator inputs, guarantee the full
published decomposition algorithm, simulate circuits, or infer behavior from
waveforms.

## Child composition

There are currently no child units.
