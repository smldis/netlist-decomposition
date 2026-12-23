# Practical review of supply evidence and analog output composition

Evaluation and research record paths below refer to local, unshipped evidence.
See [local evaluation and publication](local-evaluation.md).

The new APIs make concrete inspection tasks easier on existing circuits:
automatic source/reference facts are saved with the analysis, and new analog
output tags retain enough role and witness information to explain their exact
connections. This review operated lanes A/C and shared analysis independently
of their implementation authors. It does not assess the reviewer's own
level-transfer lane, use held-out circuits, or establish electrical accuracy.

Nine existing development scopes passed **105 task/integration checks**. The
questions (local record: `../evaluation/runs/2026-10-05-domain-iteration/usability-review/questions.json`)
were written before running the new consumer example. Per-scope snapshots,
summaries, source hashes and detailed checks are in
the evidence (local record: `../evaluation/runs/2026-10-05-domain-iteration/usability-review/evidence.json`).

| Engineer's question | Observed answer | Remaining boundary |
| --- | --- | --- |
| Which local source/reference pairs are represented in the three SKY130 I/O examples? | All expected external pairs appear without passing rail names to power discovery; intermediate roots and exact extended paths remain visible. | Every result is topology-only; no powered or voltage-compatible domain is established. |
| Where are Infineon body/well connections relative to the signal-current paths? | The vcomp amplifier preserves `inh_bulk_n`/`inh_bulk_p` separately from `inh_hsup`/`inh_lsup` and the `ibn_2u5_ai` current-input root. The bandgap exposes its extended return paths. | Both retain zero Boolean gates. Source paths do not supply missing body/interface or model authority. |
| Does the open RL input tail reach a represented return? | The stored oriented path includes XM5 and reaches `vss`; the intermediate `x1/net2` root remains separate. | External bias, symbolic values and opaque feedback wrappers remain unresolved. |
| Are both RL parent instances and the probe retained distinctly? | Separate `vdd`/`gnd` and `vdd1`/`gnd` path facts survive; Vprobe2 remains a 0 V constraint between `probe` and `net4`. | The probe does not become an unconditional wire. Symbolic supplies remain unresolved and the second occurrence gains no false closed loop. |
| What feeds the super-follower feedback node? | One query returns XM1/XM2, XMPB's ordered feed, its current-bias witness and exact `na`/`vout`/return bindings. CC remains an attached device outside the owned feed. | No ordinary follower stage, buffer function or stability claim follows. |
| What drives each gate of the LOADBench final output pair? | The stored relation maps Nmos7 to `outsecondstage` and Pmos12 to `outfirststage`, with the precise candidate/formal producer tags and output roles. | Device-disjoint producers do not imply independent controls: their existing upstream/downstream connection is preserved. |
| Can another tool reuse those answers without running the pipeline? | All nine saved analyses and the example CLI reproduce their summaries while source parsing, discovery and recognition are patched to fail if called. | Old snapshots lacking power evidence retain that absence. New facts require explicit re-analysis. |

The six previously surveyed analog scopes preserve their complete prior
measurement records. Additional output relations are useful inspection
evidence; their count is not a new stage count or a circuit success rate.

## Runnable example

The example uses public package APIs and canonical's public artifact reader:

```sh
# Existing review artifact: exact feed and witness roles around na.
../.venv/bin/python examples/inspect_domains.py \
  --load-analysis evaluation/runs/2026-10-05-domain-iteration/usability-review/parallel--buf_001_super_follower.analysis.json \
  --net na

# Create an analysis from a canonical custom-text artifact.
../.venv/bin/python examples/inspect_domains.py \
  --canonical evaluation/runs/2026-10-05-domain-iteration/usability-review/super-follower.canonical.txt \
  --vdd vdd --vss vss --save /tmp/super-follower.analysis.json --net na
```

The second command's rail flags provide the existing analog-recognition
context. Supply discovery itself receives no rail labels. Discovered roots
are never silently promoted into that context. Run without flags to inspect
independent power facts while leaving rail-dependent recognition unqualified.

`--net` selects an exact scoped net, including a body net such as
`inh_bulk_n`. The projection includes source-root evidence with authority,
body/isolation facts, model identities, unresolved issues and matching analog
output relations. For each relation it resolves stored witness IDs to their
producer kind, members and net roles, so an engineer need not manually repeat
those joins. No inference comes from displayed names.

## Friction still visible

The new output tags are available through `relations`, but their vocabulary is
not projected into `relation_edges`/`typed_paths`. A default typed path from a
producer stage to its new `stage_driven_output_pair` is therefore empty even
when the explicit tag contains the exact gate connection. The example resolves
these witnesses directly. Extending typed paths requires an explicit edge
meaning; treating feedback feeds or dual control gates as ordinary serial
stages would lose the distinctions the relations preserve.

`discover_power_domains` reports evidence, not a selected operating supply
configuration. Root candidates may include internal analog and switched nodes.
Automatic power qualification, signal voltage compatibility and safe device
limits remain separate work. The present API supports a reviewable list of
facts without forcing the caller to provide bias-role labels; it does not yet
replace every declared rail argument elsewhere in the recognizer.

Run this bounded review from the unit:

```sh
../.venv/bin/python scripts/domain_usability_controls.py \
  --output evaluation/runs/2026-10-05-domain-iteration/usability-controls.json
```

No shared runtime was edited during the review. No pytest, OTA verifier,
analog simulation or reserved-source inspection ran.
