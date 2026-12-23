# Automatic bias provenance and dependencies

`build_bias_network` connects existing reference, mirror and current-feed
witnesses to their actual MOS gate consumers. It also retains signal-fed,
external and coupled dependencies. No per-instance bias or current-input
annotation is required. The result describes **potential terminal dependencies**,
not a solved bias point, fixed voltage/current, or exclusive circuit purpose.

```python
from netlist_decomposition.bias_networks import (
    build_bias_network, explain_bias, trace_bias, shared_bias_roots,
)

network = build_bias_network(
    analysis.circuit, analysis.tags,
    vdd_nets=analysis.vdd_nets, vss_nets=analysis.vss_nets,
)
reference = explain_bias(network, "vbn1")
consumers = trace_bias(network, "iref", direction="downstream")
shared = shared_bias_roots(network, ("net7", "net11"), max_paths=10000)
```

Net names in this example are exact identities in the previously evaluated
`heldout/adb/buf_ppsf_bs` source, not recognition hints. The network can be used
without tags: terminal observations remain available, while composed stage,
mirror and automatic tail-path witnesses require the supplied tag snapshot.
The supplied tags retain `CircuitAnalysis`'s trusted-producer boundary. Invalid
member/net references are rejected; this consumer does not rerun every rule.

## What is retained

Every supported NMOS/PMOS gate has a `BiasGateConsumer`: gate/source/drain,
effective body and its basis, independent PW/NW, all MOS drains attached to its
gate, diode references, existing witness tags and stage membership. Recognized
signal-input and reference-connected roles can coexist. A current mirror does
not turn its signal-fed diode reference into a constant bias.

The `source_follower_stage` uses its literal `input` and `follower` roles
for signal provenance and gate-to-source-output dependence. Independent review
found that accepting only the amplifier's `in_*` spelling omitted this useful
relation; the correction has a recognized three-transistor follower control.

The directed dependency graph contains these exact predicates:

| Edge | Predicate and limit |
| --- | --- |
| `gate_to_drain` | One MOS's distinct gate and drain; potential control dependence, not a transfer function. |
| `source_to_drain` | One oriented MOS's distinct source and drain; retains the reference path, without asserting conduction. |
| `source_output_control` | A source-output tag binds that MOS's source to the represented output; preserves gate-to-source-output dependence separately. |
| `resistive_coupling` | Two nonempty distinct p/n terminals of a represented primitive resistor; both directions retained, without a resistance ratio. |
| `capacitive_coupling` | Corresponding primitive capacitor attachment; explicitly excluded from default traversal. |

Independent current and voltage sources remain boundary records, never wire
edges. Unknown devices retain their incident nets as unresolved boundaries;
devices with no interface remain circuit-wide issues. Mapped technology
devices must provide a supported functional interface; names do not supply it.

An `external_current_path` boundary comes from an existing automatic
`tail_current_path` with `boundary_terminal` mechanism. A port incident to a
diode reference is separately `external_diode_reference_port`: its reference
connection is known, while the external drive and current remain unknown.
Arbitrary drain/source ports are not renamed current inputs. Signal-input,
gate-control, circuit-port and declared-supply roles are separately retained.

`BiasReferenceGroup` joins existing overlapping mirror tags with the same
ordered reference branch and source. It retains every output branch, control
net and original tag witness. This is a useful common-reference view of
already recognized mirrors, not discovery of previously missing mirrors.

## Cycles, shared roots and bounded queries

`trace_bias` supports upstream and downstream traversal with explicit edge
kinds, 1–64 hops and 1–10,000 paths. Defaults are 12 hops and 256 paths.
Supply references terminate traversal by default so a shared supply cannot
silently merge all bias lineages. Every path keeps ordered net and edge IDs,
and reports a supply, open frontier, cycle or hop bound. Either bound can set
`truncated=True`; cycle endpoints remain visible without indefinite traversal.

The graph's strongly connected components distinguish a cycle containing gate
control from other terminal coupling. Bidirectional resistor edges can form a
coupling component; that is not called regenerative feedback. A diode's G=D
identity does not create an artificial self-cycle. Capacitors and declared
rails are excluded from this default component analysis.

`shared_bias_roots` reports represented nonrail boundaries reached from at
least two requested targets, retaining which targets share each boundary.
It rejects truncated traces; callers needing partial answers can inspect
`trace_bias` directly. A closed internal dependency cycle does not acquire an
invented independent root.

`explain_bias` adds direct consumers, reference-group membership and observed
dependency classes. It always retains `fixed_bias="unproved"`. Its upstream
signal, current-boundary, source, unknown-interface, cycle and capacitive
observations are not mutually exclusive. A truncated query reports that
unexplored dependencies remain.

## Actual available circuits

| Source | Newly inspectable dependencies |
| --- | --- |
| `additional/infineon-vcomp-amplifier` | The automatically recognized `ibn_2u5_ai` current boundary remains distinct from `enable_n_mv`, `enable_p_mv`, and the internally connected `vmirrp` gate net. |
| `loadbench/SymmetricalOpAmp12` | `in2` reaches the diode reference at `intransconductancecomplementarysecondstage`, then the branch producing `innercomplementarysecondstage`; this reference retains its signal dependency. |
| `loadbench/SymmetricalOpAmp13` | The lower-reference path begins at `in2`, passes through `insourcetransconductancecomplementarysecondstage` and its intermediate branch, and contributes to the next reference/output. |
| `heldout/adb/buf_ppsf_bs` | IREF has exact consumers XNM7/XNM6/XNM5/XNM8. The net14 branch controls XPM6/XPM10, producing VBN1/VBN2 dependencies; R1/R0 then connect those nets to distinct output-device gates. Capacitor input/output attachments stay separate. |

For the buffer, a useful subset is:

```text
IREF --gate XNM6--> net14 --gate XPM6--> VBN1 --R1--> net7
                           |                            |
                           +--gate XPM10--> VBN2         XNM0.g
                                             |          |
                                             R0         source-output VOP
                                             |
                                            net8 --> XNM1.g
```

Arrows label recorded potential dependencies; this is not a current-flow or
gain diagram. VCM, source paths, body/well facts, other consumers and opposing
attachments remain in the full graph. No manual external bias declaration was
added to obtain these results.

Run the standalone authored/source controls with the ASS environment:

```sh
../.venv/bin/python scripts/bias_network_controls.py \
  --output evaluation/runs/2026-10-05-pipeline-expansion/analog
```

The prospective source hashes/roles are in that directory's `expectations.json`.
Evidence separates source expectations, renamed circuits, signal-dependent
references, external boundaries, authored cycles, bounds and capacitor
exclusion. The sources were previously evaluated; these are regression and
usability witnesses, not independent whole-circuit accuracy measurements.
