# Local supply and device evidence

`discover_power_domains(circuit)` answers a question before Boolean recognition:
which represented terminals, channel paths, source constraints and reviewed
interfaces support local reference pairs? It needs no manually labelled bias
inputs or global `vdd_nets`/`vss_nets`. It does not change the decomposition
pipeline's declared rails or assert that a discovered pair is powered.

The distinction matters in mixed analog/digital circuits. A differential input's
tail, a clamp's intermediate return and a floating supply can all be source
roots. Returning one undifferentiated list of “supplies” would turn useful
connectivity into incorrect functional claims. This query retains the exact
predicate and its authority on each observation.

## Use the evidence

```python
from netlist_decomposition.power_domains import discover_power_domains

power = discover_power_domains(circuit)
for pair in power.pairs:
    print(pair.high, pair.low, pair.basis, pair.authority)
    print(pair.witnesses, pair.voltage, pair.voltage_witnesses)
    for path in pair.channel_paths:
        print(path.polarity, path.devices, path.root, path.endpoint_basis)
```

The immutable `PowerDomainEvidence` contains device terminal/capability facts,
numeric source constraints, source-root pairs, exact interface bindings and
unresolved issues. `to_dict()` produces ordinary serializable data.
`validate_power_evidence(circuit, evidence)` rejects stale or different canonical
scopes using the complete circuit digest. It checks identity, not the semantic
truth of arbitrary externally supplied evidence; a digest is not authentication.

| Evidence | Exact claim | What remains unresolved |
| --- | --- | --- |
| `opposite_polarity_common_drain_sources` | A represented PMOS and NMOS share a drain; their distinct oriented source nets are retained as `high`/`low` roots | Whether either root is a supply, current input, switched node or analog signal |
| `opposite_polarity_oriented_channel_paths` | Opposite-polarity paths start at a common drain and follow literal same-polarity drain-to-source channels to distinct roots | Simultaneous conduction, current direction, bias and supply intent |
| `reviewed_cell_power_interface` | An exact caller-reviewed cell interface declares channel high/return and separate body/isolation roles | Whether the represented instance is powered or within model limits |
| `VoltageConstraint` | A primitive independent source has an exact numeric canonical DC value between its positive and negative terminals | Whether it supplies power; expressions and waveform behavior |

`high` and `low` on topology rows name the PMOS and NMOS path sides. They do not
claim actual voltage ordering. `authority="topology_only"` makes that explicit.
`voltage_order` means independent numeric source constraints establish a
positive relative voltage; it still does not mean valid logic power. Zero or
negative relative voltage yields `contradicted_voltage_order`, including on
otherwise declared power interfaces. `declared_interface` retains independent
port authority and may additionally carry a numeric voltage.

Channel paths terminate at a declared boundary, a source/body tie, or an
unresolved endpoint. Explicit source/body ties use `source_body_tie`; an absent
body uses the [B=S convention](body-well-interfaces.md) and the distinct
`implicit_source_body_tie` basis. These are stopping predicates, not supply labels. The
default depth is four devices and the per-start path limit is 128; any exceeded
bound produces `incomplete_channel_path_search`. Cycles cannot become complete
reference paths. Every emitted path remains exact even if enumeration is cut.

## Independent source and library evidence

Numeric DC constraints compose through series sources without merging nets or
assuming a particular ground name. A 5 V source from `boot` to `switch`
establishes `V(boot)-V(switch)=5` even when neither node is grounded. A zero-volt
current probe remains a source witness, not an unconditional wire. Contradictory
source loops invalidate relative-voltage conclusions throughout that connected
source component and are reported explicitly.

The query reads canonical `dc` or a single numeric `source` parameter. It accepts
bounded decimal/scientific values and the explicit SPICE scale suffixes T, G,
MEG, K, M, U, N, P and F; M means milli. Exact rational arithmetic preserves
small local offsets on a large common mode. It does not parse raw source syntax,
evaluate parameter expressions, interpret AC-only sources or simulate waveforms.
More than 128 characters or a decimal exponent magnitude above 300 is outside
this bounded numeric reader. Such a source remains an unresolved source fact.

`PowerInterface` describes exact channel port pairs and separate high-body,
low-body and isolation ports. It binds an exact root definition or a named cell
occurrence interface. Incomplete, repeated or positional pins and shorted channel
port pairs do not produce interface pair claims. Cell names identify an explicit
reviewed contract; spelling does not infer any function or power role.

Existing reviewed logic-library contracts can supply independent port authority:

```python
from netlist_decomposition.power_domains import power_interface_from_logic_contract

interfaces = tuple(power_interface_from_logic_contract(c)
                   for c in library_profile.contracts)
power = discover_power_domains(circuit, interfaces=interfaces)
```

The helper uses declared unique channel roles and never consumes a recognized
gate. Ambiguous aggregate multi-domain contracts require explicitly paired
interfaces; intersecting body sets or making Cartesian products would invent
domain relationships. This avoids a gate → assumed supplies → gate proof cycle.

## CMOS, DMOS and isolation

`device_capabilities` preserves every represented terminal and model identity.
A canonical `nmos`/`pmos` named D/G/S interface with valid optional B/PW/NW
establishes polarity and terminal roles; it does not qualify a device as an
ideal CMOS switch. An absent B automatically uses S as effective body, with
explicit provenance; B, PW and NW remain distinct when present. Named
models remain `unprofiled_model_behavior` until an exact reviewed technology
profile applies. Extra or ambiguous terminals remain unresolved instead of being
silently discarded.

`DeviceCapabilityProfile` supplies an exact identity, canonical type, polarity,
technology family, complete terminal-role map, provenance, channel abstraction
and optional relative voltage limits. Every model, source-type and wrapper
identity must agree, and the physical named pin set must match exactly. A profile
can preserve body, separate P-well/N-well, generic well, substrate, isolation,
thermal-junction and thermal-case roles. A matched three-terminal or thermal
VDMOS profile uses S as its effective body without inventing a fourth physical
terminal. A DMOS profile may specify oriented channel behavior; it
cannot authorize the existing ideal bidirectional CMOS abstraction. Limits are
retained profile authority, not an operating-point verification.

This slice provides the data contract and authored DMOS controls. It does not
ship a qualified foundry DMOS profile or establish that a discrete VDMOS circuit
is an integrated BCD design. Actual technology qualification needs source/model
authority and electrical checks beyond these connectivity queries.

## Observed usability

The standalone controls retain prospective expectations under
`evaluation/fixtures/power-evidence/` and source evidence under
`evaluation/runs/2026-10-05-domain-iteration/power-evidence/`. They inspect seven
existing real scopes without passing their corpus rail labels to this query.

| Circuit | Automatically visible evidence | Boundary retained |
| --- | --- | --- |
| SKY130 `refgen_ls` | `vcc_io`/`vgnd` source-root pair | No source voltage or power interface is invented |
| SKY130 `pwrdet_lshv2hv_0` | `vpwrin`/`vgnd`, `vpwrout`/`vgnd`, and exact paths through internal clamp roots | `net_130` and `net_158` direct roots remain topology, not additional claimed supplies |
| SKY130 `amx_ls_bkp` | `vhv`/`vgnd` plus the `net77` branch path | Internal switching node stays distinguishable |
| Infineon vcomp amplifier | `inh_hsup`/`inh_lsup`, current-input roots and distinct `inh_bulk_n`/`inh_bulk_p` body attachments | Boundary current input is not relabelled a return rail |
| Infineon bandgap | Direct and extended source-root paths, including `inh_hsupanalog`/`inh_lsup` | Internal analog roots and opaque leaves remain visible |
| SKY130 RL open interface | The input tail extends through XM5 to expose `vdd`/`vss` channel paths | External bias and absent source values stay unresolved |
| SKY130 RL parent fixture | Separate `vdd`/`gnd` and `vdd1`/`gnd` path relations; the numeric zero-volt probe is preserved | Symbolic Vdd/Vb/Vref source expressions remain unresolved |

These outcomes improve inspectability and remove per-circuit role labels from
the query. They do not establish circuit-family classification, powered logic,
safe level translation or analog operating equivalence. Independent reviewers
can challenge each result through its literal member and terminal witnesses.
