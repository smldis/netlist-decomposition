# Opaque device contracts in TOML

`load_technology` and `resolve_technology` let supported wrapped device families
participate in the pipeline through their **declared external interfaces**.
Resolution never reads or expands a wrapper's implementation. The registry
adapts canonical's existing named/positional interfaces and the existing device
capability profiles; it does not add another connectivity engine.

The registry is technology/library knowledge reused across occurrences. It is
not a request for manual per-instance current-input or bias annotations.

```python
from netlist_decomposition.technology import load_technology, resolve_technology
from netlist_decomposition.analysis import analyze_circuit, save_analysis

registry = load_technology("examples/technology/sky130-passives.toml")
resolution = resolve_technology(circuit, registry)
for binding in resolution.bindings:
    print(binding.device, binding.kind, binding.terminals)
for issue in resolution.issues:
    print(issue.device, issue.code, issue.detail)

# The optional consumer retains literal and functional views in one snapshot.
analysis = analyze_circuit(circuit, technology=registry,
                           vdd_nets=("vdd",), vss_nets=("vss",))
save_analysis(analysis, "resolved-analysis.json")
```

`decompose(circuit, technology=registry)` also accepts the registry or its TOML
path. Its tags concern the explicit functional projection; use `analyze_circuit`
when literal bindings and preparation authority must travel with those tags.
Without a registry the existing canonical input contract is unchanged.

## Exact signatures and separate contacts

A minimal reusable contract is:

```toml
schema_version = 1
name = "Reviewed process interfaces"

[[devices]]
identity = "isolated_n"
variant = "independent_body_regions"
kind = "mos"
polarity = "n"
family = "cmos"
channel_behavior = "unproved"
pins = ["D", "G", "S", "B", "PW", "NW", "SUB"]
roles = ["drain", "gate", "source", "body", "pwell", "nwell", "substrate"]
provenance = "Reviewed library external interface, revision and source location"
```

`pins` gives the exact ordered external signature. `roles` is a parallel array.
Identity is matched exactly against every represented model, source-type and
black-box identity. Existing canonical polarity/type cannot be contradicted.
Role names are explicit metadata: neither a device name nor a substring such as
`hv` supplies a type, voltage rating or terminal meaning.

Supported kinds are `mos`, `bjt`, `resistor`, `capacitor`, `inductor` and `diode`.
MOS requires drain/gate/source and optional body; BJT requires
collector/base/emitter. Resistors, capacitors and inductors require
positive/negative terminals, and diodes require anode/cathode. Every kind may
also declare `pwell`, `nwell`, `well`, `substrate`, `isolation`,
`thermal_junction` and `thermal_case` contacts.

Conduction/control roles are unique. Multiple physical contacts may share an
ancillary role; their individual pins and nets remain in the binding. BJT base
is not MOS body. An omitted MOS body resolves to source under the adopted
project convention; an explicit body wins, independently of PW and NW. An empty
or malformed explicit body never becomes an omitted body.

Optional terminal combinations use separate complete `variant` signatures.
Named calls match their full pin set. Positional calls match exact arity and
order; multiple matching variants require an explicit occurrence selection via
`resolve_technology(..., variants={"X1": "variant_name"})`. No pin shifts to
fill a missing terminal. `registry.external_subcircuits()` supplies the existing
canonical extraction API with ordered external signatures; identities with
multiple variants need its explicit identity-to-variant selection.

## Literal and functional evidence

`TechnologyResolution.literal_circuit` is the unchanged input.
`functional_circuit` keeps device occurrence names/order, circuit boundary,
net identities and original parameters while applying the declared types and
functional pin roles. Each `TechnologyBinding` retains **every physical external
terminal**, its role/net, authority, effective body and omitted-body basis.
This projection is for structural recognition; it is not a simulator netlist
or a claim of electrical equivalence.

Declared substrate/isolation contacts are excluded from conduction matching.
MOS uniquely bound PW/NW remain in the shared MOS view. Repeated PW/NW contacts
are retained individually as evidence rather than collapsed to one net.
Thermal DMOS retains its thermal pins. A missing or unrecognized extra pin is
never silently discarded: the occurrence stays literal with an explicit
resolution issue. Unregistered devices retain their original interpretation.

Functional parameters retain contract/family and channel authority; removed
ancillary roles are listed in `technology_ancillary_roles`. These are qualifiers,
not new connections. An excluded contact cannot silently establish a powered
Boolean domain. Local truth topology may remain visible while unproved region
or channel authority prevents stronger HDL/driver/clamp qualification.

MOS families are `cmos`, `dmos` or `unknown`; polarity is `n`, `p` or `unknown`.
DMOS remains canonical `vdmos` in the functional view and supplies its explicit
polarity through generated capability profiles. It is not remapped into an
ideal CMOS channel. Only a CMOS contract can declare `ideal_bidirectional`;
other choices are `unproved` and `oriented`. These declarations record caller
authority, not an operating-point or voltage-limit verification.

`capability_profiles` describe the exact functional interfaces for power queries.
Equivalent projected variants share coherent authority; conflicting channel
authority on an indistinguishable functional signature is rejected. Full
physical role evidence stays in each original binding. Saved hashes validate
snapshot identity, not the truth or publisher authenticity of an external
contract.

## Declared voltage limits

Optional limits record exact relative-role authority in volts:

```toml
[[devices.voltage_limits]]
positive_role = "drain"
negative_role = "source"
minimum = "0"
maximum = "20"
basis = "Authored demonstration only; replace with reviewed model authority"
```

Bounds are finite numeric strings; no rating is inferred from the cell name.
Every limit remains in the contract and binding. Generated functional capability
profiles carry limits whose roles survive the projection, including effective
MOS body. Limits involving excluded substrate or multiple region contacts remain
available against the literal binding for domain queries; they do not become
guessed functional nets. Supplying limits does not establish that they hold.

## Runnable source cases

The [SKY130 passive registry](../examples/technology/sky130-passives.toml) uses
pinned upstream external declarations: resistor `r0 r1 b` and capacitor `c0 c1`.
It resolves the RL LDO's `XRfb` conduction terminals `net2/net1` separately from
its `vss` substrate, and `XCfb` terminals `net2/vreg`. Existing passive rules then
recover the isolated `series_rc` relation. Both parent occurrences retain their
own names and source/probe boundaries. No resistance/capacitance value, hidden
parasitic network or amplifier stability is inferred.

The [authored mixed registry](../examples/technology/authored-mixed.toml) shows
independent body/wells and ancillary contacts on MOS, passive and BJT wrappers.
The [VDMOS example registry](../examples/technology/ngspice-vdmos.toml) preserves
documented N/P and thermal roles of the existing discrete power-amplifier source;
it is not a qualified integrated BCD example.

Run `scripts/technology_controls.py --output <file.json>` with the containing
ASS Python environment for the standalone interface and source observations.
The prospective scope, pinned declaration receipts and results live in
`evaluation/runs/2026-10-05-pipeline-expansion/interfaces/`.
