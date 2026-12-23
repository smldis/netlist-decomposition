"""Resolved transistor terminals beside, never in place of, literal incidence.

For supported named MOS interfaces an omitted body means a source-tied body
(user convention, 2026-10-05). P-well and N-well remain independent optional
terminals; neither substitutes for an explicit body. This interface convention
does not authorize an ideal channel model or a powered operating point.
"""
from __future__ import annotations

from dataclasses import dataclass

from spice_canonical.canonical_netlist import Device


@dataclass(frozen=True)
class MosTerminals:
    drain: str
    gate: str
    source: str
    body: str
    body_basis: str
    pwell: str | None = None
    nwell: str | None = None

    def as_pins(self) -> dict[str, str]:
        """Return resolved roles, including effective B and represented wells."""
        pins = {"d": self.drain, "g": self.gate, "s": self.source, "b": self.body}
        if self.pwell is not None:
            pins["pw"] = self.pwell
        if self.nwell is not None:
            pins["nw"] = self.nwell
        return pins


def resolve_mos_terminals(device: Device) -> MosTerminals | None:
    """Resolve D/G/S with optional B/PW/NW, rejecting ambiguous interfaces.

    Standard role spelling is case-insensitive. Unknown types and positional
    wrappers need explicit preparation/profile authority; no internals or model
    names are inspected. A present malformed body is never treated as omitted.
    """
    if device.type not in {"nmos", "pmos", "mosfet"}:
        return None
    if device.black_box is not None and device.black_box.pin_basis != "named":
        return None
    pins = {}
    for connection in device.connections:
        if (not isinstance(connection.pin, str)
                or not isinstance(connection.net, str) or not connection.net):
            return None
        role = connection.pin.casefold()
        if role not in {"d", "g", "s", "b", "pw", "nw"} or role in pins:
            return None
        pins[role] = connection.net
    if not {"d", "g", "s"} <= pins.keys():
        return None
    return MosTerminals(pins["d"], pins["g"], pins["s"], pins.get("b", pins["s"]),
                        "explicit_terminal" if "b" in pins else "implicit_source_tie",
                        pins.get("pw"), pins.get("nw"))
