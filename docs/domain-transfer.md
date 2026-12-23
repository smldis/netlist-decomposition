# Reviewed interfaces between voltage domains

Evaluation and research record paths below refer to local, unshipped evidence.
See [local evaluation and publication](local-evaluation.md).

`qualify_domain_transfers` checks an exact preserved cell against an explicit
reviewed level-transfer contract. The contract gives its physical interface,
local input and output supply pairs, distinct body contacts, one-input Boolean
function, and reference-relative voltage requirements. Independent numeric
source evidence then establishes, contradicts or leaves each requirement
unresolved. No manual external bias label is needed.

```python
from netlist_decomposition.domain_transfer import (
    TransferRequirement, LevelTransferContract, qualify_domain_transfers,
    evaluate_domain_transfer,
)

# The library contract is reviewed reusable authority, not inferred from a
# recurrence or a cell-name substring.
result = qualify_domain_transfers(analysis, library=(reviewed_contract,))
for transfer in result.transfers:
    print(transfer.device, transfer.status, transfer.checks)
    if transfer.status == "qualified":
        print(evaluate_domain_transfer(transfer, 1))
```

The status `qualified` means that all requirements of the supplied reviewed
static contract have been established, under its declared binary-input and
loading assumptions. It does not independently verify a transistor circuit,
prove analog dynamics, or supply missing electrical ratings. A violated bound
or contradictory source component produces `contradicted`; absent sources,
unsupported waveforms/expressions, incomplete requirements and unproved output
loading produce `unresolved`. Each check retains exact pin/net roles, the
observed relative voltage and source-path witnesses.

Qualification requires positive input and output supply-range requirements. Each
body contact must have a chain of body/isolation requirements leading to a
specified supply reference; body-to-body constraints alone cannot qualify a
floating unreferenced body group. Distinct input/output return pins require an
explicit relative-offset requirement. A completeness declaration is necessary
but does not bypass those interface conditions. Separate rails can float: no
absolute ground is needed when the required relative voltages are independently
represented.

An exact cell type or generic `subcircuit` with its matching `BlackBox` identity is accepted; conflicting concrete/native types abstain. Complete named or ordinal
positional interfaces are accepted; unknown wrappers, conflicting native device
types, instance overrides, missing/empty/duplicate pins and signal/supply/body
shorts abstain with issues. Physical input/output attachments remain visible.
Only complete MOS interfaces attached exclusively through their gate are
currently accepted as output loads; other loads leave qualification unresolved.
Loading strength, capacitance and transient operation remain outside the static
contract.

The primary-source helper `build_sky130_transfer_contract(directory)` retains
`sky130_fd_sc_hd__lpflow_lsbuf_lh_isowell_tap_1`. The pinned upstream SPICE gives
`A LOWLVPWR VGND VPB VPWR X`; its functional Verilog gives a noninverting buffer.
The source exposes distinct low-voltage input power, output power and PMOS body
contacts. Those facts support a useful exact interface and function witness,
but the reviewed files do not specify a complete set of operating limits.
Consequently the built-in contract intentionally remains `unresolved`, with no
invented ratings. [Pinned upstream cell](https://github.com/google/skywater-pdk-libs-sky130_fd_sc_hd/tree/ac7fb61f06e6470b94e8afdf7c25268f62fbd7b1/cells/lpflow_lsbuf_lh_isowell_tap)
and source manifest / frozen expectations (local record: `../evaluation/runs/2026-10-05-pipeline-expansion/digital/transfer/prospective.json`)
retain the authority and limitation.

The 2026-10-05 run passes 65 controls. Authored contracts exercise automatic
qualification with floating returns, contradicted supplies/body offsets,
incomplete and disconnected body requirements, exact interface matching,
unsafe loads and stale scope. The real SKY130 interface is independently
checked against its SPICE signature, and Icarus checks both Boolean rows of the
upstream functional Verilog. Its electrical qualification remains unresolved.
Evidence (local record: `../evaluation/runs/2026-10-05-pipeline-expansion/digital/transfer/controls/evidence.json`)
separates these two kinds of evidence.

This result is a query. It does not alter global CMOS rails, promote a
cross-coupled core into a functional level shifter, insert a domain crossing into
combinational HDL, or authorize transient BCD/DMOS behavior. Startup, sequencing,
metastability, safe operating area and isolation beyond the explicit contract
remain unproved.
