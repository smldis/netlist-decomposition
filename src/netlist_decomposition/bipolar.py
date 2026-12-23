"""Bounded bipolar incidence predicates, independent of operating assumptions."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from itertools import combinations
from typing import Iterable

from spice_canonical.canonical_netlist import Circuit, Device


@dataclass(frozen=True)
class BipolarTerminals:
    collector: str
    base: str
    emitter: str
    regions: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class BipolarStructure:
    kind: str
    members: tuple[str, ...]
    roles: tuple[tuple[str, tuple[str, ...]], ...]
    bindings: tuple[tuple[str, str], ...]
    polarity: str

    def to_dict(self) -> dict:
        return asdict(self)


def resolve_bipolar_terminals(device: Device) -> BipolarTerminals | None:
    """Known canonical NPN/PNP, explicit C/B/E and optional region contacts.

    Native ``s`` is canonical's substrate role. Arbitrary wrapper interfaces
    first require an exact technology contract; no model name supplies polarity.
    """
    if device.type not in {"npn", "pnp"} or device.black_box is not None:
        return None
    pins = {}
    for connection in device.connections:
        if not isinstance(connection.pin, str) or not isinstance(connection.net, str) or not connection.net:
            return None
        pin = connection.pin.casefold()
        if pin not in {"c", "b", "e", "s", "pw", "nw"} or pin in pins:
            return None
        pins[pin] = connection.net
    if not {"c", "b", "e"} <= pins.keys():
        return None
    return BipolarTerminals(pins["c"], pins["b"], pins["e"],
                            tuple((pin, pins[pin]) for pin in ("s", "pw", "nw") if pin in pins))


def bipolar_structures(circuit: Circuit, *, vdd_nets: Iterable[str] = (),
                       vss_nets: Iterable[str] = ()) -> tuple[BipolarStructure, ...]:
    """Return diode, mirror geometry and nonrail shared-emitter input geometry.

    These predicates do not establish forward-active operation, matched devices,
    current ratios, gain, reference temperature behavior or a complete stage.
    Bodies/wells are retained by the canonical/technology evidence and are not
    emitter substitutes. A shared-emitter input pair needs no manual bias label.
    """
    names = [d.name for d in circuit.devices]
    if len(set(names)) != len(names) or not all(names):
        raise ValueError("Bipolar structure queries require unique device occurrences")
    rails = frozenset((*vdd_nets, *vss_nets))
    resolved = [(d, t) for d in circuit.devices if (t := resolve_bipolar_terminals(d)) is not None]
    result = []
    for device, terminals in resolved:
        if terminals.collector != terminals.base or terminals.collector == terminals.emitter:
            continue
        result.append(BipolarStructure("bipolar_diode", (device.name,), (("device", (device.name,)),),
            (("collector_base", terminals.base), ("emitter", terminals.emitter)), device.type))
        for output, target in resolved:
            if (output.name == device.name or output.type != device.type or len({target.collector, target.base, target.emitter}) != 3
                    or target.base != terminals.base or target.emitter != terminals.emitter):
                continue
            result.append(BipolarStructure("bipolar_mirror_geometry", (device.name, output.name),
                (("reference", (device.name,)), ("output", (output.name,))),
                (("reference", terminals.base), ("output", target.collector), ("common_emitter", terminals.emitter)), device.type))
    normal = [(d, t) for d, t in resolved if len({t.collector, t.base, t.emitter}) == 3]
    for (left, a), (right, b) in combinations(normal, 2):
        if (left.type != right.type or a.emitter != b.emitter or a.emitter in rails
                or a.base == b.base or a.collector == b.collector
                or a.base == b.collector or b.base == a.collector):
            continue
        result.append(BipolarStructure("bipolar_shared_emitter_pair", (left.name, right.name),
            (("branch_1", (left.name,)), ("branch_2", (right.name,))),
            (("input_1", a.base), ("input_2", b.base), ("output_1", a.collector),
             ("output_2", b.collector), ("common_emitter", a.emitter)), left.type))
    return tuple(result)


def resolve_bipolar_structures(graph, blocks, kinds=None) -> None:
    """Default-pipeline adapter; the engine owns registration and tag numbering."""
    from .engine import BlockCandidate
    for relation in bipolar_structures(graph.circuit, vdd_nets=graph.vdd_nets, vss_nets=graph.vss_nets):
        if kinds is not None and relation.kind not in kinds:
            continue
        blocks.add(BlockCandidate(relation.kind, frozenset(relation.members), relation.roles, relation.bindings,
            (("polarity", relation.polarity), ("recognition", "terminal_geometry"), ("operation", "unresolved"))),
            rule="Bipolar local terminal geometry")
