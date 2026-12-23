# Findings and readable circuit exports

For canonical reader inputs with inline device/net roles, candidate references
and preserved source hierarchy, use [Canonical reader input](canonical-reader-input.md).
That generic projection distinguishes algorithmic decomposition tags from LLM
reader findings. The inspection schema below keeps its existing field names.

Use `render_reading` to turn saved evidence into an annotated canonical file,
a readable SPICE view and an identity manifest. It reads an existing
`CircuitAnalysis` or `CanonicalNetlist`; it never reruns recognition or parses
the original deck.

```python
from pathlib import Path
from netlist_decomposition import load_analysis, render_reading

saved = load_analysis("analysis.json")
view = render_reading(saved, detail="compact")
Path("canonical.txt").write_text(view.artifact.render(), encoding="utf-8", newline="\n")
Path("readable.spice").write_text(view.spice, encoding="utf-8", newline="\n")
Path("manifest.json").write_text(view.manifest_json, encoding="utf-8", newline="\n")
```

Agents can work directly from `canonical.txt`:

```python
from spice_canonical.canonical_netlist import from_canonical_file

artifact = from_canonical_file("canonical.txt")
view = render_reading(artifact, detail="full")
```

`compact` shows device statements, original identities, all membership links,
unresolved or changed parameter fields and explicit reading assumptions. `full`
also lists the findings tables in comments. Both retain the complete annotation
artifact and manifest. Each root occurrence appears once; tags overlap and never
become an exclusive partition. Hierarchical definition bodies remain in the
canonical artifact but are omitted from the SPICE reading view.

Canonical input/output uses the canonical-owned
[UTF-8/LF format](../../spice-canonical/docs/format.md): `TOP_PORTS` and
`SUBCKT_PORTS` have a `port` header, device/incidence tables are `DEVICES` and
`NETS`, and empty cells are blank. Canonical's reader accepts historical
spellings; its current writer emits the new ones. The inspection namespace
and Python annotation-host keys remain unchanged. See
[dependency and saved-hash compatibility](canonical-reader-input.md#file-format-and-saved-evidence)
before using the review branches.

## Explicit options

Aliases map original names to reading names. Automatic shortening is
deterministic and preserves intact names before resolving collisions. Case-folded
alias collisions fail for supplied aliases; automatic aliases gain suffixes.
Case variants of one canonical net share one alias and are never split;
conflicting supplied aliases for those spellings fail.
Device aliases retain their required SPICE prefix. Ground `0` cannot be renamed
or assigned to another net. The manifest retains every original/alias terminal
mapping, including repeated nets on distinct pins.

```python
from netlist_decomposition import HumanGroup, ParameterBinding

view = render_reading(saved, detail="compact",
    net_aliases={"core/internal": "stage1_out"},
    bindings=(ParameterBinding("width", "10u", "reviewed source defaults"),),
    groups=(HumanGroup("differential output", ("Xleft", "Xright"),
                       "owner symmetry interpretation"),))
```

Use names actually present in the saved snapshot. Human groups can overlap;
they carry their own provenance and do not change tags or device ownership.
Parameter defaults remain unbound. Explicit bindings accept numeric literals
and direct references to other supplied symbols, with cycle/missing-reference
checks. Direct bare, braced and single-quoted parameter symbols can be substituted;
braced/quoted direct symbols inside a source body can also be substituted.
General expressions remain unevaluated. Raw values, resolved values, binding
names and their stated basis survive in the manifest. Binding a reading view
never modifies the canonical circuit or requalifies its findings.

## Inspection schema

`annotate_analysis(saved, artifact=existing)` attaches this schema to an
identical root while retaining unrelated namespaces, definitions and diagnostics.
It rejects a different snapshot or an incompatible existing schema version.
The private namespace convention is `private.netlist-decomposition`, version 1;
it makes no authority-registration claim.

| Root-scoped table | Content |
| --- | --- |
| `basis` | circuit digest, analysis schema, producer provenance, rails, source evidence and inspection purpose |
| `findings` | ID, kind, rule and tagging level |
| `members` | every finding/device membership |
| `roles` | finding, role and ordered device names as JSON |
| `nets` | every finding/net-role binding |
| `properties` | ordered producer property entries |
| `explanations` | occurrence-indexed explanation JSON, including rejected geometry |
| `measurements` | occurrence-indexed option JSON, including unresolved prerequisites and context tags |

The qualified device column `private.netlist-decomposition:findings_json`
links membership IDs. JSON here is this producer's cell convention; canonical
treats these cells as opaque strings. Tagging levels do not identify execution
passes. Unknown namespaces/versions remain preserved data and are reported as
uninterpreted; version-1 reading checks required tables and the persisted circuit
basis before interpreting it. That basis detects external core edits before a
reload, but proves neither source authenticity nor semantic freshness.

This is an inspection projection. Keep the saved analysis for reconstruction
and its richer scoped logic, technology, power and query evidence. Canonical's
attachment guard still rejects core mutations with attached extensions; explicit
removal is required before editing, and a producer must reauthor affected data.

## CLI and serialization limits

After installation, `netlist-read` is a thin wrapper over the same operation.
From the composed checkout it can also run without reinstalling the console script:

```console
.venv/bin/python -m netlist_decomposition.reading_cli --analysis analysis.json --out reading --detail compact
.venv/bin/python -m netlist_decomposition.reading_cli --canonical canonical.txt --out reading
```

`--options options.json` accepts `net_aliases`, `device_aliases`, `bindings`
(objects with `name`, `value`, `basis`) and `groups` (objects with `label`,
`members`, `basis`). The output directory receives `canonical.txt`,
`readable.spice` and `manifest.json`; output files cannot replace a specified input.

Native serialization covers R/C/L, independent V/I, voltage-controlled E/G,
four-terminal MOS, declared VDMOS, diode and JFET interfaces. Canonical's public
call resolver owns primitive/cell distinctions. Calls retain target identity and
formal order from a represented definition, or recorded interface order when
opaque. Functional type normalization never changes a cell call into a native
primitive. A flattened native occurrence such as `Xparent/R1` retains its
primitive family and local prefix when whole-path resolution has no cell target;
explicit, implemented and ambiguous call authority is retained.
Unsupported/ambiguous families or interfaces become explicit
`UNSERIALIZED` comments with their complete occurrence records in the manifest;
`serialized_all_root_devices` states whether every root statement was emitted.

Original decks remain authoritative. Model/library bodies, simulator directives,
execution context and definition bodies are not reconstructed. A reading view,
including one with every statement serialized, is not an electrically qualified
or generally runnable simulator deck.
