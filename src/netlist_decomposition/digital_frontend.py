"""Identify exact reviewed digital cells before analog structure matching.

The analog projection retains every occurrence and every physical port/load.
Only exact library-recognized occurrences become inert digital boundaries;
flattened transistor groups and cell-name substrings never imply ownership.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from spice_canonical.canonical_netlist import Circuit
from .control_drivers import ControlLogicView, bind_control_logic, validate_control_logic
from .logic import LogicCellContract, LogicResult, LogicInputLoad, circuit_digest, recognize_logic
from .sequential import SequentialCellContract, SequentialResult, recognize_sequential


@dataclass(frozen=True)
class DigitalCellBoundary:
    instance: str
    cell: str
    kind: str
    members: tuple[str, ...]
    inputs: tuple[tuple[str, str], ...]
    outputs: tuple[tuple[str, str], ...]
    high: tuple[tuple[str, str], ...]
    low: tuple[tuple[str, str], ...]
    provenance: tuple[str, ...]
    basis: str


@dataclass(frozen=True)
class DigitalFrontResult:
    original_circuit: Circuit
    circuit_sha256: str
    analog_circuit: Circuit
    analog_sha256: str
    library_result: LogicResult
    complete_logic: LogicResult
    control_view: ControlLogicView
    sequential: SequentialResult
    cells: tuple[DigitalCellBoundary, ...]
    correspondence: tuple[tuple[str, tuple[str, ...]], ...]
    remainder: tuple[str, ...]
    assumptions: tuple[str, ...] = (
        "Reviewed exact cell identity, ports and function establish digital ownership; spelling alone does not.",
        "The analog view preserves physical port incidence and unknown remainder; it changes no electrical net identity.",
        "Local functions retain their original power, loading and boundary qualification.",
    )


def prepare_digital_front(circuit: Circuit, *, library: Iterable[LogicCellContract] = (),
                          definitions: Iterable[Circuit] = (), sequential_library: Iterable[SequentialCellContract] = (), vdd_nets: Iterable[str] = (),
                          vss_nets: Iterable[str] = (), max_inputs: int = 6,
                          max_devices: int = 32) -> DigitalFrontResult:
    """Recognize reviewed library cells first, then retain complete scoped logic.

    Preserved hierarchical cells must reach this function before blind flattening.
    The API cannot reconstruct an erased occurrence boundary from transistor names.
    A second ordinary logic pass on the original scope combines known cells and
    residual static functions, retaining exact attachment and domain checks.
    """
    library, definitions, sequential_library = tuple(library), tuple(definitions), tuple(sequential_library)
    if {c.cell for c in library} & {c.cell for c in sequential_library}:
        raise ValueError("One exact cell identity cannot carry both combinational and state contracts")
    high, low = tuple(vdd_nets), tuple(vss_nets)
    state = recognize_sequential(circuit, library=sequential_library, vdd_nets=high, vss_nets=low)
    occurrences = {d.name: d for d in circuit.devices}
    loads = []
    for instance in state.cells:
        device, contract = occurrences[instance.instance], instance.contract
        terminals = (tuple(f"@{contract.pins.index(pin) + 1}" for pin in contract.inputs)
                     if device.black_box and device.black_box.pin_basis == "positional" else contract.inputs)
        loads.append(LogicInputLoad(instance.instance, contract.cell, terminals,
            instance.net(contract.channel_high), instance.net(contract.channel_low), contract.provenance))
    first = recognize_logic(circuit, library=library, definitions=definitions,
        vdd_nets=high, vss_nets=low, max_inputs=max_inputs, max_devices=max_devices,
        recognize_transistors=False, input_loads=loads)
    view = bind_control_logic(circuit, library=library, definitions=definitions,
        vdd_nets=high, vss_nets=low, max_inputs=max_inputs, max_devices=max_devices, input_loads=loads)
    contracts = {contract.cell: contract for contract in library}
    devices = {device.name: device for device in circuit.devices}
    cells = []
    for gate in first.gates:
        if len(gate.members) != 1 or gate.basis == "static_cmos":
            raise ValueError("A digital front cell must have one exact preserved library occurrence")
        member, = gate.members
        device = devices[member]
        contract = contracts[gate.cell]
        pins = {connection.pin: connection.net for connection in device.connections}
        # The library recognizer already resolved exact positional contracts;
        # use its concrete physical contract order for that represented variant.
        if set(pins) != set(contract.pins):
            pins = {pin: pins[f"@{i}"] for i, pin in enumerate(contract.pins, 1)}
        cells.append(DigitalCellBoundary(member, gate.cell, "combinational", (member,),
            tuple((pin, pins[pin]) for pin in contract.inputs),
            tuple((out.pin, pins[out.pin]) for out in contract.outputs),
            tuple((pin, pins[pin]) for pin in contract.high_pins),
            tuple((pin, pins[pin]) for pin in contract.low_pins), gate.provenance, gate.basis))
    for instance in state.cells:
        contract = instance.contract
        cells.append(DigitalCellBoundary(instance.instance, contract.cell, "sequential", (instance.instance,),
            tuple((pin, instance.net(pin)) for pin in contract.inputs), ((contract.output, instance.net(contract.output)),),
            tuple((pin, instance.net(pin)) for pin in contract.high_pins),
            tuple((pin, instance.net(pin)) for pin in contract.low_pins), (contract.provenance,), "reviewed_library_state"))
    known = {cell.instance for cell in cells}
    analog = replace(circuit, devices=tuple(replace(device, type="recognized_digital_boundary")
                    if device.name in known else device for device in circuit.devices))
    result = DigitalFrontResult(circuit, circuit_digest(circuit), analog, circuit_digest(analog), first,
        view.result, view, state, tuple(cells), tuple((cell.instance, cell.members) for cell in cells),
        tuple(device.name for device in circuit.devices if device.name not in known))
    validate_digital_front(circuit, result)
    return result


def validate_digital_front(circuit: Circuit, front: DigitalFrontResult) -> None:
    """Validate scope and lossless port projection; supplied function evidence is trusted."""
    if circuit != front.original_circuit or circuit_digest(circuit) != front.circuit_sha256:
        raise ValueError("Digital front evidence belongs to a different original circuit")
    if circuit_digest(front.analog_circuit) != front.analog_sha256:
        raise ValueError("Digital analog projection changed after binding")
    validate_control_logic(front.control_view)
    if front.control_view.circuit != circuit or front.control_view.result != front.complete_logic:
        raise ValueError("Digital control view differs from the original scope")
    if replace(front.analog_circuit, devices=circuit.devices) != circuit:
        raise ValueError("Digital projection changed circuit ports, parameters or identity")
    if front.sequential.circuit != circuit or front.sequential.circuit_sha256 != front.circuit_sha256:
        raise ValueError("Digital state evidence differs from the original scope")
    if front.library_result.recognize_transistors or any(g.basis == "static_cmos" for g in front.library_result.gates):
        raise ValueError("Digital front first pass must be library-only")
    if len(front.analog_circuit.devices) != len(circuit.devices):
        raise ValueError("Digital projection lost represented occurrences")
    known = {cell.instance for cell in front.cells}
    if len(known) != len(front.cells) or any(cell.members != (cell.instance,) for cell in front.cells):
        raise ValueError("Digital front requires distinct exact occurrence ownership")
    expected_known = {name for gate in front.library_result.gates for name in gate.members} | {cell.instance for cell in front.sequential.cells}
    if known != expected_known or not known <= {d.name for d in circuit.devices}:
        raise ValueError("Digital ownership differs from the exact recognized occurrences")
    if front.correspondence != tuple((cell.instance, cell.members) for cell in front.cells):
        raise ValueError("Digital occurrence correspondence differs from ownership")
    if front.remainder != tuple(d.name for d in circuit.devices if d.name not in known):
        raise ValueError("Digital remainder differs from preserved unknown occurrences")
    if front.library_result.circuit != circuit.name or front.library_result.pins != circuit.pins:
        raise ValueError("Digital first pass differs from the original interface")
    gates = {next(iter(gate.members)): gate for gate in front.library_result.gates if len(gate.members) == 1}
    state = {cell.instance: cell for cell in front.sequential.cells}
    devices = {d.name: d for d in circuit.devices}
    for cell in front.cells:
        represented = devices[cell.instance]
        ports = (*cell.inputs, *cell.outputs, *cell.high, *cell.low)
        if (len(ports) != len(represented.connections) or len({p for p, n in ports}) != len(ports)
                or not all(isinstance(p, str) and p and isinstance(n, str) and n for p, n in ports)):
            raise ValueError("Digital boundary does not preserve distinct physical roles")
        if not (represented.black_box and represented.black_box.pin_basis == "positional"):
            if dict(ports) != {p.pin: p.net for p in represented.connections}:
                raise ValueError("Digital boundary roles differ from physical named bindings")
        if cell.instance in gates:
            gate = gates[cell.instance]
            if (cell.kind != "combinational" or cell.cell != gate.cell or cell.basis != gate.basis
                    or cell.provenance != gate.provenance or tuple(n for p, n in cell.inputs) != gate.inputs
                    or tuple(n for p, n in cell.outputs) != tuple(o.pin for o in gate.outputs)
                    or {n for p, n in cell.high} != set(gate.high_nets) or {n for p, n in cell.low} != set(gate.low_nets)
                    or not any(replace(g, id="") == replace(gate, id="") for g in front.complete_logic.gates)):
                raise ValueError("Digital boundary differs from its complete scoped combinational evidence")
        else:
            instance = state[cell.instance]
            contract = instance.contract
            expected = DigitalCellBoundary(instance.instance, contract.cell, "sequential", (instance.instance,),
                tuple((pin, instance.net(pin)) for pin in contract.inputs), ((contract.output, instance.net(contract.output)),),
                tuple((pin, instance.net(pin)) for pin in contract.high_pins),
                tuple((pin, instance.net(pin)) for pin in contract.low_pins), (contract.provenance,), "reviewed_library_state")
            if cell != expected:
                raise ValueError("Digital boundary differs from its separate state contract")
    for original, projected in zip(circuit.devices, front.analog_circuit.devices):
        expected = replace(original, type="recognized_digital_boundary") if original.name in known else original
        if expected != projected:
            raise ValueError("Digital projection changed pins, identity, metadata or unknown remainder")


def digital_front_candidates(front: DigitalFrontResult):
    """Build inspectable engine candidates without a top-level engine import."""
    from .engine import BlockCandidate
    return tuple(BlockCandidate("known_digital_cell", frozenset(cell.members),
        (("occurrence", cell.members),),
        tuple((f"input:{pin}", net) for pin, net in cell.inputs)
        + tuple((f"output:{pin}", net) for pin, net in cell.outputs)
        + tuple((f"high:{pin}", net) for pin, net in cell.high)
        + tuple((f"return:{pin}", net) for pin, net in cell.low),
        (("cell", cell.cell), ("digital_kind", cell.kind), ("basis", cell.basis),
         ("boundary", "all_physical_ports_retained"), ("provenance", " | ".join(cell.provenance))))
        for cell in front.cells)
