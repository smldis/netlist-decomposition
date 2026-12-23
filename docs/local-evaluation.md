# Local evaluation and publication boundary

## Active source policy

Owner direction, 2026-10-18: AnalogToBi originals and their derivative parameter
rows are retired from active engineering-reference selection and new evaluations.
Their source archives, inventories and frozen experimental outputs remain
historical evidence, not current approved inputs. Do not silently revive them
through an old frozen suite or a downstream remapping of the same lineage.

The separately reconstructed `curated_2335` is an explicit exception, alongside
the six previously selected non-AnalogToBi LDOs. It restores amplifier hierarchy,
checks visible outer connectivity against the supplied Cadence screenshot and
records its source/assumption boundary. Missing sizing, passive values and actual
models remain explicit required inputs. Active use concerns topology review and
decomposition; it does not establish simulator readiness or electrical behavior.
The current operator-owned selection and curated artifacts remain local and
unshipped. Recognition APIs contain no dataset-specific filtering.

## Publication boundary

The `evaluation/` directory is a local research workspace. It is ignored by
this repository and excluded from its source distribution. Downloaded circuits,
papers, PDK files, source manifests, generated analyses, readable derived
netlists, dated reports and review `.ovnote` files remain on the operator's
filesystem. They are not shipped with the library or its documentation.

Local record paths in these guides identify evidence available to an operator
who holds that workspace; they are not bundled resources or public download
links. Corpus scripts require separately acquired inputs and manifests. A fresh
checkout can use the library with its own canonical circuits and run authored
checks that do not require that corpus. Repeating a historical survey requires
its original source context and saved baseline, supplied separately.

Publish maintained code, API documentation and small project-authored examples
or synthetic regression fixtures. Promote useful findings into those guides
with their scope and uncertainty. Keep borrowed source collections, raw tool
output, local absolute paths and personal review state out of distribution.
Do not promote a downloaded fixture into a public example without an explicit
decision about its provenance and publication.

## Circuit-understanding comparisons

`scripts/circuit_understanding_suite.py` prepares a comparison from separately
supplied, source-reviewed JSON expectations and an existing local corpus index.
It accepts a variable number of circuits, devices and checklist items. The
four arms share verbatim source, ordered subcircuit interfaces, explicit model
contracts, parameter declarations and the same frozen generic skill. They add
either no supplement, a bounded automatic summary, a reviewed summary, or all
recognizer findings. The reviewed arm is an information-quality intervention;
it is not recognizer output or independent electrical gold.

Preparation hashes source, reviewed expectations, skill and implementation
before recognition. It checks every reviewed terminal assertion first, then
uses canonical's public extraction and bounded hierarchy expansion. Declaring
scopes survive in the canonical artifact; the expanded analysis does not
resolve or inherit parameters. Hierarchical identities accompany every arm
when needed. Unknown model interiors remain explicit boundaries.

Operation and external use receive separate scores. Use includes ordered pins,
supply/reference/bias connections, necessary external loop links, loading and
unavailable operating limits. A labelled LDO with no output-sensing loop is a
useful negative control. Source contradictions in expectations require review
and cannot silently pass. The initial version-2 policy requires at least 80%
in each dimension, every mandatory mechanism complete, and no major false
claim. This is a proposed evaluation policy, not an owner-approved electrical
acceptance specification. Historical mechanism-only results retain their rubric.

From the containing ASS checkout, with separately prepared local review files:

```sh
.venv/bin/python netlist-decomposition/scripts/circuit_understanding_suite.py prepare \
  --review /path/to/local/review \
  --corpus testbench-research/circuit-corpus/ldo \
  --output netlist-decomposition/evaluation/understanding-suite
```

Each review JSON supplies `case`, `corpus_id`, an ASS-relative `source`,
`source_sha256`, selected `scope`, `high`, `low`, `ordered_ports`, reviewer/status
metadata, `mechanisms`, and a `block_interfaces_relations/v1` `oracle`.
Mechanisms have unique IDs, `operation` or `use` dimensions, mandatory flags,
expectations and optional literal terminal `anchors`. An anchor supplies
`device`, `terminals`, and optional definition `scope`. Both dimensions are
required. Source-owned connectivity and model contracts must be reviewed when
extending beyond the current explicitly supported library interfaces.

An expansion should first freeze a corpus-wide feature matrix, then select cases
against observed coverage gaps. Keep source-described roles separate from checked
connectivity, unknowns and preparation gaps. Derivative decks and parameter rows
do not automatically contribute independent topology coverage. Available circuit
schematics should be viewed during expectation review, with file hashes, visual
observations and source discrepancies recorded. A schematic-only feature cannot
be mandatory in a text-only comparison unless the shared text establishes it.

Optional `input_adapter` records make research transcription explicit. The
`analogtobi_parenthesized/v1` adapter takes `ports_source`, preserves every device
as `<original>__line<physical-line>`, and uses the port file as a declared research
boundary. It transcribes the dataset's fixed parenthesized records into canonical
extraction input, without supplying absent sizing or passive values.
`definition_closure/v1` takes ordered `sources`, optional inclusive `line_ranges`
and explicit polarity-only `model_declarations`. Its optional `activate_boundary`
maps a source to exact commented header/end lines matching the reviewed interface;
`evidence_sources` adds verbatim textual model authority without parsing it.
This permits a reviewed DUT
definition closure to exclude a simulator bench or unavailable checker. These
transcriptions are inspection inputs, not electrically qualified simulator decks.
Per-case `device_type_map` and `external_subcircuits` extend explicit library
contracts. `reviewed_input_sha256` must hash all adapter sources and may also pin
schematic evidence. Every arm receives the same original records, transcription,
boundary declarations and reversible identity map. Canonical still owns SPICE
extraction; recognition consumes its circuits without dataset-specific rules.

The output contains ASE-compatible `subjects.json`, per-arm inputs, source and
matrix freezes, saved analyses, checked terminal witnesses, and a corpus-wide
eligibility inventory. Cards, process bindings, derivative parameter rows and
independent topologies are counted separately. Registering an inventory entry
does not mean that its source has an eligible reviewed DUT boundary.

Preparation launches no subjects, judges or simulations. For an explicit model
run, `native --suite <directory> --runtime <existing-local-runner> --stage
subjects` reuses the existing local ASE lifecycle and input/usage audit, using
Luna medium subjects; `--stage judges` uses Sol medium. This optional adapter
requires the existing ASE environment, runner support files and authentication.
Its copied historical pricing configuration is retained for continuity, not
verified current pricing. Model context and usage audits remain separate from
semantic scoring. Native runs require their own runtime verification; preparing
a matrix does not establish isolation, model performance or cost.

Use repeatable `--eval-id <trial-id>` options to run a selected subset of the
frozen plan, and `--workspace <safe-name>` to retain that attempt separately.
The adapter refuses existing attempt directories and already collected selected
answers. Its launch manifest distinguishes the current launcher hash from the
original preparation script hash; selecting trials does not alter frozen inputs.
`collect --suite <directory> --stage subjects --workspace <attempt>` collects
already retained final JSON objects without launching models. It verifies each
isolation/model/input audit, preserves existing identical answers, and records
pending IDs and per-answer errors in `<attempt>-collection.json`. Malformed
outputs retain their raw native final text and remain unavailable to semantic
scoring; one format error does not prevent collection of the other valid answers.
The `native` command still requires a complete valid collection before returning
success; its retained raw outputs and collection summary explain any failure.

To prepare independent single-answer judges, run `judges --suite <directory>
--answers <directory>`. Answers are JSON files named by subject trial ID.

For a benchmark containing refused, malformed or unavailable subject outputs,
`judges --allow-incomplete` prepares only available audited answers and writes
`judge-coverage.json` with every missing subject ID. `score --allow-incomplete`
retains missing/invalid judgments in `results.json` coverage rather than
inventing scores. Group `planned_trials` counts every planned subject while
`trials` counts valid judgments; semantic means cover valid judgments only.
End-to-end strict-pass fractions use the planned denominator, with unknown
judgments and subject failures reported separately. Neither flag changes frozen
inputs, repairs raw answers, or retries inference. Without these flags, complete
collections remain required. A native transport/context rejection is evidence
about the format's usability under that runner, not an observed reasoning error.
After the judge run, `score --suite <directory> --judgments <directory>` validates
complete unique scores and reports both dimensions. Preparation refuses an
existing output directory, and scoring checks its frozen artifacts. New trials
or revised expectations belong in a new directory.

## Canonical reader comparisons

`prepare-canonical` reuses a frozen selection's saved canonical circuits and
analyses without rerunning recognition or consulting expected answers to build
annotations. It copies fallible expectations unchanged for future judges.
Original experiments remain intact. From the containing checkout:

```console
.venv/bin/python netlist-decomposition/scripts/circuit_understanding_suite.py prepare-canonical \
  --frozen-suite /path/to/frozen-suite --output /path/to/new-suite \
  --repetitions 3 --parameter-filter /path/to/optional-policy.json \
  --review-report /path/to/existing-human-review
```

The output prepares five arms, or six with an explicit parameter filter:

| Arm | Intervention |
| --- | --- |
| `spice_carrier` | retained original SPICE carrier without decomposition supplement |
| `canonical_core` | hierarchical canonical core and shared interface context |
| `canonical_separate` | core plus all saved decomposition tags in shared tables |
| `canonical_inline` | identical core/tags, with redundant compact device/net role columns |
| `canonical_enriched` | inline plus typed mode-specific attachments, saved bias boundaries and conditional literal divider ratios |
| `canonical_filtered` | inline with audited exact-cell numeric parameter omissions |

Only separate versus inline isolates layout with identical structural evidence.
The original SPICE carrier also contains nonstructural source context that the
canonical parser does not reconstruct; that comparison changes representation
and available information. Core versus tags, enrichment and filtering are
separate information interventions. No format advantage is assumed.

Preparation checks the old freeze, exact source-to-analysis occurrence
correspondence, core/tag parity and canonical round-trip with producer reference
validation. It emits an `INDEX.md`, per-arm canonical inputs/audit manifests,
source and matrix freezes, and a prospective `subjects.json` compatible with
the existing explicit native/judge/score lifecycle. Large canonical inputs link
to exact consecutive paginated previews; the complete trial inputs are retained
unchanged, and concatenating the preview fragments reconstructs their bytes.
Preparation launches no
models, judges or simulations. Read [the format contract](canonical-reader-input.md)
for supported policies and conditional deductions. Review expectations before
using results to choose a format; preserving them does not make them correct.

## Human review reports

Generate a separate, local review directory rather than editing frozen gold:

```bash
.venv/bin/python netlist-decomposition/scripts/circuit_understanding_review.py \
  --expanded netlist-decomposition/evaluation/circuit-understanding-ldo-expanded-2026-10-09 \
  --complex-pilot netlist-decomposition/evaluation/circuit-understanding-complex-2026-10-07 \
  --pilot netlist-decomposition/evaluation/circuit-understanding-2026-10-07 \
  --output netlist-decomposition/evaluation/circuit-understanding-review-2026-10-09 \
  --supplementary-visuals netlist-decomposition/evaluation/circuit-understanding-review-2026-10-09/supplementary-visuals.json
```

Start at `SELECTED-LDOS.md` to review only the 32 selected LDOs, grouped as
the initial 12 and additional 20, with their selected 19-feature comparison
and CSV. Current LDO case and answer pages return to this focused index.
The root `INDEX.md` retains all 32 LDOs and eight historical case contexts. Case
pages expose source netlists, available images and original schematic assets,
all strategy/repeat answers, and proposed expectations with literal witnesses.
First-repeat explanation fields provide a compact strategy comparison; full
structured answers remain separately linked. Current native answers require
the Luna-medium isolation audit and the exact frozen effective-prompt hash.
Pending, failed, and invalid-JSON outputs remain explicit. Historical scores
retain their original rubrics and do not qualify current operation/use gates.
Generating this review launches no models or semantic judges.

The matrix covers all 965 cards with 19 features, evidence bases, lineage,
source links and selected-case links. Paginated Markdown and CSV files keep
individual previews within the Files reader's text limit. CSV URL columns use
ASS Library deep links. The selected-case CSV is available separately.

An optional supplementary visual inventory maps case IDs to ASS-relative
`images`, original `assets`, a `qualification` and rendering `provenance`.
It records assets discovered after the frozen matrix without rewriting that
matrix or claiming that its expectation author saw them. In particular, the
initial matrix omitted retained Analog-DB schematics: the review adds SVG
rasterizations. Native Xschem renders now replace the earlier wire/placement
previews for Analog-DB LDOs 008/009 and TT/RL; resolved symbols, source hashes
and rendering provenance are retained. The RL amplifier symbol and internal
schematic were recovered from the same upstream revision. Frozen expectation
records still describe the partial previews available at authoring time.
A drawing's technology/sizing correspondence remains unverified. Schematics are human
review evidence, not additional input secretly supplied to a text-only subject.

`scripts/render_xschem_review.py` renders a retained `.sch` using explicit
`--library` roots and `--xschem`, exporting SVG, PNG and a provenance JSON beside
the `--output` stem. It requires every referenced symbol, checks native loaded
component/symbol counts, and preserves source files. Before fixing line width,
it explicitly initializes Xschem's snap state so headless exports have visible
junction dots. Review connected junctions and unconnected crossings as well as
symbol resolution; nonblank geometry alone does not establish readable wiring.
It does not netlist or
simulate. A supplementary entry with `replace_images: true` displays its new
renders in place of the frozen partial previews without rewriting frozen gold.

Regenerate the same output directory to refresh answers as an existing run
advances. Generated pages have stable filenames/headings, and generation leaves
Files Notes overlays and frozen artifacts untouched. The manifest records input
hashes, counts and checked local links. It reads final answers and selected
audit fields only, never native trajectories or Codex authentication/session
state. Human corrections belong in annotations and a subsequent version of
the expectations, preserving the source and rationale for each change.

## What the existing results establish

Renaming checks test dependence on net/device spelling. Saved-analysis equality
tests preservation of a representation. Keeping previous tags/options tests
compatibility on that selected corpus. An authored positive or counterexample
tests the predicate it exercises. None of these by itself establishes electrical
correctness, measured transconductance or an independent accuracy estimate.

More measurement options mean more proposed interfaces to review, not more
qualified testbenches. Increasing a graph budget can finish enumeration over
the represented interfaces while omitted or unresolved interfaces still prevent
the intended circuit relationship from being found. Parallel interpretations
can produce several tag/cycle records for the same physical circuit path.
Result counts must retain these distinctions.

## Amplification-stage interpretation

A voltage-gain stage can contain several transistors with nonzero device
transconductance. Counting those devices, cascode levels or emitted tags does
not establish a number of serial amplification stages.

In the locally inspected Miller composite, the differential input devices'
drain nodes drive the gates of separate output transistors. Those output
transistors have supply-connected sources and distinct output drains. This
supports a structural interpretation of two serial transconductance sections,
with two physical branches in the second section. It is not a folded-cascode
current-routing connection. Owner clarification distinguishes three local gain
stages (the differential input stage and two output stages) from their two serial
levels. Symmetry allows the output pair to be considered one second stage in a
fully differential perspective. The grouping must be explicit when reporting
a stage count.

A folded-cascode interpretation should preserve the input transconductance
section while representing its folding/cascode current path as part of the
same gain stage. Further device groups should not become another serial stage
merely because they contain active devices or have their own tags.

The owner's proposed electrical criterion is the stage's short-circuit
transconductance, `dIout/dVin` (including a defined differential convention),
at a stated operating point. `gm` has units of current per voltage; it is not
voltage gain. A numerical result requires a specified output short/clamp and
current sign, valid model/bias conditions, treatment of feedback and an
electrical analysis. No such measurement was performed in the structural
survey. Using it to qualify stage boundaries is a proposed direction, not an
implemented engine guarantee. Useful topology evidence should be retained
without presenting it as measured stage behavior.

Short-circuit transconductance alone cannot choose a stage boundary: an entire
multistage amplifier also has an input-to-output transconductance. First define
the signal ports and whether the input current is routed/folded within one
section or an internal signal voltage drives an independent transconductor.
Then qualify the chosen local transfer. The small-signal output clamp holds
incremental voltage fixed around the valid bias point; it is not necessarily
a DC short to ground. Port definitions and current-routing evidence are part
of the criterion, not consequences of finding a nonzero `gm`.

The local composite's unresolved servo return is a concrete limitation: source
offsets remain symbolic in the saved analysis even where the original netlist
declares literal defaults. Parameter-binding evidence and physical-stage versus
branch/alternative interpretation are stronger next questions than increasing
the number of emitted tags. They remain open work.
