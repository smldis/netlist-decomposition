# Feedback and switching relations

These extensions expose represented connectivity that does not require an
ordinary differential amplifier interpretation. They are structural relations,
not declarations of operating mode, closed-loop sign, clock phases or circuit
purpose. Candidate status is unnecessary for a literal connection: missing
operating evidence is named in the properties instead.

## Primitive and MOS geometry

`feedback.resolve_feedback_geometry` and
`switching.resolve_switching_geometry` run in the structure pass. All their
kinds are level 2. Primitive resistors and capacitors require exactly one
nonempty `p` and `n` terminal, distinct endpoints and no opaque wrapper.
MOS relations require known polarity and unique nonempty `d/g/s` bindings.
Signal and switch devices additionally have three distinct terminal nets.
Explicitly mapped MOS wrappers are supported; unknown interfaces are not
guessed. Body connectivity is retained by the canonical circuit but does not
establish static logic or conduction in these relations.

| Kind | Established relation | Boundaries and retained evidence |
| --- | --- | --- |
| `resistive_combining_network` | Two primitive resistor branches join distinct nonrail endpoints at a nonrail junction. | Values and weights are unresolved. Other junction devices and port scope are retained. A third resistor produces additional two-branch subnetworks; no isolated two-resistor or arithmetic-average claim follows. |
| `source_output_local_feedback` | A normal MOS has source at an output and drain at a feedback node; a same-polarity normal MOS connects that output to its matching return rail and takes its gate from the feedback node. | Input scope may be a rail, port or undeclared net. Output and feedback node must be nonrail. Feed state and operation are unresolved; the relation creates neither a stage nor a regulator interpretation. |
| `complementary_switch_channel` | One NMOS and one PMOS channel share both endpoints. | PMOS drain/source may align with or reverse the NMOS endpoints. `controls` distinguishes `shared_unqualified` and `distinct_unqualified`. Complementary transistor polarities do not establish complementary gate signals or digital operation. Channel endpoints may be rails. |
| `switched_capacitor_attachment` | A primitive capacitor endpoint attaches to one endpoint of a recognized complementary channel. | The other capacitor and channel endpoints, both gate controls and the channel witness are retained. A capacitor across a channel yields two endpoint attachments. This does not establish a switched-capacitor functional block, sampling phase, hold behavior or charge transfer. |
| `rail_fed_cmos_pair` | A normal NMOS and PMOS share gate and drain and have distinct sources with matching rail paths. | Signal input/output must be nonrail. Each feed path is an oriented same-polarity MOS drain-to-source path, with complete terminals, distinct channel ends and no source-tied gate. Diode feeds are eligible. Feed gates cannot equal this pair's input or output. Alternative paths and controls remain separate witnesses, without a fixed-bias or simultaneous-conduction assertion. |

The local-feedback return is `vss` for NMOS and `vdd` for PMOS. A net declared
as both polarities is not an unambiguous matching return. A CMOS rail path stops
at the first declared rail; it cannot cross a rail and continue to another.
Declarations, rather than names such as `vdd` or `clock`, establish these facts.

The CMOS pair's `n_feed_i` / `p_feed_i` roles retain each ordered path, with
corresponding `n_rail_i` / `p_rail_i` nets. An empty path means the signal
device's source is already at its matching rail. `members` includes the union
of those alternative witnesses. This is a two-signal-device interpretation;
parallel copies can participate in multiple overlapping interpretations.

## Relations to stages and signal cycles

`feedback.resolve_feedback_relations` and
`switching.resolve_switching_relations` run after stage recognition. Their
kinds are level 4.

- `resistive_input_connection` relates a combining junction to an actual
  recognized amplifier input. Network and stage members are disjoint. It
  references the network and stage tags, retains the input terminal, and checks
  that the input is represented on a supported MOS gate in the stage. This
  identifies an error-amplifier attachment without inferring common-mode
  averaging, comparison polarity or a closed loop.
- `capacitor_signal_connection` joins a represented output of one recognized
  amplifier stage to a represented input of another through one primitive
  capacitor. Stages are disjoint; the capacitor belongs to neither. Output
  diffusion and input gate incidence are checked. These relations are separate
  from `stage_signal_connection` and do not enter direct-wire `stage_routes`.
  They establish no DC continuity or numerical transfer response.
- `cmos_signal_cycle` records a simple directed cycle whose edges are literal
  CMOS-pair output-to-input identities. Its signal nets and signal devices are
  distinct. Each pair must retain a rail path on both sides that does not use
  any cycle signal MOS as a feed. Compatible alternatives remain eligible
  even if another path is incompatible. Selected paths and their return rails
  are copied into numbered cycle roles/nets. Shared feed MOS remain explicit;
  feed controls never create signal edges. Output buffers outside the cycle
  are not cycle members. Stage count and parity describe the selected graph;
  they establish neither regeneration, startup, oscillation nor frequency.

These functions only append relations. No tag here alone creates a measurement
option. Static CMOS truth-table recognition has a separate, stronger contract;
rail-fed geometry can remain useful when a feed's state is unknown.

## Verification scope

`scripts/feedback_switching_controls.py` runs authored canonical controls
without a simulator. It covers both feedback polarities, rail aliases and
rail-valued controls, endpoint reversals, shared and distinct switch controls,
unknown/malformed interfaces, primitive loading, actual stage attachments,
disjoint ownership, cyclic and acyclic networks, shared feeds, usable and
unusable alternative paths, and exclusion of repeated-signal closed walks.
Every case checks device/net renaming, terminal-list order and valid witness
references. Synthetic stage witnesses isolate the relation pass from the
upstream stage recognizer.

These controls establish the exercised predicates; they do not establish
whole-circuit completeness or electrical validity. Source-based evaluation
results and frozen expectations belong in `evaluation/`. Pytest and the
optional OTA verifier remain reserved for the user.
