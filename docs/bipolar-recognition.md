# Bounded bipolar structures

`bipolar_structures` exposes three precise C/B/E predicates. The default pipeline
emits the same relations; they are local incidence facts, not proof of a complete
amplifier, reference or bandgap.

```python
from netlist_decomposition.bipolar import bipolar_structures

for relation in bipolar_structures(circuit, vss_nets=("vss",)):
    print(relation.kind, relation.members, relation.bindings)
```

The device must have known canonical `npn` or `pnp` type and exactly one valid
collector/base/emitter binding. Native optional substrate (`s`), PW and NW
remain region evidence. An opaque BJT first needs an exact
[technology contract](technology-contracts.md), including any additional
ancillary contacts. No model-name spelling establishes polarity. Substrate is
never used as emitter, and base has no omitted-MOS-body convention.

| Relation | Predicate | Explicit boundary |
| --- | --- | --- |
| `bipolar_diode` | Collector equals base and differs from emitter | No forward-bias or diode-drop assertion |
| `bipolar_mirror_geometry` | Diode-connected reference and a normal same-polarity output device share base and emitter; output collector is distinct | No matched-model, current-ratio or forward-active assertion |
| `bipolar_shared_emitter_pair` | Two normal same-polarity devices share an emitter outside declared rails, with distinct bases/collectors and no cross base/collector coupling | No manual tail label required; current feed, gain and operation unresolved |

Regions do not replace core terminals or determine these local geometries.
Missing/repeated core pins, unknown interfaces, self-connected input devices,
shared-rail input pairs and conflicting branches do not produce those matches.
Multiple output branches produce exact pairwise mirror geometry rather than an
invented whole-bank ownership claim.

The diode is level 1 and the mirror/shared-emitter geometries are level 2. They
create no MOS bias/stage identities or measurement options. Existing MOS rules
remain a separate technology slice.

The public pinned ngspice `vdmos-100W.sp` source supplies two real positive
shared-emitter pairs: NPN Q5/Q6 at N024 and PNP Q7/Q8 at N008. Q4 is
collector/base-connected at N006. Q3 shares that base but has emitter N005,
while Q4 has N004: **Q3/Q4 are not a simple common-emitter mirror**. Retaining
this negative prevents a plausible model-name/source-family label from
overriding the actual interface.

Infineon bandgap Q0–Q3 remain outside these rules until authoritative LATPNP
terminal/model evidence resolves their canonical interface. A source file named
bandgap supplies no missing model declaration, PTAT/CTAT relation or temperature
compensation proof.

Standalone positive, counterexample, renaming, level-registration and real-source
controls are in `scripts/bipolar_controls.py`; results accompany the technology
controls under `evaluation/runs/2026-10-05-pipeline-expansion/interfaces/`.
Neither script simulates electrical behavior.
