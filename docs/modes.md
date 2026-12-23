# Conditional analog views at the digital boundary

Evaluation and research record paths below refer to local, unshipped evidence.
See [local evaluation and publication](local-evaluation.md).

`mode_views` groups exact binary conditions that yield the same channel states.
It retains conducting, open and unknown channels separately, their literal
endpoints, control nets, body facts and model authority. It never rewrites the
canonical netlist or infers a forced voltage, sampled value or block shutdown
from a conducting or open path.

```python
from netlist_decomposition.modes import mode_views
from netlist_decomposition.control_drivers import ChannelModel

modes = mode_views(
    analysis, binary_inputs=("vctl", "vctl_not"),
    channel_models=(
        ChannelModel("sg13_lv_nmos", "nmos", "Reviewed conditional ideal CMOS abstraction"),
        ChannelModel("sg13_lv_pmos", "pmos", "Reviewed conditional ideal CMOS abstraction"),
    ))
```

The supplied binary inputs are query conditions. A control named `clk`, `enable`
or `vctl_not` does not establish binary voltages or complementarity. Qualified
combinational library or primitive drivers can derive control relations from
exact truth tables. Their input boundaries, channel model authority, original
loading and supply-domain qualification must all remain valid. State outputs
require state history and are not silently treated as combinational drivers.

Each `AnalogMode` contains:

- `guard`: an exact disjunction of binary assignments over `inputs`;
- `channels`: every supported non-driver channel, including unresolved ones;
- `connections`: connected components formed only by conditionally conducting
  authorized ideal channels, retaining all physical attachments;
- `overlaps`: simultaneous paths joining opposing declared rail classes or more
  than two signal boundary ports, without inferring port direction/current;
- `capacitors`: each represented capacitor's endpoint components, with no charge
  or sampled-voltage claim;
- `relations`: links to existing analog tags involving the channel members;
- `resolved_controls`: one exact assignment per guard row, including derived
  digital outputs, available to conditional stage-graph queries.

If an explicitly supplied intermediate control conflicts with its independently
proved driver, that valuation appears in `contradictory_valuations` and cannot
produce a mode. Equivalent topologies are grouped; an unknown channel can span
multiple guard rows without choosing one row's voltage as an invariant. The
bounded query raises on excess input or mode counts instead of returning an
unmarked partial enumeration. Defaults are eight inputs and 256 modes; the
absolute input bound is twelve.

Only canonical CMOS channels with authorized ideal-switch interpretation obtain
open/conducting states. Named models need exact `ChannelModel` authority or an explicit resolved CMOS
technology variant declaring `ideal_bidirectional`;
polarity mapping alone does not supply it. `mode_views` reuses the analysis's
validated technology resolution per occurrence and variant, so a reviewed TOML
catalog does not need a duplicate list of model approvals. The same scoped
resolution flows automatically into `explain_control_effects`; the low-level
`conditional_rail_clamps` query accepts it as `technology_resolution=`. Reserved
metadata spelling alone grants no authority, and one approved interface variant
does not authorize other variants sharing its model identity. A represented body must be source-tied
or attached to its polarity's declared body rail; arbitrary third body nets stay
unknown. Separate wells, ancillary regions,
unknown controls and unapproved models stay unknown. Generic MOS and VDMOS are
listed as unsupported channel interfaces; oriented DMOS never acquires a
bidirectional CMOS abstraction by analogy. Effective B=S and explicit body
connections remain visible. Ideal connectivity does not establish junction
biases, body-diode conduction, voltage range, timing or actual device operation.

Three existing pinned circuits exercise useful boundaries:

| Circuit | Conditional result | Unresolved behavior |
| --- | --- | --- |
| IHP differential chopper | `01` and `10` select crossed/straight pairs; `00` and `11` retain simultaneous four-port overlap | Signal voltage range, charge injection, dead time, physical contention |
| IHP switched-capacitor CMFB | All four phases retain capacitor endpoint connections; complementary phases distinguish reference/bias and output/feedback attachment | Stored charge, sampled common-mode value, settling and loop stability |
| SKY130 Gilbert mixer | Under an explicitly requested binary LO abstraction, the four upper steering devices change state; lower RF/bias channels stay unknown | RF transfer, multiplication, gain, noise and analog steering levels |

Without the explicit named-model abstraction all three retain unknown channel
states. This is a useful, inspectable distinction between source topology and
conditional behavior; the circuit source alone does not prove logic levels.

The 2026-10-05 run passes 209 controls covering those sources, exact phase
connectivity, library-derived complementarity, contradictory guards, original
loading, unsupported VDMOS, well/ancillary limits, stale scope and explicit
bounds. Evidence (local record: `../evaluation/runs/2026-10-05-pipeline-expansion/digital/modes/evidence.json`)
contains both unqualified and explicitly authorized views. This is ideal
connectivity evidence; no analog simulation was run.
