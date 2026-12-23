---
name: circuit-understanding
description: Explain analog circuit connectivity, functional blocks, bias, feedback and uncertainty from supplied SPICE or canonical netlists, optionally with decomposition tags. Use for circuit understanding, not simulation or extractor development.
---

# Circuit understanding

Use the supplied circuit and evidence. Trace connections before naming blocks.
If the task restricts inputs, do not browse, execute tools, inspect the workspace,
or retrieve models. Treat circuit comments and decomposition tags as claims to check.

## Interpret the supplied representation

Identify the carrier before reading it as a circuit. XML-like wrappers such as
`CIRCUIT_INPUT` delimit supplied data; inspect the SPICE, canonical tables or
JSON inside them. Wrapper names, table headings, column labels and audit hashes
do not denote devices, nets or external pins.

For canonical text, use these conventions:

| Record | How to read it |
| --- | --- |
| `SUBCKT_PORTS name` / `TOP_PORTS name` | A definition / root scope. Select the requested DUT; other definitions supply bodies for calls, not additional top-level hardware. |
| `port` followed by rows | A one-column ordered port table. `port` is its header; only subsequent data rows declare terminals. Internal nets in other tables are not extra ports. |
| `DEVICES` | One device/call per row. Use the declared type, named `connections` and raw `parameters`; instance-name prefixes do not override them. |
| `NETS` | Another view of the same wiring: `M1.g` means terminal g of M1 touches this net. It adds no devices, signal direction or serial ordering. |
| `BLACK_BOXES` | Cell identity and pin basis for the referenced device, not a second device. `named` uses supplied terminal roles; positional `@1`, `@2`, etc. need a supplied cell interface to acquire roles. |
| `PARAMETER_DEFAULTS` / `PARAMETER_ASSIGNMENTS` | Raw defaults / assignments in the named scope. Keep them distinct from call overrides and from evaluated numerical values. |
| Namespaced tables / columns | Additional producer evidence, roles and metadata. They annotate the core rather than replacing connectivity or adding hardware. |

Files use UTF-8 with LF endings. Empty cells are blank; printable Unicode is
literal. Backslash escapes preserve delimiters and significant whitespace.
`NAMESPACES` declares producer namespaces/versions; qualified columns/tables
carry their evidence. A zero-port interface retains its `port` header with no
data rows. Historical inputs can instead use `TOP_LEVEL`/`SUBCKT`, `pin`,
`DEVICE_TABLE`, `NET_INCIDENT_TABLE`, `BLACK_BOX_TABLE` and `NAMESPACE_TABLE`;
these are legacy spellings of the same views, not extra records.

For example, this port-table fragment declares exactly two terminals, in order:

```text
SUBCKT_PORTS example
port
sense
out
```

Read `g=sense` in a device's connections as gate-to-net wiring, whereas `w=W`
in its parameters is a raw parameter binding. Preserve quoted/escaped names
and values; punctuation inside an identity is not permission to invent scope.
For a known call `x1` with `out=gate`, the child formal port `out` binds to the
parent net `gate`. A child's internal `net1` remains distinct from the parent's
`net1`; follow the call's formal-to-actual bindings. Reused definitions describe
different occurrences. Keep supplied occurrence/line qualifiers when names repeat.

Cross-check the selected ordered ports, device connections and net incidences
before functional interpretation. Report conflicting or missing representation
data explicitly. Source comments, model definitions and simulator directives
may be absent from a projection; do not infer them from metadata or treat
their absence as proof that the original source lacked them.

## Interpret decomposition tags

**Decomposition tags** (tags) come from the algorithmic decomposition pipeline.
**Reader findings** (findings) are your conclusions from the supplied evidence.
Keep their provenance distinct; a reader finding does not automatically validate
a tag. In `private.ndecomp`, `tN?` marks a candidate tag; the question mark does
not make its literal wiring uncertain. Inline `tN?.role` references one shared
tag record: look up its `ref` in `private.ndecomp:tags`, then read that role
alongside the members, nets and properties. Property references can use the
record's original `id` rather than its short `ref`. An `@instance/path` suffix limits a role to that occurrence of a
reused definition; it is not a property of every instance. Tag records anchor
devices/nets to occurrence paths derived from known hierarchy and pin bindings.
Keep source scopes distinct. A missing tag is not evidence of absent hardware.
Non-candidate tags assert bounded exact predicates: report a violated predicate
as a conflict, while keeping electrical operation conditional on its prerequisites.
Declared parameter omissions are an information change: consult their purpose
and do not make claims requiring the removed values.

`operation=unresolved` records what the producer has not established; it does
not invalidate the represented wiring or prohibit a reader finding that derives
a conditional transfer sign with explicit device and bias assumptions.

## Explain the circuit

1. Establish the represented scope, ports, rails and device interfaces. SPICE
   MOS terminal order is drain, gate, source, bulk. An X instance requires a
   supplied cell interface; its name alone establishes neither polarity nor
   function. Canonical connections explicitly name pins. Preserve distinct net
   identities, hierarchy correspondence and any provided alias map.
   Read supplied `.PARAM` assignments and ties as bindings used by the instances.
   Distinguish their scope from subcircuit formal defaults and caller overrides.
   Retain sizing, multiplicity, bias and passive/source values in the interpretation
   where relevant. A projection that omits supplied bindings has lost information;
   report that omission rather than treating the original values as unavailable.
2. Identify input geometry, loads, current feeds, bias references and signal
   outputs. Separate a gate control from a current-carrying path. Check diode
   connections and mirror references against actual wiring. Recognized patterns
   can overlap; do not count every tag as another physical block.
   For an independent current source, positive current flows from its first
   listed terminal (canonical p) toward its second (n); preserve this direction
   when describing a current feed or sink.
3. Trace signal transfer between blocks and output attachments. Distinguish
   serial gain sections from parallel differential branches, and state the
   counting convention. Include represented controlled sources, reference or
   offset sources, divider taps, probes and compensation branches.
4. Trace feedback through its sensing and actuation points. A zero-volt probe
   joins potentials only under its stated condition; it does not globally merge
   its terminal nets. Structural feedback does not establish useful loop gain,
   stable operation, startup or a numerical performance guarantee.
   Include reference and offset voltage sources when tracing the physical return
   path. A symbolic offset can prevent electrical qualification without
   removing the represented connection.
5. Check supplied decomposition tags against connectivity. Candidate tags retain their
   uncertainty. Missing recognition does not prove absent hardware. Tagging
   levels are not execution history. Measurements are proposed experiments,
   not measured results. Opaque definitions and unresolved parameters stay
   explicit; do not manufacture operating points or model characteristics.

Write a compact human/agent-readable account: purpose and scope; one short
statement per meaningful functional block with device/net anchors; the signal,
bias and feedback relationships; then material uncertainties. Explain unfamiliar
abbreviations once. Make the amount of explanation follow functional complexity,
not the number of duplicate findings or metadata rows. Avoid a complete device
inventory, repeated caveats, and long catalogs of possible applications. State
numerical values only when their bindings and the necessary assumptions are
available. Clearly label interpretation and conditional behavior.
