# Body, P-well and N-well interfaces

Evaluation and research record paths below refer to local, unshipped evidence.
See [local evaluation and publication](local-evaluation.md).

The adopted project convention is: **an omitted body terminal means B=S**.
Body (`B`), P-well (`PW`) and N-well (`NW`) are independent optional roles and
may all be present on one transistor. An explicit body wins over the default;
neither well substitutes for it. This is the user's interface convention of
2026-10-05, not a deduction from a device name or hidden subcircuit internals.

```text
Named transistor interface       Resolved meaning

D G S                           B=S, no represented PW or NW
D G S PW NW                     B=S, PW and NW keep their own nets
D G S B PW NW                   B uses its explicit net; PW/NW stay separate

                 D
                 |
          G ---- MOS ---- B       body terminal, when exposed
                 |
                 S       PW      independent P-well terminal
                         NW      independent N-well terminal
```

The diagram shows interface roles, not a fabrication cross-section or a claim
that every technology exposes all six terminals. A concrete wrapper must still
have one exact declared physical pin order.

## Literal incidence and effective body

Canonical `Device.connections` remains the record of exposed terminals. No
parser change, synthetic physical pin or hidden body connection is inserted.
The separate immutable resolved view carries the convention:

```python
from netlist_decomposition import resolve_mos_terminals, device_capabilities

terminals = resolve_mos_terminals(device)
if terminals is not None:
    print(terminals.body, terminals.body_basis)
    print(terminals.pwell, terminals.nwell)

for capability in device_capabilities(circuit):
    print(capability.device, capability.net("body"), capability.body_basis)
    print(capability.terminals)  # Only represented physical terminals.
```

`MosTerminals.body_basis` is `explicit_terminal` or `implicit_source_tie`.
`DeviceCapability.effective_body` and `body_basis` expose the same distinction;
its `terminals` tuple contains only actual terminal bindings. `net("body")`
returns a represented body when present, otherwise the effective body. Saved
analysis and the `inspect_domains.py` example preserve these fields. The example
shows `effective_body`, `body_basis`, `physical_body_present` and all represented
body/well/isolation terminals separately.

The resolver accepts canonical `nmos`, `pmos` and generic `mosfet` with exactly
one nonempty named D/G/S and optional B/PW/NW. Standard role names are
case-insensitive. Generic `mosfet` gains an interface view but no polarity proof.
Unknown terminals, positional wrappers, duplicate or case-colliding roles, and
malformed exposed B/PW/NW reject this view. A present empty B is malformed,
not an omitted B eligible for the source tie. Original literal pin queries and
incidence remain literal; callers needing the convention use the resolved view.

## Opaque technology wrappers

The pin contract can be supplied without reading a wrapper's implementation.
Canonical preparation already accepts an exact external interface and type map:

```python
from spice_canonical.canonical_netlist import from_file

netlist = from_file(
    "design.spice", spice_format="eldo",
    external_subcircuits={"reviewed_hvnmos": ("d", "g", "s", "b", "pw", "nw")},
    device_type_map={"reviewed_hvnmos": "nmos"},
)
```

These are supplied technology facts, not guesses from `hvnmos` spelling.
The signature must match that cell variant exactly. A three-terminal variant
needs its actual three-terminal signature; optional semantic roles do not permit
shifting an unknown positional interface. Existing parsed subcircuit definitions
take precedence over an external signature, so this option describes an external
leaf rather than requesting that an available definition be silently ignored.
Model and opaque-cell identity remain available for later capability checks.

`DeviceCapabilityProfile` also supports explicit `body`, `pwell` and `nwell`
roles with arbitrary reviewed physical pin names, alongside isolation and thermal
roles. A complete matching profile without a body uses the same B=S convention.
Profiles retain their exact model/type/interface authority and channel behavior.
A DMOS profile remains oriented; the body default grants no ideal bidirectional
CMOS behavior. Unprofiled VDMOS or an unknown wrapper does not acquire polarity
merely because it has three terminals.

This change does not yet introduce one shared technology registry that drives
canonical extraction and every decomposition consumer. Custom profile pin names
work in capability/power discovery; structural, logic and clamp consumers still
use supported canonical named MOS interfaces. That remaining integration is an
explicit next architectural target rather than an implied capability.

## Consequences in the pipeline

| Consumer | Adopted behavior | Retained boundary |
| --- | --- | --- |
| Device capabilities | Separate physical B/PW/NW and effective body, including exact profiled wrappers | No operating-point or model qualification |
| Local power evidence | Source/body endpoint witnesses distinguish explicit ties from `implicit_source_body_tie` | Neither tie converts topology into powered supply authority |
| Analog output composition | Effective body and independent well bindings accompany output/feed relations; implicit body basis is recorded | No gain, bias-voltage or stability claim |
| Recurrence/level-transfer query | Each channel carries body, body basis, P-well and N-well | No state or voltage-transfer behavior |
| Static Boolean recognition | Three-terminal devices use effective B=S under the existing body-rail predicate | Explicit PW/NW preserve local truth tables but produce `unproved_well_domain`; they are excluded from HDL and qualified driver composition |
| Conditional clamps | Implicit body is accepted under the existing rail/model/driver predicates and recorded in assumptions | Exposed PW/NW require authority not yet available to this bounded clamp query; `unproved_clamp_well_domain` prevents promotion |

The existing body-rail predicate still matters. A three-terminal inverter with
sources on its declared channel rails can yield complete conditional Boolean
HDL. An upper series NMOS whose implicit body follows an internal source node
does not thereby gain a declared body-supply role. The same circuit with an
explicit B tied to that internal node receives the same qualification outcome.
Similarly, connecting PW or NW to a declared rail does not establish its model
or operating-domain authority merely by net equality.

The convention is saved as evidence. New fields have deserialization defaults
so old analysis artifacts remain readable, but loading does not rewrite an old
producer's missing body interpretation. Reanalyzing the canonical circuit applies
the current convention explicitly.

## Verification

The qualification report (local record: `../evaluation/BODY-WELLS-2026-10-05.md`) records the
frozen prospective expectations, implementation controls, independent
cross-consumer checks and preservation comparison against the preceding domain
iteration. Authored tests cover all eight B/PW/NW subsets, explicit overrides,
malformed terminals, opaque profiles, saved analysis, user-visible provenance,
and the distinction between useful topology and qualified Boolean/control
behavior. These checks do not constitute electrical simulation or foundry-model
validation.
