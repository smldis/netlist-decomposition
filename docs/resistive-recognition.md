# Resistor loads and input coupling

These extensions retain literal resistor relationships separately from stronger
stage compositions. They extend the paper's MOS load construction; they are
not Algorithm 3 or an assertion of resistor matching, bias current or gain.

## Loads

`rail_connected_resistor` records a primitive, fully bound resistor with at
least one declared rail. The other terminal may itself be a rail; both
terminal-oriented witnesses are then retained. It records high, return or
ambiguous high/return rail membership. An ambiguous rail or rail-valued output
does not qualify as an opposite-supply stage load.

The resistor stage producer reuses supported differential input units and the
existing simple, complementary and CMFB transconductance composition. Every
unit needs a complete automatic current-feed witness; input and feed devices
must be disjoint. Every distinct output needs a resistor or qualifying MOS
load, with at least one resistor attached to the opposite supply for an input
branch. MOS loads cannot reuse input or feed devices. Pure resistor and mixed
MOS/resistor forms retain per-output witnesses, parallel loads, shared outputs
and explicit current paths. Missing one output's support prevents this stage
composition; the literal resistor facts remain.

The result is `amplification_stage_candidate` with
`recognition=automatic_current_path_resistor_load` and unresolved operation.
Existing measurement selection supplies differential response and DC transfer
options from its interfaces. `stage_resistor_attachment` separately records
resistors beside both formal and candidate stages without changing their
ownership. The existing paper and automatic MOS-only producers keep their
own predicates; this extension's complete-output requirement is explicit.

## Source coupling

`resistor_coupled_input` requires two normal, same-known-polarity MOS devices,
six distinct drain/gate/source nets, nonrail sources, and one literal resistor
between those sources. It preserves distinct inputs and outputs. Bodies need
not match. Each parallel resistor supplies a separate witness.

`resistor_coupled_input_path` records each branch's MOS, ideal-current-source or
declared-boundary current feed independently. It requires no manual bias-role
labels and does not turn an LO or other control into fixed bias. This relation
does not become an ordinary shared-source pair or, by itself, an amplifier
stage. The Gilbert mixer source example exercises that distinction.

## Explanations

```python
from netlist_decomposition import explain_pair, explain_recognition

reason = explain_pair(circuit, "M1", "M2", vdd_nets={"VDD"}, vss_nets={"VSS"})
all_inputs = explain_recognition(circuit, vdd_nets={"VDD"}, vss_nets={"VSS"})
```

The explanation API reuses the actual differential-input predicate and emitted
current-feed/stage evidence. It distinguishes rejected geometry, resistor
coupling, absent current-feed witnesses, uncomposed stages and recognized
stages. A stage must contain the queried input **unit**, not merely both device
names somewhere in a compound transconductance. Formal stages are traced back
through matching transconductance members and ordered input bindings.

`no_composed_stage_emitted` describes current rule coverage; it does not prove
that a circuit cannot amplify, or identify an unobserved reason for rejection.
The API currently explains input-to-stage promotion, not every relation kind.

Standalone controls are in `scripts/resistive_relation_controls.py` and
`scripts/explanation_controls.py`. Source expectations for the Infineon
comparator are in `evaluation/resistive-reviewed-cases.json`; the parallel
corpus also includes a resistor-loaded pair and source-degenerated mixer.
