# Native voltage-controlled transfer interfaces

Evaluation and research record paths below refer to local, unshipped evidence.
See [local evaluation and publication](local-evaluation.md).

`voltage_controlled_transfer` retains the exact control and output pairs of a
canonical `vcvs` or `vccs` (native SPICE E/G). The source must have four complete,
unambiguous terminals `cp`, `cn`, `p`, `n`, distinct nets within each pair, and
one nonempty gain literal. An exactly numeric zero gain is excluded. Opaque
models, polynomial interfaces and arbitrary B-source expressions are excluded.

| Evidence | Retained interpretation |
| --- | --- |
| `in_1`, `in_2` | Positive/negative voltage-control terminals |
| `out_1`, `out_2` | Positive/negative source-output terminals |
| `source_type` | `vcvs` or `vccs` |
| `output_quantity` | Voltage or current, respectively |
| `gain_literal` | Original coefficient, including unresolved symbolic values |
| `operation` | `unresolved` |

The source is the tag's sole member. Full terminal pairs survive even when a
terminal is a declared rail. `measurement_candidates` offers
`controlled_source_response`, preserving those bindings, gain/units, load,
reference, polarity and operating context as review requirements. A current
output must not be treated as voltage gain without its external load.

`build_stage_graph` projects the nonrail control and output terminals as a
directed interface. It does not solve the gain expression, establish its sign,
recover extra dependencies inside an expression, or infer transistor bandwidth,
state or clocked applicability. Symbolic coefficients can be zero under a
chosen parameter binding; the relation therefore remains conditional. Missing
or rail-only graph interfaces remain visible as projection issues.

This addresses the Analog-DB ideal fully differential amplifier, servo CMFB,
ideal PGA and mixed transistor/behavioral SRMC examples. It is a narrower
contract than interpreting general behavioral models; model-family interfaces
and HBT support are separate work. See the
scoped gap-fix evidence (local record: `../evaluation/analog-db-gap-fixes-2026-10-05/README.md`).
