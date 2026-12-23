"""Standalone authored and source-witness controls for automatic bias provenance."""
from __future__ import annotations
import argparse
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import sys

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))
from spice_canonical.canonical_netlist import Circuit, Device, Connection
from netlist_decomposition import decompose
from netlist_decomposition.bias_networks import build_bias_network, trace_bias, shared_bias_roots, validate_bias_network, explain_bias
from recognition_corpus import prepare


def source_cases():
    baseline = json.loads((UNIT / "evaluation/runs/2026-10-05-domain-iteration/after.json").read_text())
    for row in baseline["cases"]:
        if row["id"] in {"loadbench/SymmetricalOpAmp12", "loadbench/SymmetricalOpAmp13", "additional/infineon-vcomp-amplifier"}:
            yield row
    row = next(row for row in json.loads((UNIT / "evaluation/fixtures/domain-heldout/expectations.json").read_text())["cases"]
               if row["id"] == "heldout/adb/buf_ppsf_bs")
    yield row


def prepared(case):
    path = Path(case["path"])
    return prepare(path if path.is_absolute() else UNIT / path, case)[0]


def renamed(circuit):
    nets = tuple(dict.fromkeys((*circuit.pins, *(p.net for d in circuit.devices for p in d.connections))))
    nm = {n: f"net_{len(nets)-i}" for i, n in enumerate(nets)}
    dm = {d.name: f"dev_{len(circuit.devices)-i}" for i, d in enumerate(circuit.devices)}
    return replace(circuit, pins=tuple(nm[n] for n in circuit.pins), devices=tuple(replace(d, name=dm[d.name],
        connections=tuple(replace(p, net=nm[p.net]) for p in d.connections)) for d in circuit.devices)), nm, dm


def mos(name, d, g, s):
    return Device(name, "nmos", tuple(Connection(*x) for x in (("d", d), ("g", g), ("s", s))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(); args.output.mkdir(parents=True, exist_ok=True)
    checks, records = [], []
    def check(name, value): checks.append({"name": name, "passed": bool(value)})
    def rejects(name, action):
        try: action()
        except (ValueError, TypeError): check(name, True)
        else: check(name, False)
    expected = json.loads((UNIT / "evaluation/runs/2026-10-05-pipeline-expansion/analog/expectations.json").read_text())
    for path, digest in expected["sources"].items():
        check("frozen_source/" + path, hashlib.sha256((UNIT / path).read_bytes()).hexdigest() == digest)
    for case in source_cases():
        circuit = prepared(case)
        rails = {"vdd_nets": case["vdd_nets"], "vss_nets": case["vss_nets"]}
        tags = decompose(circuit, **rails)
        network = build_bias_network(circuit, tags, **rails)
        key = case["id"]
        path = args.output / (key.replace("/", "--") + "-bias.json")
        path.write_text(json.dumps(network.to_dict(), indent=2) + "\n")
        check(key + "/one_consumer_per_supported_mos", len(network.consumers) == sum(d.type in {"nmos", "pmos"} for d in circuit.devices))
        check(key + "/no_fixed_bias_claim", not any("fixed_bias" in c.roles for c in network.consumers))
        check(key + "/reference_groups_have_original_witnesses", all(set(r.witnesses) <= {t.id for t in tags} for r in network.references))
        other, nm, dm = renamed(circuit)
        other_rails = {k: tuple(nm[n] for n in values) for k, values in rails.items()}
        other_tags = decompose(other, **other_rails)
        renamed_network = build_bias_network(other, other_tags, **other_rails)
        signature = lambda n: {(e.source, e.target, e.kind, e.device, e.source_terminal, e.target_terminal) for e in n.dependencies}
        projected = {(nm[e.source], nm[e.target], e.kind, dm[e.device], e.source_terminal, e.target_terminal) for e in network.dependencies}
        check(key + "/renaming", projected == signature(renamed_network))
        if "infineon" in key:
            check(key + "/automatic_external_current", any(b.net == "ibn_2u5_ai" and b.kind == "external_current_path" for b in network.boundaries))
            check(key + "/enable_and_reference_consumers", {c.gate for c in network.consumers} >= set(expected["bias"]["infineon"]["gates"]))
        elif "buf_ppsf" in key:
            check(key + "/automatic_reference_port", any(b.net == "iref" and b.kind == "external_diode_reference_port" for b in network.boundaries))
            check(key + "/exact_iref_consumers", {c.device for c in network.consumers if c.gate == "iref"} == set(expected["bias"]["buffer"]["immediate_gate_consumers"]))
            edges = {(e.source, e.target) for e in network.dependencies if e.kind != "capacitive_coupling"}
            for chain in expected["bias"]["buffer"]["reference_chains"]:
                check(key + "/chain/" + chain[-1], all(edge in edges for edge in zip(chain, chain[1:])))
            root = shared_bias_roots(network, ("net7", "net11"), max_paths=10000)
            check(key + "/shared_iref", any(r.net == "iref" and r.kind == "external_diode_reference_port" for r in root))
            check(key + "/capacitors_separate", {e.device for e in network.dependencies if e.kind == "capacitive_coupling"} == {f"C{i}" for i in range(8)})
        else:
            part = "sym12" if key.endswith("12") else "sym13"
            chain = expected["bias"][part]["signal_reference_dependency"]
            edges = {(e.source, e.target) for e in network.dependencies if e.kind in {"gate_to_drain", "source_to_drain"}}
            check(key + "/signal_dependent_reference", all(edge in edges for edge in zip(chain, chain[1:])))
            check(key + "/external_reference", any(b.net == "ibias" and b.kind == "external_diode_reference_port" for b in network.boundaries))
            upstream = trace_bias(network, chain[-1], max_paths=10000)
            check(key + "/upstream_signal_boundary", any(b.net == "in2" and b.kind == "signal_input_port" for b in upstream.boundaries))
            provenance = explain_bias(network, chain[-1], max_paths=10000)
            check(key + "/signal_reference_not_fixed", "recognized_signal_dependency" in provenance.dependency_classes
                  and provenance.fixed_bias == "unproved")
        records.append({"id": key, "consumers": len(network.consumers), "dependencies": len(network.dependencies),
                        "reference_groups": len(network.references), "components": len(network.components)})
    authored = Circuit("loop", ("control", "ground"), (mos("A", "first", "second", "ground"),
        mos("B", "second", "first", "ground"), mos("C", "branch", "control", "ground"),
        Device("R", "resistor", (Connection("p", "branch"), Connection("n", "reference"))),
        Device("C", "capacitor", (Connection("p", "control"), Connection("n", "reference")))))
    # Keep actual identities unique; changing just one name changes no net fact.
    authored = replace(authored, devices=tuple(replace(d, name="CAP") if d.type == "capacitor" else d for d in authored.devices))
    network = build_bias_network(authored, vss_nets=("ground",))
    check("authored/control_scc", any(c.nets == ("first", "second") and c.kind == "oriented_control_cycle" for c in network.components))
    check("authored/passive_scc", any(c.nets == ("branch", "reference") and c.kind == "terminal_coupling_cycle" for c in network.components))
    traced = trace_bias(network, "first")
    check("authored/cycle_frontier", any(p.stop == "dependency_cycle" for p in traced.paths))
    check("authored/no_cap_default", all(not any(e.id in p.dependencies and e.kind == "capacitive_coupling" for e in network.dependencies) for p in trace_bias(network, "reference").paths))
    check("authored/cap_opt_in", any(any(e.id in p.dependencies and e.kind == "capacitive_coupling" for e in network.dependencies)
          for p in trace_bias(network, "reference", kinds=("capacitive_coupling",)).paths))
    check("authored/path_bound_visible", trace_bias(network, "first", max_paths=1).truncated)
    check("authored/hop_bound_visible", trace_bias(network, "first", max_hops=1).truncated)
    check("authored/downstream", any(c.device == "C" for c in trace_bias(network, "control", direction="downstream").consumers))
    rejects("authored/stale_scope", lambda: validate_bias_network(replace(authored, name="other"), network))
    rejects("authored/unknown_net", lambda: trace_bias(network, "invented"))
    rejects("authored/invalid_bound", lambda: trace_bias(network, "first", max_hops=0))
    rejects("authored/incomplete_shared_roots", lambda: shared_bias_roots(network, ("first", "second"), max_paths=1))
    rejects("authored/duplicate_identity", lambda: build_bias_network(replace(authored, devices=authored.devices + authored.devices[:1])))
    follower = Circuit("recognized_follower", ("input", "output", "bias", "hi", "lo"),
        (mos("F", "hi", "input", "output"), mos("B", "output", "bias", "lo"), mos("D", "bias", "bias", "lo")))
    ftags = decompose(follower, vdd_nets=("hi",), vss_nets=("lo",))
    fnetwork = build_bias_network(follower, ftags, vdd_nets=("hi",), vss_nets=("lo",))
    check("follower/recognized_input", any(t.kind == "source_follower_stage" for t in ftags)
          and any(b.net == "input" and b.kind == "signal_input_port" for b in fnetwork.boundaries))
    check("follower/source_output_dependency", any(e.source == "input" and e.target == "output" and
          e.kind == "source_output_control" and e.device == "F" and e.witnesses for e in fnetwork.dependencies))
    check("follower/signal_provenance", "recognized_signal_dependency" in explain_bias(fnetwork, "output").dependency_classes)
    data = {"scope": "Source-selected structural dependency controls, not electrical bias qualification", "checks": len(checks),
            "passed": sum(c["passed"] for c in checks), "results": checks, "sources": records,
            "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in (
                Path(__file__).resolve(), UNIT / "src/netlist_decomposition/bias_networks.py", UNIT / "src/netlist_decomposition/graph_algorithms.py")}}
    (args.output / "bias-network-controls.json").write_text(json.dumps(data, indent=2) + "\n")
    first = args.output / "bias-network-first-use.json"
    if not first.exists(): first.write_text(json.dumps(data, indent=2) + "\n")
    print(f"{data['passed']}/{data['checks']} pass")
    for c in checks:
        if not c["passed"]: print("FAIL", c["name"])
    return data["passed"] != data["checks"]


if __name__ == "__main__": raise SystemExit(main())
