# Current mirror branches, blocks and bias

Owner direction, 2026-10-18, distinguishes three outputs:

| Kind | Meaning |
| --- | --- |
| `current_mirror_branch` | The former `current_bias`: an output-stack classification from Algorithm 1. It can carry a signal. |
| `current_mirror_block` | The former `current_mirror`: reference and output branches with the Eq. 12 connectivity. It can carry a signal. |
| `current_mirror_bias` | A mirror with an inspectable current-polarization origin, according to the boundary rule below. |

The connectivity-only extension is consistently named
`current_mirror_block_candidate`. Its original predicate is retained. Existing
stage predicates continue to consume structural branches/blocks; adding a bias
classification does not silently redefine stage recognition.

## Current polarization branch

Start from the mirror's reference stack. Include its complete terminal
neighborhood, stopping at caller-declared supplies. A supported MOS attached
only through its gate at a visited node is an external bias consumer; leave it
outside. Include every other incident device, and repeat. This includes
source resistors, body/well attachments and capacitors. Supply names and
recognized signal-stage tags do not determine the result.

The resulting region qualifies by either of these alternatives:

1. Its diode-connected reference input is a declared cell port. External drive
   and signal content remain **unknown**, as explicitly accepted by the owner.
   At least one declared supply return must be reached.
2. It has no non-supply cell port and reaches at least two distinct declared
   supply nets. Its only connections to devices outside the region are MOS
   gate consumers on the exported bias nets.

In both alternatives, an additional non-supply port, an unsupported interface
or a floating internal gate control prevents classification. An external diode
port does not hide a second internal signal connection. Every included MOS
must have a supported complete D/G/S and optional B/PW/NW interface. Other
included devices must be represented primitive two-terminal R/C/I/V devices;
unknown wrappers cannot establish isolation. Capacitors are followed, so a
signal attachment through a capacitor is not discarded as a DC open circuit.

For example, a resistor from VDD to an NMOS diode's G=D node, with S/B returned
to VSS, forms a polarization branch. Another NMOS controlled by that node is
the mirror output branch. The bias tag retains the resistor and diode in
`current_polarization_branch`, separately from `reference_branch` and
`output_branch`. A transistor feeding that diode from a signal-input gate
instead brings that signal port into the region and prevents the internal
polarization classification.

The bias tag records its original mirror witness and kind, supply nets, bias
exports and boundary basis. It can use a connectivity-only mirror witness;
that witness remains explicitly identified. In particular, output fanout to
another same-polarity gate is not itself evidence of a signal role and does not
disqualify the new bias classification.

## Independence from the mirror's outputs

Owner refinement, 2026-10-18: the **whole region attached to the reference
branch** must contain no current-output node or output-branch device of that
same mirror group. This applies to both boundary alternatives above, not only
to an internally generated polarization current.

A group consists of all structural mirrors with the same ordered reference
stack, reference-input net and common source. Both strict and connectivity-only
witnesses participate **before** any output qualifies as bias. Thus feedback
through one sibling output rejects all pairwise bias records of that group;
checking only the output of the current pair would be insufficient.

The complete input-side traversal rejects a reached nonrail output net or
output device, including indirect resistor, capacitor, body and included-device
control connections. Supplies remain cut points. The normal shared gate-control
connection does not include an output device when it is gate-only fanout.
A rejected traversal retains the inspected prefix and first rejection witness;
it does not claim complete enumeration of all possible rejection paths.

Accepted tags retain every group output net, group witness IDs and
`output_independence=whole_reference_group`. Structural mirror/branch matching
and stage predicates are unchanged. Self-biased networks whose mirror outputs
feed their own reference fail this independence condition; that is the chosen
boundary, not proof of an invalid circuit. The capless technique remains outside
the structural mirror rule's adopted scope.

## Propagation through qualified mirror outputs

Owner adoption adds the separate `mirror_bias_propagation` pass immediately
after direct qualification. A missing structural mirror witness may qualify
when its reference input is the exact output net of an already qualified
`current_mirror_bias`. The original structural mirror and any existing direct
bias records remain intact. Multiple outputs still produce pairwise records,
with qualification checked against their whole structural reference group.

The pass reuses the complete terminal-closure validator. It additionally permits
specific upstream external diode-reference ports backed by the matching parent
qualifications. It does not permit arbitrary diode ports or all external ports.
The inherited ports and upstream output nodes remain fully traversed, so other
signal ports, unknown devices, floating gates and feedback through any downstream
sibling output still reject the region. Supply contacts retain their cut-point
role; matching at a supply does not create a propagation edge. The internal
two-supply requirement remains for regions without an authorized external root;
a region with an authorized external root needs a declared supply return.

This adds coverage for a specific boundary case. For example, an external IREF
feeds an NMOS reference/output mirror A, whose output feeds a PMOS reference/
output mirror B. Direct qualification of B reaches IREF, which is not B's own
diode-input port and is therefore rejected. Propagation can admit that specific
port using A's qualification while still inspecting the complete B input region.
Internally supplied cascades can already qualify directly and receive no
duplicate propagated records.

The pass computes a seeded closure in waves. Each wave uses only qualifications
available before that wave, and successful waves resolve finite pending groups.
An unseeded cycle cannot qualify itself. Repeating the pass adds no new record
for an already-qualified structural witness.

New records use `basis=upstream_current_mirror_bias` and retain:

| Field | Meaning |
| --- | --- |
| `upstream_bias_witnesses` | Comma-separated parent bias tag IDs available when qualification occurred; all have outputs at this reference input. |
| `root_bias_witnesses` | Comma-separated originating direct bias tag IDs. |
| `propagation_depth` | One plus the greatest parent depth; direct seeds have implicit depth zero. |
| `external_reference_1`, ... | Net roles recording authorized external ports reached by the complete region. |
| `current_polarization_branch` | The complete included region, including upstream circuitry rather than a truncated local fragment. |

Multiple available parents are recorded together in one record per structural
mirror witness. These parent links form a derivation, not an exhaustive list of
every dependency that might qualify later. General dependency inspection remains
the role of the [bias-network query](bias-networks.md).
`external_drive=unknown` is retained whenever an external root is reached;
`fixed_current=unproved` and `operation=unresolved` remain unchanged.

Owner-run controls in `tests/test_mirror_bias_propagation.py` cover internal and
external cascades, multiple waves and roots, competing signal/body/opaque
attachments, capacitive and sibling-output feedback, unseeded cycles, gate-only
fanout, renaming/order, idempotence and saved history. Agent compilation and
catalog checks do not establish those behavioral outcomes.

An owner-authorized rerun over the same 16 preserved LDO snapshots executes
successfully and retains the 25 direct records unchanged. Propagation adds
`XMb5 -> XMb6` in TT OTA and `MM2__line10 -> MM4__line5` in each of AnalogToBi
2335 and 2434, yielding 28 records across seven cases. Each inherits one external
reference port (`vbias` in TT, `vb1` in the other two). The structural mirror
inventory and other tags are unchanged. Independent literal-incidence checks
verify complete closure, group-output exclusion and the three proof chains;
native schematic exports and annotation membership also match the sources.
These are bounded structural checks, not electrical qualification. TT's added
output drains at `vgate`, which also connects to `XMp.g`: the classification
does not make that shared node a fixed or signal-free bias voltage. The earlier
25-record result below remains historical; original results/images are preserved.

## Limits and saved evidence

This is a topology-based bias-role convention. It establishes neither a fixed
current nor exclusivity from all possible signal behavior: a supply can carry
AC, an isolated subnetwork can have dynamics, and an external reference port
can be signal-driven. Tags explicitly retain `fixed_current=unproved` and
`operation=unresolved`. No source expressions or operating points are solved.

Cell boundary means the actual selected `Circuit.pins`. A flat snapshot cannot
recover an omitted internal cell boundary from device names. Missing rail
declarations cannot be replaced with suggestive net names.

The structural mirror matcher still requires equal source nets; it does not
trace source degeneration through resistors to a common supply. Consequently,
an Algorithm 1 branch may exist without a matching block, and resistor-
degenerated mirrors are outside this predicate. Owner clarification,
2026-10-18: the capless biasing technique is out of scope, and its non-match
does not make the rule incorrect. Recognizers need not cover out-of-scope
implementations to be correct.
Absence of `current_mirror_bias` is therefore **not** a signal classification.
Generalizing that mirror predicate would be an optional scope extension,
rather than a required fix or a reason to weaken the polarization boundary.

The initial 16-LDO probe exposed a buffered-reference failure: closure behind
its active-load mirror absorbed the reference amplifier's input pair, output,
compensation, divider and internal reference source. Output independence now
rejects XMRA_3 → XMRA_4 because that region reaches its own output `ra_nb`.
The follow-up probe retains 25 pairwise bias records in seven selected cases,
removing that record and three records from self-feedback reference networks.
An independent literal-incidence audit checks the requested output exclusion
for all retained records. These observations establish the implemented boundary
on the selected inputs, not complete functional classification or electrical
qualification. A different internally generated reference can still have
dynamics, and an external reference port's drive remains unknown.

New recognition uses the new kind, role and count spellings consistently.
Historical saved analyses and evaluation outputs are not rewritten: they retain
their recorded kinds, IDs, roles and evidence. Loading/inspecting those records
does not migrate them or rerun recognition. To apply current recognition or
its kind-specific consumers, produce a new analysis from the preserved circuit
and explicit rail context; do not mix historical and current tag snapshots.

Behavioral checks are authored in `tests/test_mirror_bias.py`, including positive
resistor/diode and cell-port examples, signal/AC/body/opaque/floating controls,
gate fanout, sibling-output feedback, external-port feedback, capacitor-mediated
output feedback and renamed/reordered connectivity. The component's agent guidance
reserves pytest execution for the owner.
