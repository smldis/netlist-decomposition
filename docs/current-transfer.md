# Current-transfer connectivity

Evaluation and research record paths below refer to local, unshipped evidence.
See [local evaluation and publication](local-evaluation.md).

The current-transfer extension connects a resistor-coupled input's drain to
the common source of a same-polarity MOS pair. It records terminal
correspondence that ordinary gate-driven stage edges cannot describe.
These are oriented connectivity facts with unresolved operation: they assert
no multiplication, conversion gain, current equality, fixed bias, conduction
state or exclusive current route.

## The source example

The pinned Gilbert mixer (local record: `../evaluation/fixtures/parallel/gilbert_mixer.spi`)
contains this topology (all shown MOS are NMOS):

```text
          ifoutp            ifoutn
             |                |
        XQ1, g=lop        XQ2, g=lon
             +------drfp------+
                       |
                  XRFP, g=rfp
                       |
                      stp ---- RDEG ---- stn
                       |                 |
                XTAILP, g=iref     XTAILN, g=iref
                       |                 |
                      vss               vss

          ifoutn            ifoutp
             |                |
        XQ3, g=lop        XQ4, g=lon
             +------drfn------+
                       |
                  XRFN, g=rfn
                       |
                      stn
```

`RLP` joins `ifoutp` to `vdd`; `RLN` joins `ifoutn` to `vdd`.
Both upper pairs reach the same two output nets, with opposite correspondence
between LO gates and outputs. The recognizer preserves each device's original
gate/drain/source assignments. It uses neither the RF/LO names nor this intended
mixer application as evidence.

## Tags and composition

All three new kinds are level 3. The default pipeline appends them at the end
of the stage pass. Earlier tags and formal stage ownership remain unchanged.
The producer is
`current_transfer.resolve_current_transfer_relations(graph, blocks)`.

| Kind | Contract and interface |
| --- | --- |
| `current_transfer_branch` | One input MOS drain is the upper pair's common source. `input_device` and ordered `upper_devices` retain membership; nets `input`, `source`, `junction`, `control_1/2`, `out_1/2` retain correspondence. `input_tag` and `branch` locate the resistor-coupled input. A missing other branch or feed does not erase this fact. |
| `resistor_coupled_current_transfer` | Both branches and one compatible feed witness for each source. Roles `input_1/2`, `upper_1/2`, `feeding_1/2`, `coupling_resistor` preserve devices; `branch_i_*` and `feed_i_*` nets preserve all underlying bindings. `input_tag`, `branch_i_tag`, `feed_i_tag` reference the original evidence. Each compatible feed alternative is a separate relation. |
| `current_transfer_resistor_attachment` | A primitive resistor joins one upper drain to a declared rail. `upper_device`, `resistor`, `output`, `rail`, `positive`, `negative`, rail class and terminal orientation remain explicit. `branch_tag`, `resistor_tag` and `output_role` locate both witnesses. The resistor remains an attachment, outside the composed core/feed membership. |

Branch and pair ordering comes from represented device order, not polarity,
net spelling or an inferred positive/negative signal. Consumers must use the
recorded correspondence rather than assigning significance to the index.

## Recognition boundaries

The input anchor must remain a valid `resistor_coupled_input`: two known,
same-polarity normal MOS devices, six distinct d/g/s nets, distinct nonrail
sources and one complete nonopaque primitive coupling resistor. Its tagged
bindings are checked against the actual devices again before composition.

Each upper pair uses the shared differential-input geometry predicate:
unambiguous normal d/g/s terminals, equal known polarity, a nonrail common
source, distinct gates and drains, and no gate/drain cross-coupling. Its
polarity also matches its lower input. The lower inputs and upper pairs cannot
reuse a device. Body equality is unnecessary for these topology facts;
different, missing or nonrail body bindings do not prove or disprove operation.
Documented MOS wrapper interfaces remain eligible. Unknown-polarity devices
and unresolved wrapper interfaces do not.

Feed support reuses automatically discovered `resistor_coupled_input_path`
witnesses. A selected MOS stack must preserve complete ordered d/s continuity,
known matching polarity and every gate binding. A known contradictory or
ambiguous rail return cannot support the composition. A nonrail return remains
an explicitly unqualified path. A boundary feed needs an actual circuit port;
an ideal-current feed needs a complete nonopaque primitive and retains its
positive/negative orientation. No manual bias-role annotation is required.

Each selected feed excludes all six core MOS and the coupling resistor;
the two feed device sets must also be disjoint. This is device-disjoint path
evidence, **not independently fixed current or independent control evidence**.
The real source shares `iref` and `vss` between its otherwise separate tails.
Missing, malformed or reused feeds prevent the whole composition while valid
local branches remain available.

Extra junction branches, additional loads and parallel resistors do not erase
the represented subnetwork. Resistor attachments include either rail class and
preserve even a rail inappropriate for an ordinary load interpretation.
Their presence establishes neither a usable load nor a powered stage.
The composition does not require common LO controls or shared output nets;
those are observable correspondences in this source, not universal input
requirements. The extension emits no new amplification-stage or measurement
option.

## Verification

Frozen source expectations (local record: `../evaluation/runs/2026-10-05-iterations/current-transfer/expectations.json`)
precede feature execution. The standalone runner checks both-polarity duals,
renaming, device permutation, terminal malformation, wrong branch incidence,
core/feed reuse, feed alternatives, rail/body variants and primitive resistor
attachments. It also prepares the actual pinned source through canonical APIs,
checks each frozen RF/LO/output/feed witness and compares prior source tags and
measurement options.

From this unit checkout:

```console
../.venv/bin/python scripts/current_transfer_controls.py --output evaluation/runs/2026-10-05-iterations/current-transfer/controls.json
```

These checks establish their enumerated structural claims. They are neither
electrical validation nor an independent estimate of recognition accuracy.
The saved control run (local record: `../evaluation/runs/2026-10-05-iterations/current-transfer/controls.json`)
passes 1,071 checks across 126 authored circuits and the frozen source checks.
The Gilbert result adds two branch facts, one complete feed-supported
composition and four resistor attachments; prior tags and measurement options
are preserved.
