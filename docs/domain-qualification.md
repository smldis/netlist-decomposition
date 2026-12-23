# Reference-relative device requirements

`qualify_device_domains(saved)` checks declared terminal-to-terminal voltage
limits against exact represented source constraints. It works with floating
references: a common offset on every relevant node leaves VGS, VDS and well/body
checks unchanged. It does not pick a global ground or derive voltages from a
MOS operating point.

```python
from netlist_decomposition import relative_voltage, qualify_device_domains

drive = relative_voltage(saved.power_evidence, "gate", "source")
requirements = qualify_device_domains(saved)
```

Every check retains its positive/negative roles, bound nets, declared bounds,
authority, observed value, source witnesses and reason. Status is `established`,
`contradicted` or `unresolved`. Contradictory source components invalidate even
an otherwise known voltage within that component. Exact rational arithmetic
avoids cancellation at large floating common-mode offsets.

Limits come from reviewed device profiles or the [TOML contract](technology-contracts.md).
They are not guessed from device names, nominal technology voltages or drain
ratings. Explicit B wins; absent B uses effective B=S. PW, NW and substrate
contacts remain independent. Multiple contacts for one region are preserved;
a role-based limit needs one unambiguous bound net for that role. The literal
technology binding supplies even those region contacts omitted from the
functional conduction view.

The device summary covers only the declared static requirements. Passing every
listed limit does not establish safe operating area, isolation, dynamic stress,
bootstrap charge, switching reliability or a complete powered model. Missing
limits remain unresolved. DMOS retains oriented technology authority and is not
promoted to an ideal bidirectional CMOS switch.

`scripts/domain_qualification_controls.py` checks source offsets of 0, 100,
-200 and 1e30 with unchanged differential voltages, explicit/implicit body,
substrate constraints outside the conduction graph, violations, absent evidence,
contradictory sources, renaming and saved round trips. Its numerical bounds are
authored API controls, not PDK ratings. Actual high-voltage source findings and
the remaining mixed-technology acquisition task are in [BCD exploration](bcd-exploration.md).
Exact reviewed functions between separate local domains use the complementary
[transfer-contract query](domain-transfer.md); device-limit success alone cannot
authorize such a function.
