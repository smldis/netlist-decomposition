# Compound reference and branch-control geometry

Two additional level-3 relations expose useful roles inside or alongside
existing bias structures. They preserve the strict/candidate mirror distinction
and the existing load algorithm. Neither introduces a Wilson/cascode variant
name based on resemblance, a fixed-bias claim, a current ratio or a new stage.

## Coupled gate and source references

`coupled_gate_source_reference` retains four same-polarity devices:

```text
       root                     root
         |                        |
     R: diode                 F: gate=A
         | A                      | B
         |                    D: diode
     C: gate=Cref                  | Cref
         |
       output
```

R has D=G=A. F shares R's source and gate, then its drain B feeds diode D's
source. C's source is A and its gate is D's drain/gate Cref. The five named
nodes must be distinct, all four devices distinct, and polarity/interfaces
valid. Bodies and wells remain independent evidence. A retained mirror
witness must support the composition: either the simple R/F sub-mirror or the
complete two-branch mirror `(F,D)` and `(R,C)`.

`loadbench/SymmetricalOpAmp12` supplies the exact complete witness:

| Role | Device |
| --- | --- |
| R: source reference | XDiodeTransistorPmos4 |
| F: feeding branch | XNormalTransistorPmos12 |
| D: gate reference | XDiodeTransistorPmos5 |
| C: consumer | XNormalTransistorPmos9 |

The new relation explains the gate/source coupling inside an already
recognized `unclassified` mirror. It does not count that mirror as a previous
recognition omission. The signal-fed upstream branches remain visible through
the [bias dependency query](bias-networks.md).

The first new-feature run retained 14/15 checks: this particular relation was
missing because the first implementation required the simple sub-mirror,
which existing containment pruning correctly removes. The reviewed correction
consumes the retained complete mirror's exact branch roles; it changes neither
mirror predicates nor pruning. Original first-use evidence is preserved.

## Distinct lower controls and one shared upper control

`multi_reference_controlled_stacks` joins two disjoint two-device same-polarity
source-to-drain branches. Their sources match; upper gates share one net;
lower gates use two distinct other nets. Each of those three controls has a
distinct literal diode reference at the common source. Output and internal
nodes must stay distinct, and no control can alias a channel node.

`loadbench/SymmetricalOpAmp13` supplies:

- XNormalTransistorNmos9 → XNormalTransistorNmos6;
- XNormalTransistorNmos8 → XNormalTransistorNmos7;
- XDiodeTransistorNmos2, XDiodeTransistorNmos3 and XDiodeTransistorNmos1 as the
  respective lower/lower/shared-upper references.

This describes independent lower control nets, not independent physical bias
sources. Their upstream dependencies can share external references or carry
signals. The result does not call the two branches a mirror; their different
lower gate controls are preserved as precisely the useful distinction.

## Evidence and verification

Both relations retain member roles, exact net roles, body/well nets, implicit
body provenance when applicable, and unresolved operation. Consumers can use
the existing tag query APIs; a supported weak structural relation remains
available without any electrical qualification.

```sh
../.venv/bin/python scripts/compound_bias_controls.py \
  --output evaluation/runs/2026-10-05-pipeline-expansion/analog
```

Source-based expectations precede feature evaluation. Controls change one
source, gate or diode connection at a time, compare renamed source scopes,
and check that no ratio/operating claim appears. The checked LOADBench sources
are development material; these relations do not complete every published
compound-bias or mirror variant. Further variant predicates need exact source
witnesses and their own counterexamples.
