# Recognition passes and evidence

Recognition runs as an explicit ordered pipeline, declared in
`netlist_decomposition.pipeline.RECOGNITION_PASSES`. Each pass has a name,
composition phase, prerequisite passes, implementation, mutation effect and
optional taxonomy-completion boundary. The generated
[executable schedule](rule-dependencies.md#executable-recognition-passes)
lists the declarations used by the engine.

## The intermediate representation

There are two relevant representations:

- The canonical circuit supplies device identities, terminal incidence,
  parameters and selected cell ports. Recognition passes read this circuit and
  the caller's declared supplies. Technology projection and reviewed digital
  boundaries are prepared through the existing entry points.
- The finding index contains overlapping immutable `BlockTag` records: devices,
  ordered roles, net bindings, properties and the producing rule. Different
  interpretations can coexist. A recognized mirror block remains available
  when it also qualifies as a mirror bias.

Passes derive interpretations rather than rewrite an executable circuit.
There is no final code-generation target: the delivered data is an inspectable
finding snapshot and its derivation history. Reading exports, measurement
options, bias dependency queries and schematic highlighting remain separate
consumers with their own limits. Their output does not prove electrical
operation or turn a structural measurement option into an executable bench.

## Ordering and local fixed points

The three existing composition phases remain `classify`, `structure` and
`stages`. They group finer executable passes; hierarchy levels remain taxonomy,
not execution positions. This changes the earlier implementation mechanism,
which hid resolver sequences inside three runner functions.

The mirror portion executes in this order:

```text
structural_rules
  -> mirror_blocks
  -> input_geometry
  -> mirror_pruning
  -> mirror_candidates
  -> mirror_bias
  -> mirror_bias_propagation
  -> passive_paths ...
```

Input geometry still uses the pre-pruning bias set. Mirror bias qualification
still runs after all strict and connectivity-only mirror outputs are available.
The existing whole-reference-group output-independence rule is unchanged.

Each `requires` entry means that a computation must have completed, even if it
found nothing. The default chain preserves the prior resolver order, including
stable tag allocation order. It is deliberately conservative: these edges are
ordering constraints, not claims that every adjacent recognizer consumes the
preceding recognizer's findings. The separate rule dependency catalog describes
those finding dependencies. Plans are explicit Python declarations; there is no
automatic reordering or user-data plugin loader.

Fixed points stay inside the algorithms that need them. The rule engine retains
its convergence bound. Algorithm 1 resolves its recursive branch classifications;
Algorithm 2 retains the mutually dependent transconductance/stage loop in
`stage_core`. Supported stage candidates, signal paths, resistor attachments,
output relations and control context now have distinct scheduled passes after
that core. The pipeline does not repeat every pass until all findings stabilize:
doing so would rerun pruning and could change negative-condition semantics.

## Run and inspect

```python
from netlist_decomposition import run_decomposition

result = run_decomposition(circuit, vdd_nets={"VDD"}, vss_nets={"VSS"})
tags = result.tags
mirror_snapshot = result.tags_after("mirror_bias")
for step in result.passes:
    print(step.name, len(step.added), len(step.removed), len(step.updated))
```

Each immutable `PassResult` retains the actual added and removed tags and
before/after records for updates, together with the executed declaration's
name, phase, prerequisites, effect, implementation and completion boundary.
This is finding provenance, not an explanation of every failed matcher:
a zero-addition pass proves execution, not absence of every possible structure.
Existing tag properties still carry algorithm-specific witnesses and uncertainty.

`result.to_dict()` produces a JSON-compatible artifact containing the prepared
circuit's name/digest, declared supplies, `all_tags`, pass changes and
execution/view context, without callable objects. Intermediate
snapshots can be reconstructed with `tags_after` or `replay_passes`, without
rerunning recognition. Each run starts with a fresh index; histories are not
caches and do not authorize reuse after circuit or supply changes.

`decompose(...)` uses the same manager and returns only `result.tags`, preserving
its tuple interface. The legacy `COMPOSITION_PASSES` runners also delegate to
this schedule; direct phase callers still own the mutable index and must run
earlier phases themselves. Use the full manager for prerequisite validation
and immutable execution history.

## Partial execution and taxonomy completion

```python
partial = run_decomposition(
    circuit, vdd_nets={"VDD"}, vss_nets={"VSS"}, stop_after="mirror_bias",
)
```

This returns partial evidence. Later passes were not examined. In particular,
stopping at `mirror_bias` does not complete all level-2 kinds: several structural
passes still follow. `completed_levels` makes that distinction explicit.
An invalid or taxonomy-excluded stop name is rejected before execution.

`max_level` retains completion-plus-view semantics. Selecting level 3 runs the
whole stages phase, completing levels 3 and 4, then filters the returned `tags`
view. `all_tags` and intermediate snapshots retain the full executed state.
The phase's last pass declares which taxonomy memberships are complete.
After completion, another pass cannot add/remove members or change their roles,
net bindings or classifications; property enrichment alone is permitted.

The manager validates plan names, phase order, prerequisites, effects and
completion declarations before running. An `add` pass cannot remove or update
existing records. A `rewrite` pass records removals and updates, as required by
mirror pruning. Runtime contract violations fail the run; no partial-success
artifact is returned. Callbacks are trusted component code, not a sandbox.

## Saved analyses

Fresh `analyze_circuit(...)` results persist `recognition_runs`. Loading checks
that replaying those changes yields the saved final tags. Older saved analyses
and supplied bare tag snapshots have an empty history; loading does not invent
their derivation, migrate their names or rerun recognition. The history remains
trusted producer evidence, with consistency checking rather than authentication.

## Bias propagation

Owner adoption adds `mirror_bias_propagation` after direct `mirror_bias`
qualification and before `passive_paths` and level-2 completion. It is an
additive pass with a local seeded fixed point. It qualifies only missing
structural mirror witnesses whose reference input equals an already qualified
bias output. Existing direct qualifications and structural mirrors remain intact.

The shared complete-region validator runs again with every downstream sibling
output forbidden. It may accept specific upstream external diode ports backed
by those qualified parents. Neither the upstream output nor the inherited
external port becomes a traversal cut point. Other signal ports, unsupported
interfaces, floating controls and resistor/capacitor/body-mediated feedback
still prevent qualification. This covers a boundary gap in direct qualification:
an upstream mirror's external reference port is not the downstream mirror's
own diode input.

Each wave reads the previous wave's qualifications. Every successful wave
resolves at least one remaining structural group; an unseeded cycle cannot
qualify itself. New records retain immediate parent and original seed witness
IDs, propagation depth and inherited external ports. Parents describe the
proof available when qualification occurred; they are not an exhaustive graph
of every later-discovered dependency. Multiple available parents are recorded
together. Already-qualified mirrors receive no duplicate records.

See [mirror-bias propagation](current-mirror-bias.md#propagation-through-qualified-mirror-outputs)
for record fields and limits. The existing bias-network query remains a broader
potential-dependency view; its reachability is not a qualification proof.

An explicit alternative schedule can still be passed through `passes=` to
`run_decomposition`; update the following step's prerequisite when inserting
a new required step. Custom schedules are not loaded from saved artifacts.

## Verification boundary

Owner-run checks in `tests/test_pipeline.py` compare the exact prior resolver
sequence with the explicit schedule, inspect stop points and pruning history,
exercise invalid plans/completion boundaries, and cover saved-analysis history.
Compilation and dependency-table generation validate syntax, imports and the
declared schedule. They do not establish behavioral equivalence, electrical
correctness or reduced designer effort.
Owner-run `tests/test_mirror_bias_propagation.py` adds internal and external
cascades, multi-wave provenance, competing attachments, sibling feedback,
multiple roots, unseeded cycles, idempotence and saved-history controls.
