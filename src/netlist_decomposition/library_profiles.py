"""Portable verified Boolean cell profiles with exact canonical definitions.

A profile records caller-reviewed interfaces and source authority. Loading
rederives every function: serialized tables and definition digests are never a
substitute for verification. Source URLs/hashes are provenance, not an assertion
that a local JSON document has authenticated a remote publisher.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
from typing import Iterable

from spice_canonical.canonical_netlist import (
    BlackBox, Circuit, Connection, Device, Parameter, from_file,
)
from .logic import LogicCellContract, LogicDependency, LogicOutput, verify_logic_cell


@dataclass(frozen=True)
class CellInterface:
    cell: str
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    high_pins: tuple[str, ...]
    low_pins: tuple[str, ...]
    provenance: str


@dataclass(frozen=True)
class ProfileSource:
    path: str
    sha256: str
    url: str


@dataclass(frozen=True)
class LibraryProfile:
    name: str
    contracts: tuple[LogicCellContract, ...]
    definitions: tuple[Circuit, ...]
    sources: tuple[ProfileSource, ...] = ()

    def to_dict(self) -> dict:
        return {"schema_version": 1, **asdict(self)}

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), indent=2) + "\n", encoding="utf-8")


def build_library_profile(name: str, definitions: Iterable[Circuit],
                          interfaces: Iterable[CellInterface], *,
                          sources: Iterable[ProfileSource] = ()) -> LibraryProfile:
    """Verify explicitly ordered definitions; children precede their parents."""
    definitions, interfaces, sources = tuple(definitions), tuple(interfaces), tuple(sources)
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Profile name is required")
    mapping = {definition.name: definition for definition in definitions}
    if not definitions or len(mapping) != len(definitions) or {item.cell for item in interfaces} != set(mapping) or len(interfaces) != len(mapping):
        raise ValueError("Profile requires one interface for each unique definition")
    if any(not item.url or len(item.sha256) != 64 or any(c not in '0123456789abcdef' for c in item.sha256)
           for item in sources):
        raise ValueError("Profile source requires a URL and lowercase SHA-256")
    contracts = []
    for interface in interfaces:
        contracts.append(verify_logic_cell(
            mapping[interface.cell], inputs=interface.inputs, outputs=interface.outputs,
            high_pins=interface.high_pins, low_pins=interface.low_pins,
            provenance=interface.provenance, library=contracts, definitions=definitions))
    return LibraryProfile(name, tuple(contracts), definitions, sources)


def _circuit(data: dict) -> Circuit:
    required = {"name", "pins", "devices", "parameter_defaults"}
    if not required <= set(data) <= required | {"parameter_assignments"}:
        raise ValueError("Unexpected canonical circuit profile schema")
    devices = []
    for device in data["devices"]:
        if set(device) != {"name", "type", "connections", "parameters", "black_box"}:
            raise ValueError("Unexpected canonical device profile schema")
        box = device["black_box"]
        devices.append(Device(device["name"], device["type"],
                              tuple(Connection(**pin) for pin in device["connections"]),
                              tuple(Parameter(**parameter) for parameter in device["parameters"]),
                              None if box is None else BlackBox(**box)))
    return Circuit(data["name"], tuple(data["pins"]), tuple(devices),
                   tuple(Parameter(**parameter) for parameter in data["parameter_defaults"]),
                   tuple(Parameter(**parameter) for parameter in data.get("parameter_assignments", [])))


def load_library_profile(path: str | Path) -> LibraryProfile:
    """Load JSON and independently rederive the serialized verified contracts."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if set(data) != {"schema_version", "name", "contracts", "definitions", "sources"} or type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise ValueError("Unsupported library profile schema")
    contracts = []
    for row in data["contracts"]:
        if set(row) != {"cell", "pins", "inputs", "outputs", "high_pins", "low_pins", "provenance", "definition_sha256", "dependencies", "channel_high_pins", "channel_low_pins"}:
            raise ValueError("Unexpected cell contract profile schema")
        contracts.append(LogicCellContract(
            row["cell"], tuple(row["pins"]), tuple(row["inputs"]),
            tuple(LogicOutput(output["pin"], tuple(output["table"])) for output in row["outputs"]),
            tuple(row["high_pins"]), tuple(row["low_pins"]), row["provenance"],
            row["definition_sha256"], tuple(LogicDependency(dep["cell"], dep["basis"],
                tuple(dep["provenance"]), dep["definition_sha256"]) for dep in row["dependencies"]),
            tuple(row["channel_high_pins"]), tuple(row["channel_low_pins"])))
    interfaces = tuple(CellInterface(c.cell, c.inputs, tuple(o.pin for o in c.outputs),
                                     c.high_pins, c.low_pins, c.provenance) for c in contracts)
    profile = build_library_profile(data["name"], tuple(_circuit(row) for row in data["definitions"]),
                                    interfaces, sources=tuple(ProfileSource(**row) for row in data["sources"]))
    if profile.contracts != tuple(contracts):
        raise ValueError("Serialized profile contracts do not match reverified definitions")
    return profile


# Exact pinned source authority, reviewed and compared to upstream functional
# Verilog in evaluation/runs/2026-10-04-parallel/logic-library/. These constants
# identify files to verify, not a function guessed from an instance name.
_SKY_REVISION = "ac7fb61f06e6470b94e8afdf7c25268f62fbd7b1"
_SKY_CELLS = (
    ("inv", ("A",), "Y", "1099e3641c46d241852db47974540b3ad161e20e01b74f2fd5cc152627011909"),
    ("buf", ("A",), "X", "d52cd3017702aa1ed23104b15870d5a3e790ecdae29cfcada3f5b21e80bb2f14"),
    ("nand2", ("A", "B"), "Y", "1e2261e7a2f4e20b2ecbde8d1f16fe2071281487a83aa03846bb9f68b61ad30d"),
    ("nor2", ("A", "B"), "Y", "92cc6f14dde1e0585e2d9c1642d5a7b7056cbe882a786779a6d622b37223fc0b"),
)
_SKY_MODELS = {"sky130_fd_pr__nfet_01v8": "nmos", "sky130_fd_pr__pfet_01v8_hvt": "pmos"}


def build_sky130_profile(fixture_directory: str | Path) -> LibraryProfile:
    """Build four pinned SkyWater cells; no downloads or implicit model maps.

    Explicit wrapper ports are d/g/s/b, and separate well pins retain their
    library-declared supply roles. Source bytes must match the reviewed pin.
    """
    folder = Path(fixture_directory)
    definitions, interfaces, sources = [], [], []
    for short, inputs, output, digest in _SKY_CELLS:
        cell = f"sky130_fd_sc_hd__{short}_1"
        path = folder / f"{cell}.spice"
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"Pinned SkyWater source digest mismatch: {path.name}")
        url = f"https://raw.githubusercontent.com/google/skywater-pdk-libs-sky130_fd_sc_hd/{_SKY_REVISION}/cells/{short}/{cell}.spice"
        extracted = from_file(path, spice_format="eldo", device_type_map=_SKY_MODELS,
                              external_subcircuits={model: ("d", "g", "s", "b") for model in _SKY_MODELS})
        found = tuple(circuit for circuit in extracted.subcircuits if circuit.name == cell)
        if len(found) != 1:
            raise ValueError(f"Expected exactly one canonical definition for {cell}")
        for device in found[0].devices:
            box = device.black_box
            if (box is None or box.cell not in _SKY_MODELS or box.pin_basis != "named"
                    or {pin.pin for pin in device.connections} != {"d", "g", "s", "b"}
                    or len(device.connections) != 4 or device.type != _SKY_MODELS[box.cell]):
                raise ValueError(f"Unapproved SkyWater model-wrapper interface: {device.name}")
        definitions.append(found[0])
        interfaces.append(CellInterface(cell, inputs, (output,), ("VPWR", "VPB"), ("VGND", "VNB"), url))
        sources.append(ProfileSource(path.name, digest, url))
    return build_library_profile("sky130_fd_sc_hd_4cells_" + _SKY_REVISION, definitions, interfaces, sources=sources)
