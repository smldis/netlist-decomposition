# Reviewed state cells and partial HDL

Evaluation and research record paths below refer to local, unshipped evidence.
See [local evaluation and publication](local-evaluation.md).

The sequential slice recognizes exact reviewed library interfaces and evaluates
bounded one-bit state contracts. It supports a positive-edge D flip-flop and an
active-high transparent D latch, with optional explicit asynchronous reset/set.
It does not infer a functional latch from an arbitrary transistor recurrence.

```python
from netlist_decomposition.sequential import (
    build_sky130_sequential_library, recognize_sequential,
    step_sequential, export_sequential_verilog,
)

library = build_sky130_sequential_library(
    "evaluation/runs/2026-10-05-pipeline-expansion/digital/upstream")
state = recognize_sequential(circuit, library=library,
                             vdd_nets=("vdd",), vss_nets=("vss",))
cell = state.cells[0]
transition = step_sequential(
    cell, None, {"clock": 0}, {"clock": 1, "data": 1, "reset_b": 1})
hdl = export_sequential_verilog(state)
```

Instance queries use actual connected net names; direct contract queries use
formal pin names. A transition records before/after state, status, event and
output. Unknown initial state stays unknown until capture, transparency or an
asynchronous control justifies a value. Inactive sampling holds the prior state
without requiring known data. Required unknown clock/reset/set or sampled data
remains invalid/unresolved. Simultaneous active reset and set is invalid. Values
must be exact integer 0/1; strings `x`/`z`, missing values and Python booleans do
not become guessed binary values.

The current pinned helper provides:

| Exact cell | State contract | Physical power/body roles |
| --- | --- | --- |
| `sky130_fd_sc_hd__dfrtp_1` | Positive CLK edge captures D; active-low RESET_B asynchronously clears Q | VPWR/VPB high; VGND/VNB return; VPWR/VGND channel pair |
| `sky130_fd_sc_hd__dlxtp_1` | GATE=1 passes D; GATE=0 holds Q | Same explicit channel and body roles |

The six reviewed SPICE, functional Verilog and UDP source files are byte-pinned
to SkyWater revision `ac7fb61f06e6470b94e8afdf7c25268f62fbd7b1`.
[Upstream library](https://github.com/google/skywater-pdk-libs-sky130_fd_sc_hd/tree/ac7fb61f06e6470b94e8afdf7c25268f62fbd7b1)
and local manifest (local record: `../evaluation/runs/2026-10-05-pipeline-expansion/digital/upstream/sources.json`)
retain provenance. The helper checks every hash and downloads nothing. Another
caller-supplied contract is explicit reviewed authority, not authenticated by a
cell-name spelling. An exact cell type or generic `subcircuit` with its matching `BlackBox` identity is accepted; conflicting concrete/native types abstain. Exact named and ordinal positional interfaces are supported;
instance parameter overrides, missing/empty pins or unproved power/body roles
abstain.

`export_sequential_verilog` emits simulation-oriented behavioral state islands
with exact interface mapping and unknown initial state. DFF edge tracking rejects
ambiguous X/Z edges; latches retain state when closed. Unknown remainder makes
export partial, and `require_complete=True` rejects partial export. Unsafe
output attachments, multiple state drivers, self-driven clock/reset/set and
unproved state-to-state domain transfers prevent the affected island from being
exported. Recognized state input-only loads and literal MOS gate loads are
retained; arbitrary opaque loads remain unresolved. Combinational and state HDL
are currently separate exports, with explicit cut interfaces rather than an
implicit whole mixed circuit.

The independent oracle compiles the pinned upstream functional modules/UDPs and
the generated HDL together using Icarus. It checks all 32 binary combinations of
prior state, prior/current clock, data and reset for the DFF, and all eight
prior-state/gate/data combinations for the latch. Initialization and data changes
are settled separately before each observed event. Expected rows were frozen in
advance and the Python transition function is checked independently. The focused
run passes 187 controls, including all 40 upstream/generated rows, unknown-state
cases, invalid controls, interface/power negatives, partial HDL, positional state
chains and domain crossing.
Evidence (local record: `../evaluation/runs/2026-10-05-pipeline-expansion/digital/sequential/evidence.json`)
contains the generated modules, benches and compiler/runtime records.

Qualification covers binary settled state transitions. It does not establish
full four-state equality with upstream pessimism-reduction tables, transistor
correctness, metastability, setup/hold, simultaneous data/clock races, delays,
power sequencing, analog startup or clock-domain synchronization. The exported
behavior is inspectable partial HDL and carries those assumptions.
