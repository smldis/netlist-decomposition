# Recurrence, level-transfer questions and conditional control effects

Evaluation and research record paths below refer to local, unshipped evidence.
See [local evaluation and publication](local-evaluation.md).

`explain_level_transfer` answers a bounded structural question: which exact
devices couple gate to opposite drain, which opposite-polarity branch paths
attach their two nodes to a common reference, and what do we know about those
branches' controls? Its result is a **neutral recurrence explanation**, not a
level-shifter classification. A latch or an analog cross-coupled load can satisfy
the same literal relations.

```python
from netlist_decomposition.control_drivers import bind_control_logic
from netlist_decomposition.level_transfer import explain_level_transfer
from netlist_decomposition.power_domains import discover_power_domains

# circuit is an already extracted canonical Circuit.
power = discover_power_domains(circuit)
result = explain_level_transfer(circuit, power_evidence=power)
print(result.to_dict())

# Existing reviewed logic context can add control functions. These rail roles
# are evidence already available to the caller, not inferred from net names.
view = bind_control_logic(circuit, vdd_nets=known_high, vss_nets=known_return)
result = explain_level_transfer(circuit, power_evidence=power, control_view=view)
```

The optional control and power evidence must belong to the exact canonical
circuit; changed digests or scopes are rejected. The query never parses or
reruns Boolean recognition. Bound control views retain their integrity checks;
supplied power facts retain their producer's authority and conditions. A linked
topology-only supply pair does not become an established powered domain.

## Exact structural predicate

A `CrossCoupledCore` requires two different canonical NMOS or PMOS devices of
the same known polarity, each with exactly one nonempty D/G/S and valid optional
B/PW/NW terminals. Their
sources match, their drains differ, and each gate connects to the other drain.
The shared source differs from both drains. Each channel retains effective
body, its explicit or implicit source-tie basis, independent P-well/N-well and
exact named model/cell identities. Unknown polarity, malformed interfaces or
unreviewed extra isolation terminals remain excluded. See the
[body/well convention](body-well-interfaces.md).

For each core node, the query follows oriented drain-to-source paths through
complete devices of the opposite polarity. A `RecurrenceBranches` relation
requires two paths ending on the same net, outside the core's two nodes and
shared source, with no reused device across the paths. Paths never pass through
a core node. A shared downstream tail therefore cannot become two disjoint
branch witnesses: the common junction itself remains a valid earlier endpoint.

The shared source and branch reference are literal endpoints; either may be
an internal analog node or a floating reference. No supply identity is inferred
from spelling. The output includes all common-endpoint alternatives, ordered
channel members and terminal facts, controls shared between the branches, and
controls connected to that core's recurrence nodes. Every noncore attachment
to those nodes remains visible. Overlapping cores remain overlapping.

Default search limits are depth 4 and 64 path prefixes per core node. The
result records both bounds and `paths_truncated` when more eligible paths may
exist. Maximum accepted settings are depth 16 and 1024 path prefixes. This is
an explicit bounded query, not a claim of exhaustive arbitrary network coverage.

## What complementary controls mean

Existing `explain_control_driver` tables supply control functions with all their
transitive binary prerequisites, library/model provenance and channel-supply
roles. A gate-only declared external input may also appear as an
`assumed_binary_port` identity. Its source and voltage domain remain unproved.

The comparison enumerates the union of both functions' binary inputs, bounded
at 12 by default. It retains aligned tables and a counterexample valuation
where relevant:

| Status | Meaning |
| --- | --- |
| `proved_binary_functions` | The two independently qualified functions differ on every represented binary input valuation. |
| `not_complementary_binary_functions` | An allowed valuation makes the functions equal; the counterexample is retained. |
| `unproved` | Evidence or the input bound is insufficient, or two distinct external ports have no represented relationship. |

Two independent ports named `in` and `in_n` remain unproved. An input and its
qualified inverter output can be complementary under binary assumptions. That
does not establish compatible analog voltage levels, transistor gate limits,
timing, successful regeneration or a stateless transfer function. Complementary
entry controls also do not qualify every later channel: series enables and
recurrence-dependent controls are retained separately.

## What the available source circuits now reveal

The three complete pinned definitions come from one public SKY130 I/O library
revision. They are HV CMOS witnesses, not three independent BCD lineages or
qualified mixed DMOS/CMOS circuits. Source hashes and upstream line ranges are
in the BCD manifest (local record: `../evaluation/fixtures/bcd/sources.json`); literal role
expectations were frozen in
the prospective fixture (local record: `../evaluation/fixtures/level-transfer/expectations.json`)
before running this feature.

For the six-device `sky130_fd_io__refgen_ls`:

```text
                    vcc_io
                +------+------+
                |             |
          XI533 pMOS       pMOS XI534
 gate = net37   |             |   gate = out_t_n
                |             |
             out_t_n         net37
                |             |
          XI536 nMOS       nMOS XI535
 gate = in      |             |   gate = in_n
                +-----vgnd----+

 out_t_n also drives XI44/XI45, a separate local output inverter.
```

The result exposes the exact XI533/XI534 core and XI536/XI535 branches. It keeps
the external input relationship unresolved and retains both output-inverter
gate attachments. It does not export the translation core as combinational HDL.

| Source | New inspectable result | Important remaining condition |
| --- | --- | --- |
| `refgen_ls` | One PMOS recurrence core and its two single-device NMOS branches. | `in`/`in_n` complementarity and input-domain compatibility are unknown. |
| `pwrdet_lshv2hv_0` | NMOS and PMOS recurrence cores on `cross1`/`cross2`; exact XI22→XI3 and XI21→XI32 controlled paths; six PMOS-core branch alternatives. | `ab`/`abb` are complementary binary functions in `(vpwrin, vgnd)`, while the core source is `vpwrout`; no voltage-transfer qualification follows. |
| `amx_ls_bkp` | Two overlapping PMOS cores, the XI272→XI278 path, direct XI273 branch and powerdown attachments. | `outb_hv` participates in another recurrence core; series and powerdown controls prevent an isolated stateless interpretation. |

For `pwrdet`, the shared series control is explicitly `pd_hvb = !pd_hv` under
the existing output-domain binary proof. Reset-like XI29 is retained as another
branch; its net name alone creates no reset contract. For all three examples,
existing complete-HDL abstention is preserved.

## Control-to-analog interface explanations

`explain_control_effects` joins the existing
[qualified clamp query](control-drivers.md) and
[explicit ideal switch query](analysis.md) to the actual recognized structure
interfaces:

```python
from netlist_decomposition.control_effects import explain_control_effects

effects = explain_control_effects(
    analysis, controls={"A": 1, "B": 1}, channel_models=reviewed_models
)
```

An analysis may hold a bound flat control view, or the caller can supply its
exact matching `control_view`. Without it, switch queries remain available and
the missing clamp evidence is reported. Supplied bare analysis tags retain the
analysis API's trusted-producer semantics; this consumer does not reprove them.

Each clamp effect includes the complete original clamp/driver evidence, its
`conducting`, `open` or `unknown` ideal channel state under the query, compatible
truth-table rows, and recognized tags connected through exact named terminals
or bound roles. Partial assignments cofactor the table: an AND-driven clamp is
open for `A=0` even if `B` is unspecified. Conditions on represented intermediate
or target driver nets are also respected; contradictory assignments raise an
error rather than silently selecting a state.

The authored NAND→INV→MC example now exposes a single chain from binary inputs
to the `bias` interface of the recognized mirror. It retains MREF's diode/gate
connection, MOUT's gate, IREF and the opposing MPOS. `A=B=1` connects MC's channel
conditionally; it does **not** establish forced bias voltage or mirror shutdown.
The public chopper retains four separately conditioned parallel channels, with
straight, crossed and unassigned-control cases matching the existing switch
query. No clock complementarity or internal control value is guessed.

Clamp and transmission-channel evidence have deliberately different strengths:
clamps require reviewed channel-model and local driver-domain authority;
switch queries retain the existing explicit ideal-switch interpretation, whose
thresholds, voltage range, body effects and power status remain unvalidated.

## Verification and research boundary

Run the standalone controls with the containing ASS interpreter:

```sh
../.venv/bin/python scripts/level_transfer_controls.py \
  --output evaluation/runs/2026-10-05-domain-iteration/level-transfer
```

The controls cover the three pinned source definitions and authored latch,
analog-source, malformed-interface, branch orientation/reuse, naming,
scope/digest, input-bound and truncation cases. Source examples also undergo
device/net renaming and input-order perturbation. The independent expected
inverter/AND tables and frozen literal source roles are checked separately from
the implementation's result projection. Saved analysis queries are exercised
with recognition patched to fail if called.

No stable-state solver or complete level-transfer HDL is introduced. Before
either is useful, the project needs independent device capability and powered
domain evidence, input requirements, feedback/state semantics and validation
against a suitable electrical or reviewed cell contract. Treating an ideal
cross-coupled switch network as a stateless gate would hide exactly the
conditions this inspection is intended to expose.
