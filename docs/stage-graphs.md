# Directed stage paths and control-loop candidates

`build_stage_graph(analysis)` projects recognized block outputs onto signal and
control inputs in the same saved circuit. It uses the existing tags, canonical
incidence, passive interfaces and conditional switch evidence. This answers
whether a represented route returns to an earlier interface; gain, feedback
sign, stability and operating point remain separate questions.

```python
from netlist_decomposition import (
    build_stage_graph, directed_stage_paths, control_loop_candidates,
    common_mode_controls, mode_views,
)

graph = build_stage_graph(saved, analysis_mode="dc")
loops = control_loop_candidates(graph)
cmfb = common_mode_controls(saved, graph, loops)
# Use actual StageNode.id values from graph.nodes:
paths = directed_stage_paths(graph, producer_id, consumer_id)
for mode in mode_views(saved, binary_inputs=("enable",)).modes:
    for valuation in mode.resolved_controls:
        conditional_graph = build_stage_graph(saved, controls=dict(valuation))
```

## Interfaces, ownership and cycle meaning

Nodes retain signal inputs, outputs and secondary gate controls. Amplifier
transconductance/load devices form an active core; current-feed support is
recorded separately. Two alternative interpretations sharing an active core
cannot be combined into a path or cycle. Shared support is allowed when neither
stage uses it as its active core. A coupling resistor, capacitor or switch cannot
be used twice or also serve as a selected stage member.

Strongly connected components narrow the search; bounded simple cycles then
check ownership, routes and jointly consistent switch guards. Rotations occur
once. Distinct parallel witness routes remain distinct answers. This follows
the standard distinction between SCC search regions and simple cycles described
in the [NetworkX algorithm documentation](https://networkx.org/documentation/networkx-3.3/reference/algorithms/generated/networkx.algorithms.cycles.simple_cycles.html);
the implementation uses a small local deterministic graph algorithm and adds no
NetworkX dependency.

An internal mirror gate can share a stage's output. That connection remains a
bias/control fact but cannot manufacture a transfer around the whole stage.
Actual output-to-signal-input returns, including a one-stage feedback loop,
remain eligible. Every result carries unresolved electrical interpretation.
An all-digital recurrence is still a topology result, not an inferred oscillator
or state machine. Library state uses its own reviewed contract.

## Coupling modes and sources

| Witness | DC graph | AC graph |
| --- | --- | --- |
| Same represented net | Direct interface edge | Direct interface edge |
| Resistor | Attachment with unresolved impedance/loading | Same |
| Capacitor | Excluded | Attachment under a nonzero-frequency abstraction |
| Numeric independent source | Crossed only for DC=0 | Crossed only for zero or absent AC excitation; DC offset retained |
| Controlled parallel MOS channel | Crossed only when conducting under the supplied binary model | Same ideal topology condition |
| Unknown source/control | Explicit unresolved boundary | Explicit unresolved boundary |

Numeric source interpretation belongs to `power_domains`, shared with the graph.
Besides a scalar `dc`/`source` value, it accepts exact constant `DC value` and
optional `AC magnitude [phase]` clauses in either order within canonical's
retained source field. Duplicate clauses, symbolic operands, transient waveform
tails and ambiguous combined fields remain unresolved. Source devices and both
net identities survive every edge; no canonical net is merged. This bounded
interpretation closes the real RL fixture's DC probe return while excluding its
excited AC probe. Passive compensation can independently form other AC routes.

`max_passive_hops`, `max_edges`, `max_stages` and answer-count limits are visible.
`truncated`, `depth_limited`, `graph_incomplete` and graph issues prevent an empty
bounded answer from becoming an exhaustive absence claim. Projection currently
covers supported amplifier, logic, source-output, native voltage-controlled
transfer and rail-device interfaces;
other tags remain available through `relations` and `typed_paths`.

Defaults are eight passive hops, 10,000 edges, twelve stages per cycle and 256
cycle candidates. The Analog-DB survey motivated the modest hop/count increase:
four hops truncated seven bindings, and one entry has 200 distinct complete AC
cycle witnesses. More circuit complexity can still reach these limits.

The saved-analysis inspector exposes every bound, for example:

```sh
../.venv/bin/python examples/inspect_pipeline.py --load-analysis analysis.json \
  --mode ac --max-passive-hops 8 --max-edges 10000 \
  --max-stages 12 --max-cycles 256
```

Its `query_status` reports `partial` with the reached graph, cycle-count or
cycle-length limits, or `complete_within_projected_interfaces`. The latter
means enumeration finished over represented interfaces; it never means the
whole circuit or its electrical behavior is understood. Interface/projection
issues remain in `stage_graph.issues` even when enumeration finishes.

## Common-mode interpretation and source evidence

`common_mode_controls` joins a represented two-branch resistive sensor to an
error stage, its comparison input, control output and any reached stage controls.
It reports a closed candidate only when a compatible cycle contains the actual
sensing return and actuation. A supplied loop query must match the exact graph
digest. Resistor equality or averaging is never inferred from symmetric names.

The available continuous-CMFB DUT exposes its two sensed nets, comparison against
`vref` and control output, but contains no enclosing actuator. The LDO fixtures
expose actual return paths, the ring VCO exposes a five-stage recurrence, and the
Infineon ADC's C0/C1/C2/C4 appear only in the AC projection. These are different
useful questions; none establishes a functioning closed-loop controller.

Standalone controls in `scripts/stage_graph_controls.py` include an independent
reachability oracle for all 512 directed graphs on three vertices, ownership
counterexamples, DC/AC separation, source identity, renaming and saved queries
that do not rerun recognition. Authored stage tags exercise the query algorithm
only; they are not recognition evidence for an electrical circuit.
