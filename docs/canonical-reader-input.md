# Canonical input for the circuit reader

`render_canonical_reading` builds a reader input from saved algorithmic
**decomposition tags** and canonical connectivity. **Reader findings** are the
LLM's conclusions from that input. These terms describe provenance; neither
the reader nor the exporter automatically validates a recognizer's claim.

```python
from netlist_decomposition import load_analysis, render_canonical_reading
from spice_canonical.canonical_netlist import from_canonical_file

saved = load_analysis("analysis.json")
source = from_canonical_file("source.canonical.txt")
view = render_canonical_reading(saved, artifact=source,
                                selected_scope="ldo", layout="inline")
text = view.artifact.render()
```

The hierarchical source stays intact: calls, definition bodies, ordered ports,
defaults, local/file-scope assignments, instance overrides and opaque cell
interfaces survive. The adapter expands known calls only to establish
correspondence with saved flat analysis. It checks every expanded device,
terminal and raw parameter against that snapshot; it does not reconstruct
hierarchy from strings or rerun recognition. A mismatched snapshot or bounded
incomplete expansion fails rather than attaching approximate evidence.

Representation interpretation belongs to the `circuit-understanding` skill
(`skills/circuit-understanding/SKILL.md` in this unit): it
explains port-table headers, device and incidence views, cell pin bases,
scope/call bindings, parameter records and namespaced references before circuit
interpretation. This guidance is embedded in the skill entrypoint so text-only
readers receive it without fetching another file. A skill revision changes a
future evaluation's instructions; existing frozen suites retain the skill text
used for their recorded runs.

Hierarchy versus flattening remains an open reader-design question. Keeping
source hierarchy is this implementation's starting choice, not an established
quality advantage. Without `artifact`, the source is explicitly the saved flat
snapshot; path-like names do not cause hierarchy reconstruction.

## File format and saved evidence

Canonical owns parsing and serialization; this adapter uses its UTF-8/LF
format (`TOP_PORTS`, `SUBCKT_PORTS`, `DEVICES`, `NETS`, `BLACK_BOXES`,
`NAMESPACES`) with lowercase headers and blank empty cells. The extensive
[canonical EBNF](../../spice-canonical/docs/format.md) remains the specification.
Historical files load through canonical's legacy reader and export using the
current writer. Unsupported legacy values fail export explicitly. Namespace
schemas, Python host keys and occurrence identities do not change.

New `basis` records and manifests identify `core_hash_scheme` as
`canonical-snapshot/v1`: canonical's ordered object digest includes declarations,
interfaces, parameters and diagnostics, independently of file spelling.
Historical records without that key retain their original text-based digest;
a frozen compatibility calculation validates them without changing their
producer basis when the file is reserialized. Unknown schemes are rejected.
Old consumers cannot validate newly authored snapshot hashes; use this adapter
with the matching canonical implementation. No recognition or electrical
qualification is implied by either hash.

During review the required canonical implementation is
[spice-canonical PR #7](https://github.com/smldis/spice-canonical/pull/7),
stacked on #8. The unchanged `>=0.1.0` package constraint does not distinguish
these prototype revisions. Select that checkout explicitly on `PYTHONPATH`
until it is adopted; an older installed writer still emits its older format.

## Shared tags and inline roles

The generic `private.ndecomp` version-1 namespace owns shared document tables:

| Table | Content |
| --- | --- |
| `basis` | source/projected core hashes, saved analysis basis, evidence hashes, selected scope, rails and reading conventions |
| `tags` | reversible short reference, original ID, kind, rule, tagging level, all members, roles, nets and properties |
| `coverage` | tagged/untagged occurrences, opaque boundaries and unestablished electrical questions |
| `parameter_filter`, `parameter_omissions` | optional policy and grouped omission inventory |
| `relations` | optional additional typed attachments, voltage constraints, bias boundaries and deductions |

Inline layout appends only `private.ndecomp:tags` to `DEVICES` and
`NETS` in the file. Python annotation hosts retain the stable keys
`DEVICE_TABLE` and `NET_INCIDENT_TABLE`. Provenance/hashes remain in shared
metadata. A cell such as `t3?.inputs; t8.output_device` links to the shared records, preserving all
overlapping roles. `?` qualifies a candidate tag, not its wiring. Original
device/net identities remain unchanged. The original tag ID remains in its
record, including any property references to other original IDs.

For a definition used several times, `t3?.inputs@x1` means that role applies to
the `x1` occurrence. It does not assert the same role for every instance of the
definition. Shared tag members/nets use actual occurrence paths with encoded
path segments, following canonical's call bindings. Definition-local nets and
parent nets with equal spellings remain distinct; formal pins bind them only
where the instance supplies that connection. Full source correspondence is also
retained in the audit manifest, without an additional prompt mapping table.
Net roles appear inline only in branches whose member terminals witness that
net, and their ancestors. Sharing a supply rail does not copy a tag's role onto
every sibling instance. All net roles remain in the shared records, including
roles without a local terminal witness; inline columns are a reading aid.

`layout="separate"` carries the same core and shared evidence without inline
columns. `layout="core"` carries the source without new annotations. No saved
tag is dropped by a cap or tagging-level cutoff. Choosing useful tags to avoid
reader noise remains an open experiment. Source row order is deterministic;
it asserts no signal direction or serial stage ordering. Counts of overlapping
local amplification tags do not establish physical groups or serial depth.

Non-candidate tags must satisfy their exact bounded predicates; a false predicate
is a bug. An exact structural predicate does not prove operating point or
stability. Candidates must also satisfy their stated weaker structural predicates.
Missing recognition does not prove missing circuitry.

## Optional parameter filtering

Pass `parameter_filter=<JSON policy>` only for a declared information
intervention. The version-1 engine supports exact, case-insensitive black-box
cell matching and named instance fields. Its default is keep. It protects
model/cell identity, W/L, parallel multiplicity and primitive value/source
authority. Unknown cells/parameters survive. By default a symbolic field keeps
the entire occurrence. A rule can explicitly set `omit_symbolic_values: true`
to omit its named fields as raw strings even when sizing is symbolic. This
supports layout expressions such as `ad='int((nf+1)/2) * W/nf * 0.29'` without
evaluating them. Duplicate names or conflicting identity still keep the occurrence.

`omit_if_numeric: {"nf": "1"}` permits omitting literal unit finger count;
non-unit/unresolved `nf` stays. Unconditional `nf` omission is rejected, as is
conditional omission when the policy explicitly protects `nf`. W/L and `m`/`mult`
stay. This is a reader projection, not a simulator-equivalent deck.
Identifiers in retained parameters and scope declarations conservatively protect
matching fields across the supplied artifact. References among fields removed
together do not block their removal; restoring a dependent field restores its
dependencies to a fixed point. Expressions are never evaluated, and scope
declarations/defaults are not pruned or resolved. This token-based guard can
over-retain fields; it is not a general scoped parameter resolver.

The policy shape is:

```json
{
  "namespace": "private.ndecomp", "schema_version": 1,
  "id": "my-structural-policy-v1", "purpose": "structural_reading_only",
  "default_action": "keep",
  "cell_match": "case_insensitive_exact_black_box_identity",
  "parameter_match": "case_insensitive",
  "rules": [{
    "id": "layout", "cells": ["my_mos_cell"],
    "omit_parameters": ["ad", "as", "pd", "ps", "nrd", "nrs", "sa", "sb", "sd"],
    "omit_symbolic_values": true,
    "omit_if_numeric": {"nf": "1"}
  }],
  "guards": {
    "preserve_all_connections_and_interfaces": true,
    "preserve_model_and_cell_identity": true,
    "keep_unknown_cells_and_parameters": true,
    "retain_referenced_parameters": true,
    "ambiguous_dependency_or_duplicate_names": "keep_entire_occurrence",
    "apply_after_recognition": "annotations_must_be_reauthored_with_source_and_projection_basis",
    "original_artifact": "retain_outside_subject_prompt"
  }
}
```

Removal reauthors this producer's annotations with both original and projected
core basis. The manifest records every removed raw name/value; keep it with the
complete source outside the reader prompt. The CLI retains `source.canonical.txt`.
Filtering an attached foreign schema fails when it would remove fields: this
producer cannot reauthor another producer's evidence. Unfiltered exports preserve
foreign schemas. The legacy `private.netlist-decomposition` inspection schema
and `render_reading` remain available unchanged.

Omitted geometry/stress fields may matter electrically. A structural reading
policy does not establish electrical equivalence, and its absence from the
prompt cannot justify claims about parasitics or performance.

## Optional additional evidence

`include_relations=True` projects existing DC/AC stage graphs into terminal-
witnessed output-to-input/control attachments, with passive steps, assumptions
and query bounds. It also exposes saved bias boundaries. These are conditional
structural routes, not transfer signs or verified operating loops.

Exact numeric zero independent voltage sources expose mode-specific equality;
`DC 0 AC 1` gives DC equality only. Exact `R=0` on the supported ideal primitive
resistor interface gives a conditional DC/AC voltage-equality statement.
Finite small resistances, symbolic fields and opaque resistor wrappers do not
receive that equality. Devices and net identities are never merged. This ideal
interpretation does not establish simulator acceptance of a zero-valued element.

`include_deductions=True` additionally permits literal positive two-resistor
divider ratios with checked endpoints, under explicitly zero external tap
current and ideal-resistor assumptions. It does not establish those assumptions,
resolve scoped expressions, infer a regulated setpoint or generate broad signal
sign rules. These records are authored from circuit evidence, never expectations.

## CLI and checks

```console
.venv/bin/python -m netlist_decomposition.reading_cli --format canonical \
  --analysis analysis.json --source-canonical source.canonical.txt \
  --selected-scope ldo --layout inline --out reader-input
```

Optional flags are `--parameter-filter policy.json`, `--relations` and
`--deductions`. Outputs must be new files. Existing `--format spice` is the
default and retains the readable-SPICE interface described in [Reading exports](reading.md).

`validate_canonical_reading(from_canonical_file(...))` checks the projected
core basis, shared evidence digest, tag anchors and exact inline/shared-record
agreement after reload. Digests establish correspondence, not source authenticity
or semantic correctness. Keep the saved analysis for reconstructible rich queries
and the original SPICE for simulator authority. The preparation workflow and
comparison boundaries are in [Local evaluation](local-evaluation.md#canonical-reader-comparisons).
