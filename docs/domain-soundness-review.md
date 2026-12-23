# Independent domain-iteration soundness review

Evaluation and research record paths below refer to local, unshipped evidence.
See [local evaluation and publication](local-evaluation.md).

Reviewed 2026-10-05 using the containing ASS Python environment. The reviewer
did not author or modify runtime implementation. The review examined
`power_domains.py`, `device_capabilities.py`, `level_transfer.py`,
`control_effects.py`, `output_composition.py`, their analysis/driver boundaries,
and canonical's new MOS-interface parser. A separate root-owned evaluation
covered actual source circuits.

## Corrected counterexamples

Two concrete malformed-input cases failed independent probes and were corrected
by their implementation owners before final qualification:

| Boundary | Original observation | Adopted correction |
| --- | --- | --- |
| Exact power interface | A named cell with `h=""`, `l="low"` emitted a `declared_interface` pair with an empty high net, even though device capabilities flagged malformed terminals. | Interface occurrences reject empty or non-string actual nets and report `power_interface_mismatch`; the same endpoint requirement applies to numeric voltage sources. |
| Missing VDMOS model | `M1 d g s MISSING off` emitted ordinary MOS incidence with body `MISSING` and model `off`, without a diagnostic. | An undeclared `off` token at the presumed model position remains unresolved. An explicitly declared model named `OFF` still permits the ordinary four-terminal case. |

The first failure observations were reported directly to the owners. The final
standalone artifact preserves named regression controls and current source
hashes; it does not contain a complete frozen pre-fix runtime snapshot.

## Verification

The independent script
[`scripts/domain_soundness_controls.py`](../scripts/domain_soundness_controls.py)
passes **104/104 authored checks**. Its
evidence (local record: `../evaluation/runs/2026-10-05-domain-iteration/soundness-review/evidence.json`)
binds the script, seven reviewed decomposition modules and canonical parser
to exact hashes. The checks exercise malformed/repeated interfaces, profile
roles, thermal terminals, floating and contradictory source constraints,
recurrence rewiring and shared-tail exclusion, distinct output controls,
snapshot scope, and an independently specified inverter-driven clamp table.
Contradictory internal controls, stale views and invalid binary assignments
are rejected. No pytest, reserved OTA verifier or electrical simulation ran.

Snapshot tests distinguish identity checking from semantic proof. A changed
power-evidence digest is rejected, and unknown JSON fields cannot select Python
classes. Deliberately supplied same-digest power facts remain trusted producer
data, as documented. This is not an internally established physical claim and
was not counted as a defect. Capability profiles and explicit power interfaces
likewise remain caller-reviewed authority; they are not inferred from names.

The parser review used the public
[ngspice VDMOS manual](https://nmg.gitlab.io/ngspice-manual/mosfets/powermosfetmodel_vdmos.html)
and pinned
[ngspice MOS parser source](https://github.com/imr/ngspice/blob/a80f6e3e95d51534905b1f23410a951802666656/src/spicelib/parser/inp2m.c),
plus the local pinned VDMOS device source and examples. These support keeping
electrical and thermal roles distinct. The implemented slice deliberately
retains unresolved diagnostics for other interfaces; this review does not
claim exhaustive simulator-syntax coverage or qualification of a DMOS model.

## Evidence and usability boundaries

After the root released its four first-use source scopes, the reviewer inspected
the saved 53/53 selected checks (local record: `../evaluation/runs/2026-10-05-domain-iteration/heldout.json`)
and qualification script without rerunning source recognition. Their scope is
four circuits in two correlated collections. Exact IHP recurrence and branch
incidence, the separate body-role gap, an opaque protection instance, the
half-bridge output pair and control cycle are represented. The bootstrap buffer
check establishes retained source/body and capacitor facts, not gain or a
complete bootstrap transfer model. Partial HDL abstention remains appropriate.
Those counts are witness checks, not circuit accuracy rates.

The optional `--canonical-change-evidence` aggregation path was inspected.
The strict unchanged-canonical default remains intact. Opting in requires the
changed parser hashes to match both the later corpus record and the current
checkout, the exact baseline hash, internally consistent successful check
counts, and every baseline case's preservation check. This guards consistency
of reviewed local evidence, not its authentication or semantic correctness.
The accompanying 131-case parser preservation comparison covers device names,
types, pin incidence, diagnostics and truncation; its saved baseline does not
support a claim that every device parameter was compared.

No further actionable false predicate emerged from this bounded review after
the two corrections. That result does not prove universal soundness or complete
recognition. Automatic power observations remain topology or relative-voltage
facts, recurrence remains neutral, and ideal conditional channels retain their
explicit device, binary-input and supply assumptions.

## Source-connected additions after the shared corpus run

A second bounded review inspected the saved `after.json` additions and their
literal source rows in three existing circuit scopes. No extraction or
recognition was rerun. The
source-addition audit (local record: `../evaluation/runs/2026-10-05-domain-iteration/soundness-review/source-additions.json`)
records **41/41 checks**, the complete selected tags, source hashes and the
reviewed corpus artifact hash. These checks are separate from the 104 authored
controls above.

The Infineon `osc` definition produces five `dual_control_output_pair`
relations, all on only two shared nodes, `outp` and `outn`. Inspection of
`evaluation/fixtures/additional/infineon/pll.hsp` lines 237–255 and the `INV1`
definition at lines 110–113 confirms the terminal roles. NMOS devices M137,
M20 and M40 pair with PMOS branches from the cross-coupled inverters or M136;
M136 also pairs with XI203/Mntrans11. These are overlapping source-to-rail,
common-drain observations with distinct gate nets. The extra clamp, recurrence
and output attachments all remain visible. They do not establish five output
stages, independent drive, or the behavioral meaning of `disable`/`rst*` names.

For ALIGN `cm_ota`, the literal source has m6/m7 sharing drain `vout`, with gates
`net2`/`net3`. The recognized m10/m5 producer reaches `net2`; the differential
producer m0/m1/m2/m4/m8 reaches `net3`. The immediate producer members are
disjoint, matching the emitted property. They are causally related: the latter
also exposes `net1`, which controls m5. Thus the complete driver composition is
useful exact incidence, while treating its controls as independent sources
would be incorrect. Source: the ten-device `DUT` in
`testbench-research/circuit-corpus/evidence/open-designs/align-single-ended-ota/cm_ota.sp`.

The RAFFC feedback/feed relation is an internal bias fragment. Source rows
12, 21 and 23 of
`evaluation/fixtures/additional/analoggym/raffc-amplifier.sp` bind xm1.d,
xm12.d and xm17.g to `VB4`; xm12.s and xm17.d share `net54`, and xm12.g is
`VB3`. xm1 supplies the opposite-polarity rail-connected feed witness. The
additional `VB4` attachments xm59, xm19, xm20 and xm18 remain explicit.
`input_scope="undeclared"` and `scope="represented_subnetwork"` correctly
prevent this observation from becoming a standalone externally driven buffer
claim. Neither gain nor fixed-current operation was established.

All three additions satisfy their stated neutral predicates. Their usefulness
comes from exact connections, preserved overlap and retained uncertainty;
tag counts should not be presented as counts of independently recognized
functional circuits.
