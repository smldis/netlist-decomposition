# Library profiles and conditional control paths

The `library_profiles` and `control_drivers` modules expose reusable verified
cell definitions, exact transitive Boolean driver functions, and a bounded
logic-to-analog query. They operate on one explicit canonical `Circuit` scope.
They do not infer pin functions from names, merge flattened and hierarchical
nets, establish analog voltage levels, or assert whole-block shutdown.

## Reuse a reviewed library

```python
from netlist_decomposition.library_profiles import (
    build_sky130_profile, load_library_profile,
)

profile = build_sky130_profile("evaluation/fixtures/logic-library")
profile.save("sky130-profile.json")
profile = load_library_profile("sky130-profile.json")
```

The helper verifies four pinned SkyWater INV, BUF, NAND2 and NOR2 sources against
reviewed SHA-256 values. Canonical extraction receives explicit model types and
external d/g/s/b interfaces. Source and separate well ports retain the library's
power roles. The functions are rederived from transistor connectivity; prior
exhaustive upstream functional-Verilog comparisons are recorded in
`evaluation/runs/2026-10-04-parallel/logic-library/`.

`build_library_profile(name, definitions, interfaces, sources=...)` supports
other explicitly reviewed interfaces. Definitions are supplied in one profile;
interfaces must order child cells before parents. `CellInterface` names input,
output, high and return roles and their provenance. Loading a saved profile
reverifies definitions and rejects altered tables, identity digests or dependency
authority. A source URL/hash records provenance; a JSON file is not publisher
authentication. General profile construction does not download or infer models.

## Bind evidence once, then query

```python
from netlist_decomposition.control_drivers import (
    bind_control_logic, explain_control_driver, conditional_rail_clamps,
    ChannelModel,
)

view = bind_control_logic(
    circuit,
    library=profile.contracts, definitions=profile.definitions,
    vdd_nets=("VPWR", "VPB"), vss_nets=("VGND", "VNB"),
)
driver = explain_control_driver(view, "drive")
clamps = conditional_rail_clamps(view, channel_models=(
    ChannelModel("authored_nmos", "nmos", "Authored ideal CMOS example"),
    ChannelModel("authored_pmos", "pmos", "Authored ideal CMOS example"),
))
```

Binding recognizes once. Supplying a `LogicResult` rederives and compares it
against the exact circuit, rails, bounds and library authority; a shared circuit
name cannot validate stale connectivity or a different scope. Immutable views
retain circuit and result digests. Queries validate these digests and never
rerun recognition. `validate_control_logic` allows a saved analysis to check the
same binding. A deserializer preserves saved digests; it must not recalculate
them to bless mismatched components. This is integrity checking, not artifact
authentication.

Driver composition follows each output's actual Boolean support, including tied
inputs, rail constants and globally inessential inputs. Physical binary input
prerequisites are retained separately: an eliminated input or a qualification
cycle still blocks clamp promotion when its binary validity is unresolved. It enumerates at most
12 independent roots by default, retains the transitive gate/definition/library
authority, and reports an explicit input-bound result instead of approximation.
Only exportable gates participate. Cycles, multiple drivers, unknown output
attachments and unproved power-domain crossings remain excluded.

A `proved_from_binary_ports` result is a function of represented input ports
under the recorded powered binary assumptions. `boundary_function` retains a
useful local function with an unproved or excluded upstream driver; the VCO's
two buffers illustrate this distinction. `unresolved` means there is no usable
driver for that exact scoped net. Top-level ports with non-input-only loads are
unproved boundaries. No query infers digital operation from a control name.

## Conditional clamp claims

Clamp discovery excludes members already explained as logic. It requires known
NMOS/PMOS polarity, exactly one nonempty D/G/S with valid optional B/PW/NW,
distinct drain, gate and source, a source tied to the appropriate channel rail,
an effective body tied to its
matching supply role, and a proved control function in the same power domain.
Verified definitions derive explicit channel-power roles separately from well
roles; unequal or unproved channel rail pairs block composition. Merely placing
a well net in the high/return sets does not make it a channel supply.
An absent B automatically uses S; the clamp records the `implicit_source_tie`
assumption without adding a physical terminal. Explicit PW/NW remain separate
and yield `unproved_clamp_well_domain`; their presence currently prevents clamp
qualification. See [body and well interfaces](body-well-interfaces.md).
The analog clamp rule preserves source/drain orientation. A model, mapped
`source_type`, or wrapper identity requires explicit `ChannelModel` authority;
a DMOS-to-nmos type map alone does not supply CMOS ideal-switch semantics. This
authority check covers every named/wrapped transistor in a static control-driver
cone as well as the clamp itself. Raw driver tables retain their explicitly
conditional ideal-switch interpretation.

The returned `active_table` says when that individual channel connects its drain
node to its source rail in the ideal-switch model. All other node attachments,
MOS gate loads, same-polarity diode references and direct opposing rail channels
remain visible. These are attachment witnesses, not a newly inferred mirror
ownership partition. There is no forced-node voltage, current magnitude, complete
mirror-disable, timing or power-sequencing claim. Power-domain comparison remains
conditional on explicit rail roles and cannot establish voltage compatibility or
qualify a level shifter.

The authored fixture in `evaluation/fixtures/control-drivers/mirror_clamp.spice`
uses real verified NAND and INV definitions to produce `drive = A & B`. Its NMOS
clamp can conduct when both inputs are high. The reference current, diode,
mirror output gate and opposing PMOS remain attached to `bias`, so the result
intentionally leaves the analog operating point unresolved. Frozen expectations
are beside the fixture. This is authored integration evidence, not an additional
independently sourced circuit.

`logic_prerequisite_audit(view)` inventories exact missing body-supply,
polarity and opaque-interface facts without promoting fully specified analog
MOS devices to logic gates. The five Infineon scopes retain absent well-role
proof and unresolved helper interfaces. The ALIGN/current-starved rings remain
outside combinational interpretation; known buffer portions can still be queried.

Run the bounded structural checks with the containing ASS environment:

```sh
../.venv/bin/python scripts/control_driver_controls.py \
  --output evaluation/runs/2026-10-05-iterations/control-drivers
```

The controls compare prospectively frozen truth/control outcomes, altered
body/rail/model/interface cases, stale results, renaming and real source
abstentions. They do not run pytest or analog simulation.
