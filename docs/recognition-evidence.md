# Recognition evidence and circuit use

Evaluation and research record paths below refer to local, unshipped evidence.
See [local evaluation and publication](local-evaluation.md).

`decompose` reports structural matches under declared device polarity and rails.
It does not assign an exclusive application family. A differential-input stage
can serve an amplifier, comparator or regulator error amplifier. Deciding which
measurement is useful requires intended use and operating conditions in addition
to topology.

## Keep evidence levels visible

| Evidence | What it establishes | What it leaves open |
| --- | --- | --- |
| Canonical connectivity and explicit model interfaces | Represented terminals, nets and occurrence identity | Hidden model interiors and electrical operating state |
| `differential_pair_candidate` | Valid normal input geometry, excluding cross gate/drain connections and a common source on a declared rail | Current-feed evidence, recognized tail bias and useful gain |
| `differential_pair` | Eq. 13 bias evidence over the same input geometry, with an additional declared-rail exclusion | Application, operating region, gain and stability |
| `cross_coupled_pair` | Equal-polarity normal devices, shared source and reciprocal gate/drain connections | Clocking, regeneration, oscillation or latching |
| `tail_current_path` | Automatically traced MOS path, ideal current source or declared terminal feeding input-pair geometry | Current magnitude, compliance, waveform, and steady bias versus switching |
| `differential_input` | Normal input geometry with an automatically discovered current attachment | Algorithm 1 bias identity and operating use |
| `amplification_stage_candidate` | Supported differential composition, or a direct/mirror-mediated local signal path with supported feed segments | Gain, independent fixed bias, operating phase, global stage number and application |
| `stage_signal_connection` | Device-disjoint producer/consumer interfaces share the stated signal net | Valid serial chain, feedback interpretation, stability and global order |
| `current_mirror_block_candidate` | Mirror stack connections with complete reference control of branch gates | Strict bias identity, current ratio and compliance |
| `amplification_stage` | The implemented structural composition of transconductance, load and bias | Measured amplification, stage ordering outside the current composition assumptions |
| `series_rc` | One primitive resistor/capacitor path with an isolated, nonport, nonrail junction | Compensation intent, values and electrical response |
| `resistive_divider_candidate` | A primitive two-resistor path to declared vss, retaining tap loading and scope | Divider ratio, external loading and actual transfer |
| `driven_rail_mos` | A stage output drives a distinct normal PMOS source-on-vdd or NMOS drain-on-vdd device | Pass-device role, feedback and regulator application |
| `pass_device_candidate` / `regulator_loop_candidate` | Literal direct/two-resistor feedback to a differential root plus a newly checked amplifier route | Feedback sign, reference generation, regulation, dropout and stability |
| `compensation_network_candidate` | An isolated series RC bridges stage outputs with a validated connecting route | Compensation purpose, pole/zero cancellation and stability |
| Authored circuit intent and a proposed bench | A hypothesis about what to measure and where to connect it | Whether the bench and acceptance criteria are electrically valid |

The candidate's exact predicate is documented in
[paper alignment](paper-alignment.md). It must not be counted as a successfully
recognized full pair. Conversely, failure to recognize a full pair can reflect
missing bias context, rather than absence of differential-input connectivity.

The rail-candidate correction (local record: `../evaluation/RAIL-CANDIDATES-2026-10-04.md`)
removes 2,094 weak candidates across the 120 surveyed entries. They paired
devices through declared supply rails, including unrelated inverter sources.
All other tag kinds and complete measurement records remain unchanged in this
comparison. A weaker evidence level still needs to reject known contradictory
connectivity; these former matches were an implementation defect.

The subsequent shared-predicate audit (local record: `../evaluation/PAIR-CONTRACT-2026-10-04.md`)
also removes 16 candidates containing diode-connected devices. It closes a
strict-rule rail bypass found in authored controls, rejects ambiguous input
terminals, and accepts valid pairs with different body connections. Candidate,
automatically supported and strict pairs share the input-geometry checks;
their current-feed evidence differs. See the maintained
[rule-quality commitments and next work](rule-quality.md).

## Survey findings that matter to users

The first dated report in the repository's `evaluation/` directory covers 112 entries
from LOADBench, ALIGN and public LDO sources. All were analyzed without
expansion truncation; 15 examples carry partial source-inspected annotations. The
101 LOADBench differential-pair reference member and terminal comparisons agree,
while mirror and later-stage discrepancies remain. ACST XML is an
algorithm-generated comparison reference, not an independent gold standard.
These are development examples, not a held-out benchmark.

The composition continuation adds four development cases from AnalogGym and
Infineon, retaining two other definitions as a recognition-use reserve. It
exposes all 68 missing mirror reference sets as connectivity candidates. The
maximal union agrees on 542 mirror member sets while the stronger mirror result
remains 474 matches: these are different evidence projections. Nine false later
stages that reused upstream devices are removed. Candidate stages now explain
the externally fed LDO, a comparator, a boundary-fed amplifier and a bandgap
input stage. Unresolved devices and enable circuitry still limit interpretation.

The signal-path continuation retains those 116 cases and adds 18
mirror-mediated and 41 direct local stage candidates, leaving the paper-rule
tags unchanged. Seventeen of the 18 packaged three-stage circuits expose both
the mirror path and its successor; the remaining circuit has two signal-driven
output branches, so no independent-feed successor is asserted. The other
additions include segmented and diode-containing feeds. A bandgap candidate
belongs to enable-controlled compensation circuitry, and some symmetrical
branches have indirectly signal-driven controls: neither supports a claim of
independent fixed bias or a whole-circuit output stage.

Later-stage candidates retain ordered `signal_stack`, `mirror_reference`,
`mirror_output` and `feeding_stack` roles, segment evidence references, path
nodes and control bindings. Only simple one-reference/one-output mirrors are
bridged in this slice. Route discovery requires fresh devices and rejects
secondary gates directly tied to upstream outputs, including in existing
formal stages. Each candidate is emitted once per local interpretation.
`stage_signal_connection` references producer/consumer tag IDs scoped to the
same result; multiple parents and feedback edges survive. A caller cannot
combine arbitrary edges into a valid serial chain without checking the entire
path for device reuse and control dependencies again.

The evaluator uses canonical's existing extraction and occurrence-inspection
APIs, preserving model mappings, diagnostics and opaque boundaries. It prepares
one `Circuit` for the recognizer; this does not add hierarchy expansion or an
evidence envelope to the public `decompose` return type.

In the initial LDO survey, the engine recognized the error amplifier's input
pair and two stages while pass-device, feedback and RC roles remained source
annotations. The adopted output-relations extension now supplies conditional
interpretations for those connections. The output-relations survey exposes the direct
analog-pmic loop and interstage RC, while the exported RL interface retains
only its neutral driven rail MOS: its feedback input is open and its passive
wrappers remain opaque. The
output-relations report (local record: `../evaluation/OUTPUT-RELATIONS-2026-10-04.md`)
records 118 analyzed, rename-invariant cases: the previous 116 plus two fixtures
whose partial expectations were written before recognition. It contains 57
neutral driven rail MOS interpretations, two primitive series RC paths, two
compensation-network candidates, one divider candidate and three pass/loop
candidates. The loops occur in analog-pmic, a Mabrains divider LDO and the
directly connected occurrence in the RL parent fixture. That fixture reuses the
already inspected RL core; the added cases are not independent topology accuracy
evidence. The parent's probe-source branch has no literal feedback path. The two
reserved Infineon definitions remain outside that dated result set; their
subsequent first-use evaluation (local record: `../evaluation/reserve-review-2026-10-04.md`)
is retained separately and both are now spent. Its 48/62 frozen checks include
fourteen incorrect opaque-status expectations for leaves actually retained as
unlocated unresolved primitives; no first-use result was replaced by tuning.

The second LDO lacks a local bias generator. The recognizer
automatically finds its MOS tail-current path and the gate-only control net
without a manual bias declaration. Its legacy input-pair tag remains a candidate
because the full paper predicate still requires Algorithm 1 bias evidence.

Current-input discovery belongs to recognition. The new path tag distinguishes
the current-carrying tail terminal from a voltage/clock gate control and reports
the actual interface evidence. In the exported LDO root, the `.subckt` header is
commented out: the control is therefore `undeclared`, not proven internal. For a
real selected subcircuit, its declared pins establish port scope automatically.
The new stage-candidate composition retains these distinctions and unresolved
operation. Candidates stay outside the paper's stage recursion and capacitor
classification; a stronger match is not manufactured by assigning a manual role.

## Output and feedback evidence

An RC junction must have exactly the primitive resistor/capacitor incidences
and be neither a port nor a rail. A divider's tap may have non-resistive loads
or be a declared port; its loading and scope remain visible. No component value
or numerical ratio is evaluated, and opaque wrappers are not treated as
primitive passives or wires.

The loop extension starts with a neutral `driven_rail_mos`. It requires literal
feedback to one of two differential input nets and then checks the entire
amplifier route again, reserving the proposed pass and feedback devices.
Stage interfaces, device disjointness and secondary controls are checked on
referenced stage objects, rather than trusting an arbitrary chain of local
edges. The remaining input is labelled `reference` only as the comparison
input; its origin, value and supply dependence are unresolved.

For direct feedback, the chosen vss return must touch a drain/source terminal
in the amplifier route. For divided feedback, it is the lower resistor's
return. `return_basis` records this distinction, and loop tags copy divider tap
loading/scope. A port with no additional local tap incidence still has unknown
external loading. Direct primitive output-to-return capacitors, resistors and
current sources appear as context roles outside the owned loop members. These
attachments do not prove load intent or operating state.

## From roles to a measurement

The LDO example demonstrates why one topology does not select a unique bench:

- Load regulation holds input voltage and reference fixed while varying load.
- Dropout varies input voltage at a specified load and needs an allowed output
  departure; whether the error amplifier shares the swept supply matters.
- A load step needs initial/final currents, edge times, output capacitance/ESR
  and recovery criteria, together with a valid initial operating state.

The API generates reviewable options for recognized differential or single-input
stages, source followers, mirrors, native voltage-controlled transfers and
adequately bound regulator-loop candidates:

```python
from netlist_decomposition import decompose, measurement_candidates

tags = decompose(circuit, vdd_nets={"VDD"}, vss_nets={"VSS"})
options = measurement_candidates(tags)
for option in options:
    print(option.measurement, option.basis, option.bindings)
    print(option.unresolved, option.context)
    record = option.to_dict()  # JSON-compatible, evidence IDs scoped to tags
```

Each immutable option carries a measurement name, originating tag kind, evidence
IDs, member devices, all named net bindings, unresolved conditions and separate
immutable `context` tags. Context IDs do not replace originating evidence IDs
or add ambiguous repeated `control` bindings to the measurement interface. Options
include DC transfer, small-signal differential or single-input transfer response, buffer transfer and
mirror transfer/compliance. Multiple output nets remain available; the API does
not choose polarity or a single-ended/differential observable. Static or
time-invariant operation must be established before using those measurements on
a clocked structure. Caller-side extraction diagnostics remain relevant.

Native E/G sources provide `controlled_source_response` with their full control
and output terminal pairs, including rail endpoints. The source type preserves
voltage versus current response. Literal symbolic gain, dependencies, units,
normalization, external loads and reference conditions remain unresolved; see
[voltage-controlled sources](controlled-sources.md). This relation creates no
transistor amplifier or general behavioral-model interpretation.

These are reviewable choices, not executable or electrically qualified benches.
Supply/drive values, loads, operating point, ranges and acceptance limits remain
explicitly unresolved. Regulator options require the structural loop interface,
and a loop alone does not confirm regulator use. The five conditional regulator
options are:

| Option | Additional decisions still required |
| --- | --- |
| `load_regulation` | Load-current interval/direction, fixed input/reference conditions and output-change normalization |
| `line_regulation` | Supply interval/rate, fixed load, bias/reference supply dependence and normalization |
| `dropout_voltage` | Fixed load, supply sweep direction/range, bias/reference response and an output-departure criterion |
| `load_step_response` | Initial/final currents, edge times, settling/sampling windows and recovery criteria |
| `loop_response` | Reviewed injection location/method preserving DC bias and loading, frequency/excitation range and response/crossover interpretation |

The required bindings are `supply`, `output`, `feedback`, `reference`, `control`
and `return`, with interface-alias checks. Direct feedback may share `output`,
and the comparison input may be a rail. A lone pass-device candidate, neutral
rail connection or open amplifier yields no regulator option. Feedback sign,
operating mode, stability, load capacitance/ESR and intended application remain
unresolved. No automatic loop cut or executable bench is generated.

## Represented control and boundary context

The final recognition pass emits `stage_control_context` for member MOS gate
nets outside the stage's declared signal inputs. Diode-connected and internal
output nodes remain visible, so this is not a list of independent bias inputs.
It records controlled and incident devices, port/undeclared scope, declared
rail identity, and gate-only versus other represented incidence. This exposes
vcomp's `enable_n_mv`, `enable_p_mv` and `vmirrp`, and bandgap's cascode/load
`net064`/`net011`, without interpreting their names.

`control_rail_connection` records a complete MOS channel directly joining that
net to a declared rail, with literal terminal orientation and gate. It does not
prove a clamp is active, disables a mirror, or receives a digital signal. This
neutral context producer performs no transitive control-driver search or
library-certainty inference. The separate [control-driver API](control-drivers.md)
can compose verified driver functions and query conditional oriented clamp
paths under explicit channel-model and power assumptions.

`unresolved_device_context` preserves original represented terminals of
unsupported cells or unresolved primitives. Supported model-mapped MOS wrappers
are excluded. Shared nonrail incidence may associate a boundary with a stage;
rail-only contact and source proximity cannot. Empty interfaces stay unlocated
circuit evidence. The fourteen unresolved Q1 leaves in the released reserves
illustrate why absence of usable pins must not be replaced by guessed local
connections.

Stage measurement options collect their associated contexts; regulator options
collect contexts for the stages on their recorded route. Unlocated circuit
boundaries accompany every option explicitly as circuit-level uncertainty.
Other option kinds currently receive only that unlocated context, so this is
not an exhaustive boundary analysis for mirrors or source followers. Context
alone never generates a measurement, and all prior bindings/members stay intact.
