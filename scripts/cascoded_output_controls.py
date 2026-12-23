"""Standalone source-output and independent RC-role controls; no simulation."""
from __future__ import annotations
import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys
UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))
from netlist_decomposition import decompose
from spice_canonical.canonical_netlist import Circuit, Connection, Device
from bias_network_controls import source_cases, prepared, renamed

KINDS = {"complementary_source_output_pair", "source_output_gate_feed", "paired_source_output_network"}


def main():
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(); args.output.mkdir(parents=True, exist_ok=True)
    checks = []
    def check(name, value): checks.append({"name": name, "passed": bool(value)})
    case = next(c for c in source_cases() if c["id"] == "heldout/adb/buf_ppsf_bs")
    circuit = prepared(case); rails = {"vdd_nets": case["vdd_nets"], "vss_nets": case["vss_nets"]}
    expected = json.loads((UNIT / "evaluation/runs/2026-10-05-pipeline-expansion/analog/expectations.json").read_text())["output"]["buffer"]
    def run(c): return tuple(t for t in decompose(c, **rails) if t.kind in KINDS)
    tags = run(circuit); pairs = tuple(t for t in tags if t.kind == "complementary_source_output_pair")
    feeds = tuple(t for t in tags if t.kind == "source_output_gate_feed")
    whole = tuple(t for t in tags if t.kind == "paired_source_output_network")
    check("buffer/two_output_pairs", len(pairs) == 2)
    for output, paths in expected["pairs"].items():
        pair = next((t for t in pairs if t.net_for("output") == output), None)
        check("buffer/exact_paths/" + output, pair is not None and pair.devices_for("n_drain_path") == tuple(paths["n"])
              and pair.devices_for("p_drain_path") == tuple(paths["p"]))
    check("buffer/eight_gate_feeds", len(feeds) == 8)
    for gate, devices in expected["gate_feed_pairs"].items():
        check("buffer/exact_gate_feed/" + gate, any(f.net_for("gate") == gate and f.devices_for("resistor") == (devices[0],)
              and f.devices_for("capacitor") == (devices[1],) for f in feeds))
    check("buffer/output_caps", {f.devices_for("capacitor")[0] for f in feeds if dict(f.properties)["capacitor_relation"] == "output_attachment"} == {"C1", "C3", "C5", "C7"})
    check("buffer/paired_inputs_outputs", len(whole) == 1 and {whole[0].net_for("input_1"), whole[0].net_for("input_2")} == {"vin", "vip"}
          and {whole[0].net_for("output_1"), whole[0].net_for("output_2")} == {"von", "vop"})
    check("buffer/all_RC_members", len(whole) == 1 and set(whole[0].devices_for("gate_feed_devices")) == {f"{kind}{i}" for kind in ("R", "C") for i in range(8)})
    raw = {d.name: {p.pin: p.net for p in d.connections} for d in circuit.devices}
    for pair in pairs:
        for branch, rail in (("n", "vdd"), ("p", "vss")):
            names = pair.devices_for(branch + "_drain_path")
            check("independent_terminal_walk/" + pair.net_for("output") + "/" + branch,
                  raw[names[0]]["s"] == pair.net_for("output") and raw[names[-1]]["d"] == rail
                  and all(raw[a]["d"] == raw[b]["s"] for a, b in zip(names, names[1:])))
    mutations = {
        "wrong_polarity": replace(circuit, devices=tuple(replace(d, type="pmos") if d.name == "XNM1" else d for d in circuit.devices)),
        "broken_join": replace(circuit, devices=tuple(replace(d, connections=tuple(replace(p, net="wrong_join") if p.pin == "s" else p for p in d.connections)) if d.name == "XNM1" else d for d in circuit.devices)),
        "moved_capacitor": replace(circuit, devices=tuple(replace(d, connections=tuple(replace(p, net="other_output") if p.net == "vop" else p for p in d.connections)) if d.name == "C1" else d for d in circuit.devices)),
        "missing_resistor": replace(circuit, devices=tuple(d for d in circuit.devices if d.name != "R0")),
        "merged_outputs": replace(circuit, devices=tuple(replace(d, connections=tuple(replace(p, net="vop") if p.net == "von" else p for p in d.connections)) for d in circuit.devices)),
        "malformed_body": replace(circuit, devices=tuple(replace(d, connections=d.connections + (Connection("b", "vop"),)) if d.name == "XNM0" else d for d in circuit.devices)),
    }
    for name, c in mutations.items():
        result = run(c)
        check("mutation/" + name + "/no_whole", not any(t.kind == "paired_source_output_network" for t in result))
        if name in {"moved_capacitor", "missing_resistor"}:
            check("mutation/" + name + "/preserve_pairs", sum(t.kind == "complementary_source_output_pair" for t in result) == 2)
    other, nm, dm = renamed(circuit)
    renamed_tags = tuple(t for t in decompose(other, **{k: tuple(nm[n] for n in v) for k, v in rails.items()}) if t.kind in KINDS)
    signature = lambda ts: {(t.kind, frozenset(t.members), tuple(t.nets)) for t in ts}
    projected = {(t.kind, frozenset(dm[n] for n in t.members), tuple((r, nm[n]) for r, n in t.nets)) for t in tags}
    check("buffer/rename", signature(renamed_tags) == projected)
    check("buffer/no_electrical_claim", all(dict(t.properties).get("operation") == "unresolved" for t in tags))
    # Independent interface review identified a useful shared-control form.
    # The pair is channel geometry, not a powered crossover/linearity claim.
    common = Circuit("common_control_follower", ("input", "output", "vdd", "vss"), tuple(
        Device(name, kind, tuple(Connection(role, net) for role, net in
            (("d", drain), ("g", "input"), ("s", "output"))))
        for name, kind, drain in (("MN", "nmos", "vdd"), ("MP", "pmos", "vss"))))
    common_pairs = tuple(t for t in run(common) if t.kind == "complementary_source_output_pair")
    check("common_control/exact_pair", len(common_pairs) == 1 and common_pairs[0].members == frozenset(("MN", "MP")))
    check("common_control/shared_provenance", bool(common_pairs) and dict(common_pairs[0].properties)["controls"] == "shared"
          and common_pairs[0].net_for("n_control") == common_pairs[0].net_for("p_control") == "input")
    data = {"scope": "Previously evaluated ADB source and authored mutations; topology, not buffer gain or bootstrap behavior",
            "checks": len(checks), "passed": sum(c["passed"] for c in checks), "results": checks,
            "tags": [dict(id=t.id, kind=t.kind, members=sorted(t.members), roles=t.roles, nets=t.nets, properties=t.properties) for t in tags],
            "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in (
                Path(__file__).resolve(), UNIT / "src/netlist_decomposition/output_composition.py", UNIT / "evaluation/fixtures/domain-heldout/adb-buffer.spi")}}
    path = args.output / "cascoded-output-controls.json"; path.write_text(json.dumps(data, indent=2) + "\n")
    first = args.output / "cascoded-output-first-use.json"
    if not first.exists(): first.write_text(path.read_text())
    print(f"{data['passed']}/{data['checks']} pass")
    for c in checks:
        if not c["passed"]: print("FAIL", c["name"])
    return data["passed"] != data["checks"]


if __name__ == "__main__": raise SystemExit(main())
