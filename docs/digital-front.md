# Recognizing known digital cells before analog matching

Evaluation and research record paths below refer to local, unshipped evidence.
See [local evaluation and publication](local-evaluation.md).

The digital front pass identifies exact reviewed library occurrences before
analog rules run. It retains the full original scope for Boolean qualification
and replaces each matched occurrence's type with an inert digital boundary in
the analog matcher view. Every physical pin, parameter, black-box identity,
occurrence name and net remains represented. Unknown occurrences remain intact.

This makes library knowledge useful at the entry point without flattening away
cell ownership or hiding boundary loading. It does not infer cells from name
prefixes or regroup flattened devices into a guessed standard-cell occurrence.
Transistor-level static CMOS recognition still handles the residual scope.

```python
from netlist_decomposition import analyze_circuit
from netlist_decomposition.library_profiles import build_sky130_profile
from netlist_decomposition.sequential import build_sky130_sequential_library

profile = build_sky130_profile("evaluation/fixtures/logic-library")
state = build_sky130_sequential_library(
    "evaluation/runs/2026-10-05-pipeline-expansion/digital/upstream")
analysis = analyze_circuit(
    circuit, vdd_nets=("vdd",), vss_nets=("vss",),
    library=profile.contracts, definitions=profile.definitions,
    sequential_library=state)
front = analysis.digital_front
```

`prepare_digital_front` is also a standalone query. Its immutable result keeps
`original_circuit`, `analog_circuit`, both digests, `library_result`,
`complete_logic`, a bound `control_view`, separate `sequential` evidence,
`cells`, exact occurrence `correspondence`, and unknown `remainder`.
`digital_front_candidates` supplies the `known_digital_cell` boundary tags.
The engine consumes `graph.preidentified_logic` so its Boolean stage reuses the
complete original-scope result. Loading and supply comparisons see the original
ports, including ports on the now-inert analog boundaries.

The first pass disables residual transistor search. Verifying a declared
library function against its exact canonical definition can still inspect that
separate definition's transistors. The complete pass then combines library and
residual static functions and applies the existing output-loading, recurrence,
multiple-driver and power-domain checks. Known-cell ownership does not guarantee
that every output qualifies for composed Boolean HDL.

Known state cells stay separate from combinational functions. Their reviewed
clock, data and asynchronous-control terminals produce explicit `LogicInputLoad`
contracts. These retain the exact physical terminal labels, occurrence, cell,
channel supply pair and provenance. They allow ordinary Boolean outputs to
recognize known state inputs as input-only loads. An output or power terminal
shorted onto the same net invalidates the input-only interpretation. A distinct
receiver channel domain blocks direct Boolean qualification. State outputs never
become combinational functions or automatically binary external controls.

Source-backed contracts rederive their function from the supplied exact
definition; an inconsistent table or definition cannot mask an occurrence.
Caller-approved external contracts remain explicit authority with provenance.
An exact cell type or generic `subcircuit` with its matching `BlackBox` identity is accepted; conflicting concrete/native types abstain. Exact named and ordinal positional interfaces are accepted; malformed ports,
unknown cell names, instance overrides and unproved power roles abstain.
`validate_digital_front` checks bound scope, control evidence, ownership,
correspondence, unknown remainder, and lossless physical projection. These
content checks do not authenticate the author of an externally supplied contract.

Technology projections retain additional qualification boundaries. Distinct
PW/NW or declared ancillary substrate/isolation roles allow inspectable local
channel topology but block Boolean export and driver propagation until their
operating authority is available. `technology_channel_behavior` other than
`ideal_bidirectional` also prevents a local topology table from supplying its own
channel-behavior authority.

The 2026-10-05 focused run passes 55 controls, including four pinned SkyWater
combinational profiles, separate pinned state cells, primitive remainder, unsafe
loads, altered function/interface/power contracts, state input-only loads,
domain crossing, default engine integration and saved-analysis round trips.
The existing logic, driver and body suites pass 352, 99 and 87 controls. Evidence:
frontend run (local record: `../evaluation/runs/2026-10-05-pipeline-expansion/digital/front/evidence.json`).

This slice identifies preserved hierarchical cells. Keeping those boundaries
through extraction is still necessary; it cannot reconstruct an erased library
occurrence merely from flattened names. HDL remains separate qualified
combinational and state islands, with explicit unknown remainder.
