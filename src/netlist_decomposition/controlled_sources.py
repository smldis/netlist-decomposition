"""Native voltage-controlled source interfaces, without interpreting equations."""
from .engine import BlockCandidate, BlockIndex, CircuitGraph
from .power_domains import _number


def resolve_controlled_sources(graph: CircuitGraph, blocks: BlockIndex) -> None:
    """Retain exact E/G control and output pairs as conditional transfer evidence.

    Symbolic coefficients remain literal, not solved or assumed positive.
    Arbitrary behavioral expressions and opaque models need their own contracts.
    """
    for device in graph.circuit.devices:
        if device.type not in {"vcvs", "vccs"} or device.black_box is not None:
            continue
        connections = {pin.pin: pin.net for pin in device.connections}
        if (len(device.connections) != 4 or set(connections) != {"p", "n", "cp", "cn"}
                or any(not value or value.casefold().startswith("poly(") for value in connections.values())
                or connections["p"] == connections["n"] or connections["cp"] == connections["cn"]):
            continue
        gains = [p.value for p in device.parameters if p.name == "gain"]
        if len(gains) != 1 or not gains[0].strip() or _number(gains[0]) == 0:
            continue
        blocks.add(BlockCandidate(
            "voltage_controlled_transfer", frozenset((device.name,)),
            roles=(("source", (device.name,)),),
            nets=(("in_1", connections["cp"]), ("in_2", connections["cn"]),
                  ("out_1", connections["p"]), ("out_2", connections["n"])),
            properties=(("source_type", device.type),
                        ("output_quantity", "voltage" if device.type == "vcvs" else "current"),
                        ("gain_literal", gains[0]), ("operation", "unresolved"))),
            rule="Native voltage-controlled source interface")
