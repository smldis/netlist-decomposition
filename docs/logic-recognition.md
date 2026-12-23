# Combinational logic and partial HDL export

`netlist_decomposition.logic` recognizes local Boolean functions in canonical
connectivity and exports supported combinational islands as synthesizable
Verilog. Recognition has two evidence paths: exhaustive static CMOS switch
connectivity, and explicit contracts for known library cells. A suggestive cell,
instance or net name never establishes a Boolean function.

The output is a **binary, static abstraction**. Inputs are assumed to take valid
rail levels, declared high/return supplies are powered, and MOS channels are
ideal switches. Thresholds, analog gain, drive strength, timing, hazards,
power-up and unknown external loading are not established. Partial HDL describes
the recognized islands with explicit cut inputs; it is not a replacement model
for the entire analog circuit.

## Public API

```python
from netlist_decomposition.logic import (
    recognize_logic, export_combinational_verilog, evaluate_logic,
)

result = recognize_logic(circuit, vdd_nets={"VDD"}, vss_nets={"VSS"})
artifact = export_combinational_verilog(result, module_name="recognized_logic")
print(artifact.verilog)
print(artifact.net_identifiers)  # (original canonical net, safe HDL identifier)
print(artifact.remainder)        # devices outside the exported abstraction
print(artifact.boundaries)       # external/cut inputs and unresolved attachments
```

The frozen dataclasses retain immutable tuples/frozensets:

| Type | Contents |
| --- | --- |
| `LogicOutput` | Output pin or net, binary truth table |
| `LogicCellContract` | Exact cell identity, physical pin order, input/output/power roles, separate channel-supply roles, tables, provenance and optional definition digest |
| `LogicDependency` | Transitive child-cell identity, evidence basis, provenance and definition digest |
| `LogicGate` | Local function, device membership, ordered inputs, outputs/tables, power/body nets, separate channel-supply nets, evidence basis and provenance |
| `LogicResult` | Gates, circuit pins, boundaries, issues, unresolved devices, configured bounds and assumptions |
| `HDLExport` | Verilog, reversible net mapping, ports, included/excluded gates, islands, remainder, boundaries, issues and coverage flag |

`LogicResult.to_dict()` and `HDLExport.to_dict()` provide fresh JSON-compatible
representations. Tables list rows in binary order with the **first input as the
most significant bit**: a two-input NAND is `(1, 1, 1, 0)`. There is no expression
`eval`, logic-string parser, or automatic interpretation of arbitrary Liberty or
Verilog source.

## Static CMOS evidence

The bounded recognizer accepts canonical `nmos` and `pmos` devices with exactly
one nonempty D/G/S binding, valid optional B/PW/NW and distinct channel endpoints.
An absent B uses S under the [body-interface convention](body-well-interfaces.md);
explicit B and independent wells retain their own bindings. A mapped MOS
wrapper is supported only through that explicit canonical polarity/interface;
an unknown model or generic `mosfet` supplies no polarity proof. Every NMOS body
must reach a declared return rail and every PMOS body a declared high rail.
Body and source rail nets can differ, as with separate library well pins.
Effective body provenance accompanies local gates. Exposed PW/NW permit local
channel-table evidence but add `unproved_well_domain`, excluding those gates
from HDL and qualified driver composition until corresponding authority exists.

For every potential output, the recognizer collects the complete same-polarity
channel components until they reach declared rails. High and return rail sets
must be disjoint. Pull-up and pull-down components meet only at the proposed
output; internal diffusion nodes are private, with no port, gate, body, unknown
device or other external attachment. Dangling branches and networks reaching
the wrong rail are rejected. Output/internal feedback cannot become an input to
the same local gate.

For each binary input valuation, exactly one network must connect the output to
its corresponding rail. Simultaneous pull-up/down conduction and floating
outputs reject that function. The result can therefore describe INV, NAND, NOR,
or a more complex truth table such as AOI21 without a topology-name template.
Gate inputs tied to a declared rail are evaluated as constants. Multigate
combinations are retained as interconnected local gates.

Channel traversal is **undirected** in this digital ideal-switch abstraction.
Published SKY130 cell SPICE uses both source/drain orientations. Reversing a
channel declaration does not change this Boolean proof. This does not change
the oriented source/drain contracts of analog stacks, current paths or stages.
Static input ordering follows canonical occurrence order, preserving truth-row
meaning under arbitrary device/net renaming; general device-permutation
invariance is not claimed.

Defaults are at most six distinct inputs and 32 devices per local channel cone.
Callers may choose bounds up to twelve inputs and 256 devices. Exceeding a bound
retains an explicit unresolved issue rather than a partial truth table. The
limits describe exhaustive local exploration, not a bound on circuit size.

`resolve_logic_blocks(graph, blocks)` is the static-only decomposition hook.
It skips an ambiguous/overlapping rail declaration so that unrelated analog
decomposition can continue; the explicit logic API rejects that power context.
Its `logic_gate` tags state `scope=local_channel_network` and retain ordered
input/output nets and truth tables. Local inverter functions can remain useful
inside a feedback circuit, so such local evidence survives while
`hdl_eligible=false` marks gates excluded by output-load, driver or cycle checks.
The tag does not imply that every connected signal actually carries a digital
waveform, or establish a shutdown/enable interpretation.

## Explicit library contracts and verified definitions

Cell identity and pin roles are an explicit, reusable library contract. They are
not manual per-instance bias annotations. Every physical pin must be assigned
exactly once as input, output, high supply/body, or return supply/body. Missing,
duplicate, unknown and power-mismatched interfaces are rejected. Positional
black boxes use canonical `@1`, `@2`, ... pins and the contract's complete
physical pin order; named instances
must match its exact pin set. Contract and canonical names are case-sensitive.

For a caller-approved external library function:

```python
from netlist_decomposition.logic import LogicCellContract, LogicOutput

contract = LogicCellContract(
    cell="reviewed_cell_name",
    pins=("A", "B", "Y", "VDD", "VSS"),
    inputs=("A", "B"),
    outputs=(LogicOutput("Y", (1, 1, 1, 0)),),
    high_pins=("VDD",), low_pins=("VSS",),
    provenance="Reviewed source URL/revision and pin/function evidence",
)
result = recognize_logic(circuit, vdd_nets={"VDD"}, vss_nets={"VSS"},
                         library=(contract,))
```

An external contract is an explicit caller assertion, labelled
`approved_library_contract`; its presence is not automatic source validation.
When the implementation is available, verify the actual definition:

```python
from netlist_decomposition.logic import verify_logic_cell

contract = verify_logic_cell(
    definition,
    inputs=("A",), outputs=("Y",),
    high_pins=("VPWR", "VPB"), low_pins=("VGND", "VNB"),
    provenance="Source URL, pinned revision and extraction evidence",
)
result = recognize_logic(circuit, vdd_nets=high_rails, vss_nets=return_rails,
                         library=(contract,), definitions=(definition,))
```

`verify_logic_cell` requires complete supported combinational coverage of the
definition, validates the declared directions, derives each output table by
exhaustive network evaluation, and records a SHA-256 of the canonical definition.
Recognition checks both the digest and the rederived Boolean function; a caller
cannot change a table while keeping a matching hash and obtain a verified label.
Repeated occurrences reuse per-call verification. Child definitions may be
verified first and supplied with their contracts, allowing BUF and other
hierarchical combinations. Recursive hierarchy cannot justify its own function.

Child contract identities, evidence bases, provenance and definition digests
survive in immutable transitive `dependencies`. A parent depending on an
approved external child is labelled `conditional_verified_definition`, even
when its own complete wiring and table have been verified. A parent's source
provenance cannot replace or hide that child authority. Pure verified child
definitions retain `verified_definition` with their dependency evidence.

Instance identity and hierarchy remain intact: one recognized cell occurrence
has that instance as its member and retains the original cell identity. Missing,
changed, incompletely recognized, or function-mismatched definitions remain
unresolved. A supplied definition requires a verified contract; it cannot be
silently overridden by an external-function assertion. Parameterized definitions
and occurrence overrides are outside this fixed-function slice and are rejected.

The reusable [library profile API](control-drivers.md) saves these definitions,
contracts and source lineage together, then rederives the contracts on loading.

## Channel supplies and domain composition

`LogicCellContract.channel_high_pins` / `channel_low_pins` and the corresponding
`LogicGate.channel_high_nets` / `channel_low_nets` distinguish channel supplies
from body/well connections. Verified definitions derive these roles from their
implementation, including child gates, and reject changed supplied roles.
Caller-approved external contracts may assert the roles explicitly with their
existing authority. Empty legacy roles can establish a domain only when each
complete high/low power set collapses to one net; verified definitions instead
recover the roles from their wiring.

`channel_supply_nets(gate)` returns a unique `(high, return)` pair or `None`.
Actual output dependencies may compose only across equal proved pairs. A
different or unproved pair records `unproved_power_domain_crossing` and excludes
the receiving gate from export/evaluation while retaining its local function.
Equal multi-rail sets or a shared well alone cannot establish a channel domain.
An explicit local floating pair can support its own conditional Boolean island;
its voltage relative to another domain and its powered state are not inferred.

Static cones reaching multiple channel supplies record
`multiple_channel_supply_nets`; using a foreign declared rail as a local
constant records `foreign_domain_rail_input`. Both prevent export of that local
function. Separate well pins on otherwise equal channel pairs remain valid.
The [BCD exploration](bcd-exploration.md) provides source witnesses and controls.
This boundary check does not recognize level transfer or infer floating rails.

## Export boundaries

Known logic inputs and represented MOS gate terminals are recognized output
loads. A resistor, unknown cell pin, transistor channel or other attachment
without approved input-only behavior makes that local output ineligible for
Boolean export. The local channel-function evidence remains available, alongside
the reason the surrounding net cannot yet be exported.

Combinational cycles and multiple logic drivers exclude the involved gates.
Cycle checks derive actual dependencies separately for every output from its
exhaustive truth table, including tied-pin bindings and irrelevant inputs.
For example, a dual inverter with its second input connected to its first
output remains an acyclic buffer, rather than being rejected merely because
one cell instance has a self-connected terminal. A cell with a genuinely cyclic
output is excluded as a whole in this slice; other cells remain eligible.
Independent islands remain exportable. A downstream accepted gate can still be
exported with a rejected upstream net as an explicit `omitted_driver_input`;
no upstream value is invented. Every accepted gate output is an observation
port, including internal outputs within an island. This avoids hiding useful
bindings while keeping one deterministic module for all accepted islands.

All signal names become generated `n0`, `n1`, ... identifiers. Original names
appear only in the separate mapping, so arbitrary characters or embedded
newlines cannot inject HDL statements or comments. A requested module name must
be a nonreserved Verilog/SystemVerilog identifier. The emitted Verilog contains continuous
assignments of the exhaustive truth functions, with no latches, clocks,
tri-state drivers or technology-cell dependencies.

`require_complete=True` refuses exports with unrecognized devices or excluded
gates. `complete=True` means represented-device coverage under the stated
Boolean assumptions, not electrical equivalence. An empty/no-output selection
raises `LogicExportError` instead of producing an empty placeholder module.
`evaluate_logic(result, values)` evaluates the same exportable islands after
checking every boundary input has an integer binary value.

## Verification and sources

The standalone `scripts/logic_controls.py` uses authored expected Boolean
functions, a separate undirected union-find switch oracle, mutation controls,
renaming and source/drain reversal. It checks known/named/positional library
interfaces, definition identity and actual function, incomplete bodies,
conditional tails, internal loading, cycles, multiple drivers, partial cuts,
multi-output cells, constants and unsafe names. With Icarus available it compiles
and executes each exported truth table independently:

```sh
../.venv/bin/python scripts/logic_controls.py \
  --iverilog /path/to/iverilog --vvp /path/to/vvp --output /tmp/logic-controls.json
```

Compiler unavailability is reported explicitly; Python truth checks alone do
not establish HDL compilation. This workflow does not invoke pytest, the OTA
verifier, or an analog simulator. Root-owned corpus/source evidence records real
cell checks separately from authored controls.

The explicit contract/function distinction follows the source library's
separate interface and functional representations. Primary references include
the [SkyWater INV functional model](https://github.com/google/skywater-pdk-libs-sky130_fd_sc_hd/blob/main/cells/inv/sky130_fd_sc_hd__inv.functional.v),
[NAND2 functional model](https://github.com/google/skywater-pdk-libs-sky130_fd_sc_hd/blob/main/cells/nand2/sky130_fd_sc_hd__nand2.functional.v),
and [Yosys cell-library guidance](https://yosyshq.readthedocs.io/projects/yosys/en/latest/using_yosys/synthesis/cell_libs.html).
Module keyword handling was cross-checked against the
[Icarus compiler keyword inventory](https://github.com/steveicarus/iverilog/blob/master/lexor_keyword.gperf).
These references explain library representation; the recognition guarantees
above come from this implementation's explicit graph predicates and exhaustive
binary checks, not an assertion that those projects certify the recognizer.
