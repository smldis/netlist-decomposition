# Saved analysis and typed circuit questions

`analysis.analyze_circuit` combines results over an already prepared canonical
`Circuit`. It retains every overlapping structural interpretation, measurement
option, pair explanation, source-evidence record and optional logic/HDL view.
It does not select a single partition, infer a circuit family from its name or
prepare simulator inputs. Raw extraction and expansion remain with canonical
and their existing callers.

```python
from netlist_decomposition.analysis import analyze_circuit, save_analysis, load_analysis
from netlist_decomposition.relation_queries import relations, typed_paths

analysis = analyze_circuit(
    circuit, vdd_nets=("vdd",), vss_nets=("vss",),
    source_evidence=preparation_evidence, include_hdl=True,
)
save_analysis(analysis, "analysis.json")
saved = load_analysis("analysis.json")
capacitor_links = relations(saved, kinds=("capacitor_signal_connection",))
```

The entry point delegates decomposition and rich logic recognition to their
owning APIs. Newly derived rich logic retains a bound control view automatically,
so switch-mode queries can reuse proved drivers without an extra binding step.
Pass existing `tags=` and `logic_result=` to reuse trusted results. A supplied
bare logic result is not silently upgraded to a bound proof. Pair explanations
and measurement options consume those tags; they do not rerun decomposition.
`include_logic=False` omits the separate rich logic workflow.

`power_evidence` is discovered automatically from the canonical circuit and
saved in the same snapshot. It needs no manual rail or bias-role annotations.
Its literal source/path pairs, exact numeric source constraints and reviewed
interface roles remain distinct claims; these observations do not modify
`vdd_nets`/`vss_nets` or authorize Boolean composition. To use technology or
library authority, call `discover_power_domains` with reviewed profiles/interfaces
and pass the resulting `power_evidence=`. Supplied evidence is a trusted producer
snapshot bound to the exact circuit, not a re-proved external assertion.
Older saved analyses lacking this optional field load with `None`.

```python
from netlist_decomposition import explain_level_transfer, explain_control_effects

flat = next(view for view in saved.logic_views if view.scope == "flat")
recurrence = explain_level_transfer(saved.circuit, control_view=flat.control_view,
                                    power_evidence=saved.power_evidence)
effects = explain_control_effects(saved)
```

These queries reuse saved evidence. Newly recognized logic includes its bound
control view; supplied `control_view=` also retains exact previously bound
functions. Older snapshots and bare supplied logic may lack it, leaving the
topology and missing prerequisites visible. Exact feed/output relations are in the default tag pipeline;
see [output composition](output-composition.md), [power evidence](power-evidence.md)
and [conditional inspection](level-transfer.md).

[`examples/inspect_domains.py`](../examples/inspect_domains.py) provides a small
CLI over canonical artifacts or saved analyses, with an optional exact-net
filter. It prints power authority, body/model facts and output witness bindings.
The [usability review](domain-usability-review.md) records real-circuit operation
and remaining query gaps.

Supplied bare tags and logic are **trusted snapshots**. Their producer remains
responsible for matching the exact circuit, rails and library authority.
Analysis rejects impossible member/net/witness references and inconsistent
scope or rail declarations. It cannot detect semantically stale supplied tags
that happen to use the same names without repeating recognition. Its provenance
records distinguish supplied evidence from results created by the entry point.

The saved canonical digest checks the complete represented circuit, including
device order, parameters and black-box identity. It is an integrity check,
not authentication of source files or remote authority. Loading checks the
snapshot and recreates immutable results without parsing source netlists or
running recognition. Unknown schema fields are rejected; omitted optional
dataclass fields use their explicit defaults. Source evidence is stored as
JSON; canonical `Path` locations become their literal path strings. Reading
`source_evidence` or `to_dict()` returns a fresh mutable projection.

## Distinct identity scopes

The analog circuit and tags use scope `flat`. A caller can preserve a different
hierarchical circuit as a `LogicView`, with its own digest, power declarations,
gate identities, library dependencies, partial HDL and unresolved boundaries:

```python
from netlist_decomposition.analysis import analyze_logic_view, IdentityCorrespondence

hierarchy = analyze_logic_view(
    "cells", original_top, library=profile.contracts,
    definitions=profile.definitions, vdd_nets=("VPWR", "VPB"),
    vss_nets=("VGND", "VNB"), include_hdl=True,
)
analysis = analyze_circuit(
    flattened, vdd_nets=("VPWR", "VPB"), vss_nets=("VGND", "VNB"),
    hierarchy=(hierarchy,),
    correspondence=(IdentityCorrespondence(
        "device", "XINV/MP", "cells", "XINV", "recorded expansion occurrence map"
    ),),
)
```

The example correspondence must be supplied from the actual preparation map.
Analysis validates both endpoint identities and the stated scope; it does not
infer a join from matching names or prefixes. Several flattened devices can
correspond to one preserved cell. Net correspondences are also permitted with
`kind="net"`; they record a caller's mapping and never merge electrical nets.
Global rail sets likewise do not establish equal voltages or power-domain
pairings. Model-wrapper mappings, opaque boundaries and source locations stay
in the caller's source evidence; no missing interface is guessed.

## Queries retain connection meanings

`relations` returns original `BlockTag` objects. `kinds` selects alternatives;
all requested `members` and `nets` must be present. With no filters it returns
all tags, so future relation kinds remain queryable without a new catalog.

`relation_edges` provides a narrower typed projection:

| Kind | Identity space | Meaning |
| --- | --- | --- |
| `direct` | block IDs | A recognized producer output attaches to a consumer input on the same net |
| `capacitor` | block IDs or net names | A literal capacitor connects the recorded interfaces; no DC wire path |
| `combining` | block IDs or net names | A two-resistor junction/branch or its actual stage-input attachment; weights unresolved |
| `switch` | net names | Parallel NMOS/PMOS channel geometry; conduction remains conditional |
| `current_transfer` | block IDs | A resistor-coupled input interpretation and its branch-specific upper-pair current junction |
| `gate_drive` | block IDs | A supported output producer attaches to an output-pair or rail-device gate |
| `resistor` | net names | A represented gate-feed resistor couples its bound endpoints |

Edges retain relation and supporting witness IDs, members, terminal bindings
and original properties. Unprojected tags, including regulator-loop candidates,
local feedback and current-transfer feed/load attachments, remain available
intact through `relations`. A missing projection does not erase their facts.

`typed_paths(analysis, producer_id, consumer_id)` defaults to **direct block
connections only**. Explicitly adding `kinds=("direct", "capacitor")` permits a
capacitor attachment in the answer. Net-space queries use `space="net"` and
retain bidirectional passive/channel geometry. These are paths of typed
attachments, not gain, feedback sign or charge-transport predictions.

Paths keep all witness alternatives, even when they share devices and
endpoints. `PathQuery.max_hops` records the search bound; `truncated=True`
reports that the path-count bound omitted additional answers. No query
constructs a global total order of stages or identifies a voltage source as a
wire. Block and net identity spaces cannot be mixed implicitly.

## Conditional switches and qualified control evidence

```python
from netlist_decomposition.relation_queries import switch_connectivity

states = switch_connectivity(saved, controls={"vctl": 1, "vctl_not": 0})
paths = typed_paths(saved, "left", "right", space="net",
                    kinds=("switch",), controls={"vctl": 1})
```

The controls are explicit integer binary assumptions for an ideal channel
model: NMOS on at 1, PMOS on at 0, either parallel channel sufficient. Missing
controls remain unknown unless the other channel alone supplies ideal
connectivity. Identical controls are one variable. No complementary clocks are
inferred. Queries reject absent nets, nonbinary values and assignments that
contradict declared binary rail roles. Rail values are not silently supplied
as missing gate assignments.

Each `ConditionalSwitch` retains the individual channel states, exact controls,
body-net observations and whether each body belongs to the matching declared
rail class. **These states are topological ideal-switch interpretations.**
They do not prove powered domains, threshold margins, permitted signal range,
body-diode behavior, clock nonoverlap, sampled values or forced node voltage.
Unknown body evidence remains visible even if the ideal model says conducting.
Typed switch paths include these conditions and assumptions; unknown channels
are listed separately and are not traversed.

For verified Boolean driver/clamp queries, retain the stronger independently
bound control view from `control_drivers`:

```python
from netlist_decomposition.control_drivers import bind_control_logic, explain_control_driver

bound = bind_control_logic(circuit, vdd_nets=("vdd",), vss_nets=("vss",))
analysis = analyze_circuit(circuit, tags=existing_tags, control_view=bound,
                           vdd_nets=("vdd",), vss_nets=("vss",))
save_analysis(analysis, "analysis.json")
restored = load_analysis("analysis.json")
driver = explain_control_driver(restored.logic_views[0].control_view, "enable")
```

Binding derives/validates once through its owning API. Analysis retains the
original circuit/result digests, checks them on load and never regenerates
them to fit altered evidence. Saved driver queries do not rerun recognition.
An ordinary supplied `LogicResult` is not silently upgraded to a validated
control binding. Hierarchical control views can be retained in their own
`analyze_logic_view(..., control_view=bound)` scope.

## Executable example and checked cases

`examples/inspect_pipeline.py` combines the new [technology contracts](technology-contracts.md),
[bias provenance](bias-networks.md), [directed stage paths and cycles](stage-graphs.md),
[switch modes](modes.md) and [relative-voltage checks](domain-qualification.md).
It accepts `--technology device-types.toml`, `--library-profile profile.json`
and `--sequential-sources pinned-source-directory` when creating an analysis.
Known library boundaries are marked before analog passes. The saved
`technology_resolution` preserves literal and functional circuits, full external
bindings and catalog authority; `digital_front` preserves exact library/state
bindings and the remaining analog view. `bias_network` is discovered by default
without manual bias-port labels (`include_bias=False` can omit it).

```sh
../.venv/bin/python examples/inspect_pipeline.py --canonical circuit.canonical \
    --technology examples/technology/sky130-passives.toml --vdd vdd --vss vss \
    --save analysis.json
../.venv/bin/python examples/inspect_pipeline.py --load-analysis analysis.json \
    --mode ac --bias-net reference --binary enable
```

The last command requires those exact nets in the selected scope. Saved queries
need no original source files or catalog. Reviewed sequential islands can be
exported with `--state-hdl state.v`; their coverage and unresolved remainder
remain in the report. General analog recurrence is not a state contract.

`examples/analyze_circuit.py` accepts an existing canonical text artifact or a
saved analysis. It prints source evidence, selected tags, typed edges, switch
states and HDL coverage without adding a parser or corpus-specific model map:

```sh
../.venv/bin/python examples/analyze_circuit.py --canonical circuit.canonical \
    --vdd vdd --vss vss --hdl --save analysis.json
../.venv/bin/python examples/analyze_circuit.py --load-analysis analysis.json \
    --kind complementary_switch_channel --control vctl=1
```

Frozen expectations and evidence are under
`evaluation/runs/2026-10-05-iterations/analysis/`. The initial real-case check
preserves the ADC's four capacitor links (C0/C1/C2/C4), two direct links and
seven opaque boundaries; the open RL's two wrappers; the parent RL's distinct
occurrences; the CMFB combining attachment; four chopper channels; two Gilbert
current-transfer branch projections; and the VCO's two buffer gates, cut input
`n5`, partial HDL and ring remainder. These are structural/query checks, not
electrical qualification or independent whole-circuit labels.
