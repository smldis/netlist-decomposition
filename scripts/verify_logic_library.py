"""Verify four pinned SkyWater cells and a composed library chain against HDL.

Canonical transistor connectivity supplies the derived functions. The upstream
functional Verilog and frozen prospective tables supply separate expectations.
This is exhaustive binary HDL validation, not electrical or timing simulation.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, replace
from datetime import datetime, timezone
import hashlib
from itertools import product
import json
from pathlib import Path
import re
import subprocess
import sys

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))

from spice_canonical.canonical_netlist import BlackBox, Connection, from_text  # noqa: E402
from netlist_decomposition.logic import (  # noqa: E402
    circuit_digest, evaluate_logic, export_combinational_verilog,
    recognize_logic, verify_logic_cell,
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def command(argv):
    result = subprocess.run([str(arg) for arg in argv], capture_output=True, text=True, check=False)
    record = {"argv": [str(arg) for arg in argv], "returncode": result.returncode,
              "stdout": result.stdout, "stderr": result.stderr}
    if result.returncode:
        raise RuntimeError(json.dumps(record))
    return record


def extract(case):
    """Apply only the prospectively recorded type and positional-pin maps.

    from_text preserves source pin case; it deliberately has no external-pin
    map argument. Undefined model wrappers therefore retain @1...@4 until this
    explicit, arity-checked manifest mapping supplies d/g/s/b identities.
    """
    source = UNIT / case["path"]
    if digest(source) != case["expected_sha256"]:
        raise ValueError(f"Frozen source digest mismatch: {source}")
    parsed = from_text(source.read_text(), spice_format=case["spice_format"],
                       device_type_map=case["model_types"])
    definition = next(circuit for circuit in parsed.subcircuits if circuit.name == case["circuit"])
    devices, mappings = [], []
    for device in definition.devices:
        if device.black_box is None or device.black_box.cell not in case["external_subcircuits"]:
            raise ValueError(f"No explicit model-wrapper interface for {device.name}")
        cell = device.black_box.cell
        pins = tuple(case["external_subcircuits"][cell])
        actual = {connection.pin: connection.net for connection in device.connections}
        expected = tuple(f"@{i}" for i in range(1, len(pins) + 1))
        if (device.black_box.pin_basis != "positional" or len(actual) != len(device.connections)
                or set(actual) != set(expected)):
            raise ValueError(f"Unexpected model-wrapper occurrence interface for {device.name}")
        mapped = tuple(Connection(pin, actual[position]) for pin, position in zip(pins, expected))
        devices.append(replace(device, connections=mapped, black_box=BlackBox(cell, "named")))
        mappings.append({"device": device.name, "cell": cell, "canonical_type": device.type,
                         "positional_formals": list(pins), "connections": [asdict(pin) for pin in mapped]})
    return replace(definition, devices=tuple(devices)), {
        "diagnostics": [asdict(item) for item in parsed.diagnostics], "explicit_wrapper_mappings": mappings,
        "diagnostic_resolution": "Undefined model wrappers resolved only through frozen explicit type/pin maps; no model body inferred",
    }


def compare_hdl(folder, result, outputs, ordered_inputs, reference_source, reference_modules, compiler, runtime):
    """Compile exported assignments and upstream model instantiations together."""
    folder.mkdir(parents=True, exist_ok=True)
    exported = export_combinational_verilog(result, module_name="derived_logic", require_complete=True)
    hdl_path = folder / "derived.v"
    hdl_path.write_text(exported.verilog)
    save(folder / "export.json", exported.to_dict())
    names = dict(exported.net_identifiers)
    input_signals = {net: f"input_{index}" for index, net in enumerate(ordered_inputs)}
    output_signals = {net: f"observed_{index}" for index, net in enumerate(exported.outputs)}
    connections = [f".{names[net]}({input_signals[net]})" for net in exported.inputs]
    connections += [f".{names[net]}({output_signals[net]})" for net in exported.outputs]
    bench = ["`timescale 1ns/1ps", "module testbench;",
             "  reg " + ", ".join(input_signals.values()) + ";",
             "  wire " + ", ".join(output_signals.values()) + ";",
             "  derived_logic dut (" + ", ".join(connections) + ");"]
    bench.extend(reference_source(input_signals))
    bench += ["  initial begin"]
    expected_rows = []
    for index, bits in enumerate(product((0, 1), repeat=len(ordered_inputs))):
        values = dict(zip(ordered_inputs, bits))
        evaluated = evaluate_logic(result, values)
        expected_rows.append({"index": index, "inputs": values,
                              "python_outputs": {net: evaluated[net] for net in outputs}})
        bench += [f"    {input_signals[net]} = 1'b{bit};" for net, bit in values.items()]
        bench.append("    #1;")
        for output_index, output in enumerate(outputs):
            observed, reference = output_signals[output], f"reference_{output_index}"
            bench.append(f'    $display("VECTOR {index} {output_index} %b %b", {observed}, {reference});')
            bench.append(f'    if ({observed} !== {reference}) $fatal(1, "HDL mismatch vector {index} output {output_index}");')
            bench.append(f'    if ({observed} !== 1\'b{evaluated[output]}) $fatal(1, "Python/HDL mismatch vector {index} output {output_index}");')
        bench.append(f'    $display("PASSED {index}");')
    bench += ["    $finish;", "  end", "endmodule", ""]
    bench_path = folder / "testbench.v"
    bench_path.write_text("\n".join(bench))
    executable = folder / "compiled.vvp"
    compiled = command((compiler, "-g2012", "-s", "testbench", "-o", executable, hdl_path,
                        *reference_modules, bench_path))
    simulated = command((runtime, executable))
    observed = []
    for line in simulated["stdout"].splitlines():
        if not line.startswith("VECTOR "):
            continue
        _, row, output_index, derived, reference = line.split()
        if derived not in {"0", "1"} or reference not in {"0", "1"}:
            raise ValueError(f"Nonbinary HDL result: {line}")
        observed.append({"index": int(row), "output": outputs[int(output_index)],
                         "derived_hdl": int(derived), "upstream_hdl": int(reference)})
    if len(observed) != len(expected_rows) * len(outputs):
        raise ValueError("HDL output lacks expected exhaustive observations")
    evidence = {"vectors": expected_rows, "hdl_observations": observed,
                "compile": compiled, "simulation": simulated,
                "compared_outputs": list(outputs), "vector_count": len(expected_rows),
                "artifacts_sha256": {path.name: digest(path) for path in (hdl_path, bench_path, executable)},
                "passed": True}
    save(folder / "hdl-comparison.json", evidence)
    return exported, evidence


def run(output, compiler, runtime):
    output.mkdir(parents=True, exist_ok=True)
    manifest_path = UNIT / "evaluation/parallel-cases.json"
    prospective_path = UNIT / "evaluation/parallel-prospective-cases.json"
    provenance_path = UNIT / "evaluation/fixtures/logic-library/sources.json"
    manifest = json.loads(manifest_path.read_text())
    frozen = {case["id"]: case for case in json.loads(prospective_path.read_text())["cases"]}
    upstream = json.loads(provenance_path.read_text())
    fixtures = provenance_path.parent
    for name, source in upstream["sources"].items():
        if digest(fixtures / name) != source["sha256"]:
            raise ValueError(f"Upstream fixture digest mismatch: {name}")
    cases = [case for case in manifest["cases"] if case["id"].startswith("logic-library/")]
    checks, records, contracts, definitions, modules = [], [], {}, {}, {}

    def check(name, condition):
        checks.append({"name": name, "passed": bool(condition)})

    for case in cases:
        definition, extraction = extract(case)
        pins = {pin.casefold(): pin for pin in definition.pins}
        if len(pins) != len(definition.pins):
            raise ValueError("Case-insensitive prospective pin mapping is ambiguous")
        expected = frozen[case["id"]]["logic_function"]
        inputs = tuple(pins[pin] for pin in expected["inputs"])
        outputs = (pins[expected["output"]],)
        high, low = tuple(pins[pin] for pin in case["vdd_nets"]), tuple(pins[pin] for pin in case["vss_nets"])
        contract = verify_logic_cell(definition, inputs=inputs, outputs=outputs, high_pins=high,
                                     low_pins=low, provenance=case["source"])
        result = recognize_logic(definition, vdd_nets=high, vss_nets=low)
        folder = output / definition.name
        folder.mkdir(parents=True, exist_ok=True)
        reference = fixtures / (definition.name + ".functional.v")
        module_names = re.findall(r"^module\s+(\w+)\s*\(", reference.read_text(), re.MULTILINE)
        if len(module_names) != 1:
            raise ValueError(f"Expected one upstream functional module in {reference}")
        module = module_names[0]

        def reference_source(input_signals):
            bindings = [f".{pin}({input_signals[pin]})" for pin in inputs]
            bindings += [f".{outputs[0]}(reference_0)"]
            return ["  wire reference_0;", f"  {module} expected_cell (" + ", ".join(bindings) + ");"]

        exported, comparison = compare_hdl(folder, result, outputs, inputs, reference_source,
                                            (reference,), compiler, runtime)
        check(case["id"] + "/frozen_table", contract.outputs[0].table == tuple(expected["table"]))
        check(case["id"] + "/complete_device_coverage", exported.complete and not exported.remainder)
        check(case["id"] + "/verified_identity", contract.definition_sha256 == circuit_digest(definition))
        for observation in comparison["hdl_observations"]:
            index = observation["index"]
            check(case["id"] + f"/vector_{index}", observation["derived_hdl"] == observation["upstream_hdl"] == expected["table"][index])
        save(folder / "canonical-definition.json", asdict(definition))
        save(folder / "extraction.json", extraction)
        save(folder / "contract.json", asdict(contract))
        save(folder / "recognition.json", result.to_dict())
        contracts[definition.name] = contract
        definitions[definition.name] = definition
        modules[definition.name] = module
        records.append({"id": case["id"], "canonical_pins": list(definition.pins),
                        "inputs": list(inputs), "outputs": list(outputs),
                        "derived_table": list(contract.outputs[0].table), "frozen_table": expected["table"],
                        "transistor_devices": len(definition.devices), "recognized_gates": len(result.gates),
                        "vector_count": comparison["vector_count"], "artifact_directory": str(folder.relative_to(output))})

    # A new composed fixture exercises actual canonical positional library
    # calls and all four verified real definitions. It is authored integration
    # evidence, not an additional independently sourced topology.
    chain_spec = (
        ("Xnand", "sky130_fd_sc_hd__nand2_1", {"A": "A", "B": "B", "Y": "u"}),
        ("Xinv", "sky130_fd_sc_hd__inv_1", {"A": "u", "Y": "v"}),
        ("Xnor", "sky130_fd_sc_hd__nor2_1", {"A": "v", "B": "C", "Y": "w"}),
        ("Xbuf", "sky130_fd_sc_hd__buf_1", {"A": "w", "X": "Y"}),
    )
    statements = [".subckt logic_chain A B C VGND VNB VPB VPWR Y"]
    power = {pin: pin for pin in ("VGND", "VNB", "VPB", "VPWR")}
    for name, cell, bindings in chain_spec:
        connections = power | bindings
        statements.append(" ".join((name, *(connections[pin] for pin in contracts[cell].pins), cell)))
    statements += [".ends", ""]
    chain_text = "\n".join(statements)
    parsed = from_text(chain_text, spice_format="eldo")
    chain = next(circuit for circuit in parsed.subcircuits if circuit.name == "logic_chain")
    result = recognize_logic(chain, vdd_nets=("VPWR", "VPB"), vss_nets=("VGND", "VNB"),
                             library=tuple(contracts.values()), definitions=tuple(definitions.values()))
    chain_outputs = ("u", "v", "w", "Y")

    def chain_reference(input_signals):
        refs = {net: f"reference_{i}" for i, net in enumerate(chain_outputs)}
        signals = input_signals | refs
        lines = ["  wire " + ", ".join(refs.values()) + ";"]
        for name, cell, bindings in chain_spec:
            connections = ", ".join(f".{pin}({signals[net]})" for pin, net in bindings.items())
            lines.append(f"  {modules[cell]} {name} ({connections});")
        return lines

    folder = output / "composed-library-chain"
    exported, comparison = compare_hdl(folder, result, chain_outputs, ("A", "B", "C"), chain_reference,
                                        tuple(fixtures / (cell + ".functional.v") for cell in contracts), compiler, runtime)
    check("chain/four_verified_occurrences", len(result.gates) == 4 and all(gate.basis == "verified_definition" for gate in result.gates))
    check("chain/complete_device_coverage", exported.complete and not exported.remainder)
    check("chain/one_connected_island", len(exported.islands) == 1 and len(exported.islands[0]) == 4)
    for observation in comparison["hdl_observations"]:
        check(f"chain/vector_{observation['index']}/{observation['output']}",
              observation["derived_hdl"] == observation["upstream_hdl"])
    (folder / "input.spice").write_text(chain_text)
    save(folder / "canonical-definition.json", asdict(chain))
    save(folder / "extraction-diagnostics.json", [asdict(item) for item in parsed.diagnostics])
    save(folder / "recognition.json", result.to_dict())
    versions = {"compiler": command((compiler, "-V")), "runtime": command((runtime, "-V"))}
    source_files = [Path(__file__), manifest_path, prospective_path, provenance_path,
                    *(fixtures / name for name in upstream["sources"]),
                    *sorted((UNIT / "src/netlist_decomposition").glob("*.py")),
                    *sorted((UNIT.parent / "spice-canonical/src/spice_canonical").glob("*.py"))]
    evidence = {"date": datetime.now(timezone.utc).isoformat(),
                "scope": "Four pinned real transistor cells versus upstream functional HDL; one authored chain uses the four verified library contracts. Exhaustive binary settled vectors only; no analog, timing or power-sequence qualification.",
                "python": sys.version, "runtime_source_sha256": {str(path.relative_to(UNIT.parent)): digest(path) for path in source_files},
                "upstream": upstream, "toolchain": versions,
                "toolchain_binary_sha256": {str(path): digest(path) for path in (compiler, runtime)},
                "cells": records, "composed_chain": {"gate_count": len(result.gates), "inputs": ["A", "B", "C"],
                "outputs": list(chain_outputs), "vector_count": comparison["vector_count"], "artifact_directory": "composed-library-chain"},
                "whole_cell_vectors": sum(record["vector_count"] for record in records),
                "chain_vectors": comparison["vector_count"], "checks": checks,
                "passed": sum(check["passed"] for check in checks), "total": len(checks)}
    save(output / "evidence.json", evidence)
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--iverilog", type=Path, required=True)
    parser.add_argument("--vvp", type=Path, required=True)
    args = parser.parse_args()
    evidence = run(args.output.resolve(), args.iverilog.resolve(), args.vvp.resolve())
    print(f"{evidence['passed']}/{evidence['total']} checks pass; {evidence['whole_cell_vectors']} whole-cell and {evidence['chain_vectors']} composed-chain vectors; {args.output / 'evidence.json'}")
    return int(evidence["passed"] != evidence["total"])


if __name__ == "__main__":
    raise SystemExit(main())
