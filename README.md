# Netlist Decomposition

[Recognition pipeline](docs/pipeline.md) describes the explicit executable
passes, intermediate finding snapshots and saved pass history.
`run_decomposition(...)` exposes that history; `decompose(...)` retains its
tuple-of-tags interface.

[Current mirror branches, blocks and bias](docs/current-mirror-bias.md) explains
the renamed structural kinds and the separate current-polarization boundary rule.

[Reading exports](docs/reading.md) turn a saved analysis into annotated canonical
tables, readable SPICE and a reversible identity manifest without rerunning the
pipeline. Canonical files follow the updated UTF-8/LF table grammar; see
[format and dependency compatibility](docs/canonical-reader-input.md#file-format-and-saved-evidence).
Explicit bindings and human groups retain their own provenance.

The `circuit-understanding` agent skill in `skills/circuit-understanding/SKILL.md`
guides compact interpretations from supplied SPICE, canonical connectivity and
optional findings. It separates physical wiring, functional interpretation and
unproved behavior; it does not run simulation or recognition.

Evaluation and research record paths below refer to local, unshipped evidence.
See [local evaluation and publication](docs/local-evaluation.md).

`scripts/circuit_understanding_suite.py` prepares source-reviewed four-arm
consumer comparisons, including LDOs, with separate operation and external-use
scores. Sources, expectations and generated trials remain local; preparing a
suite does not launch models or qualify electrical operation.

`scripts/circuit_understanding_review.py` builds a linked local human review
of frozen sources, schematics, proposed expectations and final Luna answers.
Its `SELECTED-LDOS.md` index focuses on the 32 selected LDOs and their feature comparison.
It includes all retained strategy/repeat outputs, keeps historical rubrics
separate, and paginates the corpus feature matrix with source and case links.
See [review generation](docs/local-evaluation.md#human-review-reports).

The [canonical reader input](docs/canonical-reader-input.md) exports saved
decomposition tags as shared records with optional inline device/net roles.
It retains original hierarchy, checks actual occurrence correspondence, marks
candidates and supports optional audited parameter filtering, including explicit
raw layout-expression omission and literal unit finger count.
`prepare-canonical` prepares separate/inline and distinct information comparison
arms from a frozen selection without rerunning recognition or launching models.
Hierarchy versus flattening and tag-noise selection remain open experiments.

The ten-concept pipeline expansion (local record: `evaluation/PIPELINE-EXPANSION-2026-10-05.md`)
adds [TOML opaque-device contracts](docs/technology-contracts.md), automatic
[bias provenance](docs/bias-networks.md), compound/output relations,
[directed loop queries](docs/stage-graphs.md),
[early known-library boundaries](docs/digital-front.md),
[switch modes](docs/modes.md), reviewed [state-cell HDL](docs/sequential-logic.md)
and [relative-voltage requirements](docs/domain-qualification.md).
`examples/inspect_pipeline.py` exposes these questions over canonical artifacts
or saved analyses. The report separates checked circuit gains from unresolved
electrical behavior and source-acquisition needs.

The Analog-DB gap fixes (local record: `evaluation/analog-db-gap-fixes-2026-10-05/README.md`)
add independently fed parallel-input stage candidates, native E/G
[transfer interfaces](docs/controlled-sources.md), and configurable, explicitly
bounded graph queries. The original full-catalog first-use survey is preserved;
HBT support is deferred.

The domain and output continuation (local record: `evaluation/DOMAIN-ITERATION-2026-10-05.md`)
adds automatic [power/device evidence](docs/power-evidence.md),
[recurrence and conditional-control inspection](docs/level-transfer.md), and
[output feed/driver relations](docs/output-composition.md), with separate
soundness and usability review. Power observations are saved by
`analyze_circuit`; topology-only reference pairs do not authorize powered logic.

[Body and well interfaces](docs/body-well-interfaces.md) keep B, PW and NW
distinct. An omitted B automatically uses S as effective body, with visible
provenance and unchanged literal terminal incidence.

The [research map and parallel iterations](docs/research-roadmap.md) organizes
the pipeline and concrete circuit tasks. The
2026-10-05 implementation (local record: `evaluation/ITERATIONS-2026-10-05.md`) adds reusable
[analysis and typed queries](docs/analysis.md),
[current-transfer relations](docs/current-transfer.md), and
[logic-driver/clamp evidence](docs/control-drivers.md).
The [BCD exploration](docs/bcd-exploration.md) studies floating supplies and
level shifting with explicit device and power-domain boundaries.

This unit recognizes transistor stacks, bias structures, differential pairs,
stages, and related functional blocks over the canonical circuit contract owned
by the sibling `spice-canonical` distribution.

The recognition evaluation (local record: `evaluation/README.md`) records a 131-entry circuit
survey, partial source annotations, topology controls and an
LDO interpretation example (local record: `evaluation/ldo-example.md`). These support the next
steps toward broader recognition and testbench selection. Structural tags do
not determine exclusive circuit families: a comparator can contain an ordinary
differential amplifier.

Automatic current paths now support differential-stage candidates without
manual bias annotations. A separate mirror-connectivity projection retains
relationships excluded by the paper's stricter bias rules. For a reviewable
measurement starting point:

```python
from netlist_decomposition import decompose, measurement_candidates

tags = decompose(circuit, vdd_nets={"VDD"}, vss_nets={"VSS"})
options = [option.to_dict() for option in measurement_candidates(tags)]
```

Options preserve node bindings, evidence and unresolved conditions; they are
not executable or electrically qualified benches. The
composition milestone (local record: `evaluation/COMPOSITION-2026-10-04.md`) records outcomes,
additional circuits and the two cases reserved from development runs.
The signal-path continuation (local record: `evaluation/SIGNAL-PATHS-2026-10-04.md`) adds
mirror-mediated and segmented-feed later-stage candidates, local signal
connections, and single-input measurement options. Connections preserve
feedback and alternative parents rather than impose a global stage count.

The output-relations continuation (local record: `evaluation/OUTPUT-RELATIONS-2026-10-04.md`)
adds primitive series RC and two-resistor paths, neutral stage-driven rail MOS
connections, and conditional pass-device, regulator-loop and interstage
compensation candidates. A closed structural loop can supply five reviewable
regulator measurement options; its sign, intended application and electrical
operation remain unresolved. All 118 cases, including two fixtures with
expectations written before recognition, analyzed and passed renaming checks.
The two reserved Infineon definitions were subsequently
evaluated on frozen rules (local record: `evaluation/reserve-review-2026-10-04.md`), taking the
total surveyed to 120 entries. Their first-use result and limitations remain
separate from development results.

The control-context continuation (local record: `evaluation/CONTROL-CONTEXT-2026-10-04.md`)
adds literal secondary gate/rail connections and unresolved-device evidence.
Measurement options retain these immutable context tags alongside their
original bindings. Neither rail connections nor suggestive net names establish
shutdown states, digital function or fixed bias.

The rail-candidate correction (local record: `evaluation/RAIL-CANDIDATES-2026-10-04.md`)
rejects weak differential-pair matches whose common source is already a declared
supply rail. The 120-case comparison removes 2,094 spurious weak candidates
while preserving all other recognition tags and complete measurement records.

The pair-contract audit (local record: `evaluation/PAIR-CONTRACT-2026-10-04.md`) subsequently
unifies input geometry across candidate and stronger pair rules, removing
diode-input candidates and closing a strict-rule rail bypass. The maintained
[quality commitments and next work](docs/rule-quality.md) cover correctness,
useful missing relations and the selected next circuit families.

The parallel continuation (local record: `evaluation/PARALLEL-2026-10-04.md`) implements
resistor-loaded stages, resistor-coupled inputs, local feedback, switching and
CMOS cycle relations, plus input-promotion explanations. Simple logic can now
be recognized from explicit library contracts or bounded transistor-level
static CMOS connectivity, and exported as combinational Verilog:

```python
from netlist_decomposition import recognize_logic, export_combinational_verilog

logic = recognize_logic(circuit, vdd_nets={"VDD"}, vss_nets={"VSS"})
hdl = export_combinational_verilog(logic, module_name="recognized_logic")
print(hdl.verilog)
```

The recognition and export results include the net-name map, provenance,
unresolved boundaries and
whether coverage is complete. This is an explicit binary, powered abstraction;
partial islands remain distinct from a complete circuit equivalent. See
[logic contracts and verification](docs/logic-recognition.md) for known cells,
verified definitions and export exclusions.

For a source checkout, install the dependency and this unit explicitly:

```bash
python -m pip install -e ../spice-canonical -e .
python -m pytest -q tests
python scripts/generate_decomposition_dependencies.py --check
```

The optional OTA verifier consumes a sibling SKY130 workspace:

```bash
python scripts/verify_ota_decomposition.py [workspace-dir]
```

## Documentation

[`docs/`](docs/index.md) is the guide, built into the project's Sphinx site by
`python composition.py docs` from the repository root. Start at
[Abel et al. (2021) alignment](docs/paper-alignment.md) for exactly which paper
rules are implemented and which are not; the
[rule dependency table](docs/rule-dependencies.md) is generated from
`netlist_decomposition.dependencies` and must never be edited by hand.

Two neighbouring surfaces are deliberately not part of that site.
[`ONTOLOME.md`](ONTOLOME.md) states the contracts this unit currently guarantees
and its exclusions, and is where a change to a contract must be recorded.
[`design/`](design/README.md) holds the handoff and the plan that produced the
current pipeline — written on a date, not maintained against the code, and never
to be cited as evidence of how it now behaves.
