# BCD, floating supplies and level shifting

Evaluation and research record paths below refer to local, unshipped evidence.
See [local evaluation and publication](local-evaluation.md).

2026-10-05. Exploratory lane E, requested by the user alongside the four
[parallel research lanes](research-roadmap.md). Three public high-voltage CMOS
level-shifter examples and authored domain counterexamples have been exercised.
These establish structural findings; a complete BCD power-stage model has not
been implemented or electrically qualified.

## What changes in the problem

The useful abstraction is a supply **pair**, with a local reference and evidence
of its powered state. A floating high-side circuit can use `BOOT` as its high
rail and `SW` as its return while both move relative to ground. Its gate drive
must be understood relative to `SW`. An input logic value from a ground-referred
domain cannot simply be reused as that floating domain's logic value.

```text
ground-referred logic              floating driver
     VLOG                             BOOT
       |                                |
   logic/control -- level transfer --> CMOS buffer --> gate
       |                                |              |
      GND                               SW <------- source of high-side DMOS
                                                        drain --> power rail
```

This is an illustrative domain diagram, not a transistor implementation or a
claim that a particular transfer circuit works. ST's L6382D is a concrete BCD
application combining logic level transfer, high-side driving and a bootstrap
DMOS. Its datasheet describes conditions and circuitry beyond a Boolean
connection. [ST L6382D, §§1 and 7.3](https://www.st.com/resource/en/datasheet/l6382d.pdf).

Device polarity alone also loses important information. A power-device drain
rating does not establish its gate-to-source allowance. SKY130 documents an
isolated extended-drain NMOS intended for high-side use, with different model
validity ranges for VDS, VGS and VBS. Its isolation must remain represented.
[SKY130 device details](https://skywater-pdk.readthedocs.io/en/main/rules/device-details.html#v-isolated-nmos-fet).

## Observed current behavior and correction

The analog graph has two sets, `vdd_nets` and `vss_nets`, rather than paired
supply domains. It preserves distinct net identities, but cannot express which
high rail belongs with which return, voltage compatibility, bootstrap charge,
isolation requirements or a power-state predicate. Automatic current-path
discovery remains useful; it does not solve those separate questions.

A four-MOS authored counterexample exposed a gap in Boolean composition:
an inverter on `vl/gl` directly driving an inverter on `vh/gh` previously
produced a complete two-gate HDL export. Its ideal-switch truth functions were
available, but no cross-domain transfer evidence justified composing them.

The correction preserves both local functions and excludes the receiving gate
from HDL/evaluation when an actual function dependency crosses different or
unproved channel-supply pairs. A pair must contain one proved high rail and one
proved return; overlapping or equal aggregate multi-rail sets do not establish
that pairing. Further downstream islands can still expose a cut input. A foreign rail
used as a local control constant and a static cone reaching multiple distinct
channel supplies are also excluded from export. Same-domain and individually
qualified floating-domain functions remain usable. Gate/input names supply no
authority. Verified library definitions derive channel roles separately from
their complete power/body interface. Separate well pins therefore do not break
composition with a primitive gate on the same channel rails, and supplied
channel metadata cannot hide a crossing. This is a conservative boundary check, not a level-shifter recognizer
or a new supply-domain inference engine.

The 77 [standalone controls](../scripts/power_domain_controls.py) cover different
high rails, different returns, same-domain composition, renaming, exact library
cells, local floating supplies, foreign constants, extra isolation terminals,
separate well roles and incomplete or forged channel-role evidence.
The existing logic controls are rerun alongside them. General Boolean power
assumptions remain explicit; electrical input thresholds are not derived.

## Actual source witnesses

Three complete definitions are pinned from the public SKY130 I/O library at
`3ea30515f909f1c2f7e6ee887e83bd7fb4a78b90`. They are **high-voltage CMOS
level-shifter examples**, not claimed BCD/DMOS examples. Exact source ranges,
hashes, retained Apache notices and expectations are in
the source manifest (local record: `../evaluation/fixtures/bcd/sources.json`).

| Definition suffix | Devices | Local Boolean gates | Devices outside Boolean gates | Useful result |
| --- | ---: | ---: | ---: | --- |
| `refgen_ls` | 6 | 1 | 4 | Cross-coupled PMOS pair and output inverter; HDL input is the unresolved internal `out_t_n` |
| `pwrdet_lshv2hv_0` | 23 | 6 | 11 | Separate `vpwrin`/`vpwrout`, NMOS and PMOS cross-coupling, local buffers; translation core remains unresolved |
| `amx_ls_bkp` | 10 | 1 | 8 | Cross-coupled PMOS relations and local output function; `net54` remains a cut input |

All three extract without diagnostics, pass renaming, and correctly abstain
from complete combinational export. This demonstrates useful partial analysis,
not verified level-transfer behavior. Complementary-looking input names are
not proof of complementary signals. The recurrent core needs an explicit
conditional state/stable-state interpretation before a higher-level function.
[Pinned upstream netlist](https://github.com/fossi-foundation/skywater-pdk-libs-sky130_fd_io/blob/3ea30515f909f1c2f7e6ee887e83bd7fb4a78b90/netlist/sky130_fd_io.spice).

The GF180 documentation includes LDNMOS and LDPMOS electrical specifications.
However, the inspected released `sm141064.ngspice` at
`9f992d5a9186d1f7820c58f039c484ad35b2edea` contains no `10v0_asym`/LDMOS token.
That bounded search does not prove absence from every distribution; it means
this exploration has not established a ready-to-simulate LDMOS source.
[GF180 LDMOS specifications](https://gf180mcu-pdk.readthedocs.io/en/latest/analog/spice/elec_specs/elec_specs_8.html),
[inspected model file](https://github.com/google/globalfoundries-pdk-libs-gf180mcu_fd_pr/blob/9f992d5a9186d1f7820c58f039c484ad35b2edea/models/ngspice/sm141064.ngspice).

## Implemented continuation and remaining evidence gates

The domain/output iteration (local record: `../evaluation/DOMAIN-ITERATION-2026-10-05.md`)
adopts the first three directions below in bounded form. Qualified transfer
contracts and mixed DMOS/CMOS electrical qualification remain proposals.

1. **Device capability profiles.** Preserve polarity, model identity, oriented
   channel, body/isolation terminals and the abstractions a reviewed model
   permits. Implemented in [power evidence](power-evidence.md): a generic `nmos`
   remapping does not certify DMOS channel interchangeability or digital
   behavior; unknown capabilities remain explicit.
2. **Automatic local-domain candidates.** Combine repeated supply/body
   connectivity, explicit source endpoints and known library power ports;
   represent alternative high/reference pairings with their evidence. Literal
   common-drain/source-path records, independent numeric constraints and reviewed
   interface bindings are implemented. Bootstrap
   capacitor/diode topology can suggest a floating supply, while charge and
   powered validity remain unresolved. This adds discovery rather than requiring
   manual bias-role labels.
3. **Level-transfer relations.** Start from the pinned cross-coupled cells:
   expose input domain, output domain, pull-up/down branches, recurrence,
   reset/enable attachments and missing input complementarity. A literal
   cross-coupled structure is not yet a working level shifter. The implemented
   [recurrence/control queries](level-transfer.md) preserve these boundaries.
4. **Qualified transfer contracts.** For a reviewed library cell, carry its
   Boolean or state relation alongside input/output domain roles and valid power
   conditions. For transistor reasoning, first define a bounded independent
   stable-state/transition oracle. HDL remains conditional on those contracts.
5. **A mixed DMOS/CMOS vertical slice.** Select an available source with explicit
   model/interface authority, then compare the oriented DMOS current path,
   floating CMOS drive and clamp conditions. Electrical qualification requires
   the actual models and operating fixture; topology alone supplies neither
   stress limits nor switching reliability.

Domain/capability evidence stays beside canonical connectivity in decomposition.
The original three HV CMOS examples required no parser change. Two subsequently
acquired public ngspice VDMOS examples did expose a missing terminal boundary:
three-terminal devices had their model read as a body, and explicit thermal
devices had thermal nodes read as body/model. The reviewed canonical correction
now preserves declared `d/g/s` or `d/g/s/tj/tc` interfaces with technology `vdmos`;
unsupported or ambiguous boundaries remain unresolved. Source manifests and
controls are in power-device sources (local record: `../evaluation/fixtures/power-device-sources/sources.json`).
The containing ontology records this adopted cross-unit change. These discrete
power-device examples do not establish an integrated BCD design or simulation
qualification. Global supply flattening remains unjustified.

The fresh IHP LevelUp/LevelDown sources add distinct well/tap and protection
boundaries. The ADB half-bridge and bootstrapped source-follower buffer add
power-driver topology and cyclic/charge-dependent limits. Their source-selected
expectations and first-use outcomes are separate from the SKY I/O examples.

Reproduce with `../.venv/bin/python scripts/explore_bcd.py --output result.json`.
The original 131-entry development corpus remains separately counted from these
three source witnesses and the authored counterexamples.

## Further family acquisition and relative requirements

The ten-concept continuation adds [reference-relative checks](domain-qualification.md)
for declared drain/source, gate/source and body/region requirements. Original
substrate contacts survive outside the functional conduction graph so these
checks can still use them. Common-mode offsets do not change the differential
requirements. Passing authored bounds tests the query, not a PDK rating.

[Reviewed domain-transfer contracts](domain-transfer.md) now expose exact
input/output local supply pairs, a declared Boolean function and required
reference/body conditions. The pinned SkyWater level-transfer buffer supplies
an authoritative external interface and functional HDL witness. Its built-in
contract remains electrically unresolved because those files do not provide
complete operating requirements. Authored complete contracts exercise the
qualification path; no missing limits or cross-domain propagation are inferred.

A further primary-source search found GF180 asymmetric lateral-diffused N/P
families. The [model overview](https://gf180mcu-pdk.readthedocs.io/en/latest/analog/model_parameters/HV/HV_1_2.html)
names them `nfet_10v0_asym` and `pfet_10v0_asym`. The pinned official ngspice
[external headers](https://github.com/google/globalfoundries-pdk-libs-gf180mcu_fd_pr/blob/9f992d5a9186d1f7820c58f039c484ad35b2edea/models/ngspice/smbb000149.ngspice#L316)
instead expose `nmos_10p0_asym d g s b` and `pmos_10p0_asym d g s b`.
The new [GF180 catalog](../examples/technology/gf180-ldmos.toml) uses those exact
symbols and signatures without guessing aliases or reading implementations at
recognition time. Both polarities preserve oriented DMOS family and independent
explicit body. The manual's [junction-model distinctions](https://gf180mcu-pdk.readthedocs.io/en/latest/analog/model_parameters/HV/HV_2_2.html)
support retaining source/drain asymmetry rather than granting ideal bidirectional
CMOS behavior.

The [LDNMOS rules](https://gf180mcu-pdk.readthedocs.io/en/latest/physical_verification/design_manual/drm_10_12_1.html)
also identify the well/substrate relationship for that device family. That fact
does not authorize a floating isolated body for every process device. No voltage
limit is inferred from “10V” in a family name. Exact revision, source hashes,
header locations and independent LVS witnesses are recorded in
source review (local record: `../evaluation/runs/2026-10-05-pipeline-expansion/bcd-source-review.json`).
The 23 opaque-interface controls cover extraction without definitions, both
polarities, body independence, wrong arity, alias abstention and saved queries.
These sources establish a useful family interface, not a complete mixed
DMOS/CMOS controller or electrical qualification.
