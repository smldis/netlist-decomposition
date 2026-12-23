"""Operate the public A/C/shared analysis APIs on existing development circuits.

This usability review deliberately does not inspect reserved/held-out circuits
or assess the author's separate level-transfer lane. No pytest or simulation.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack, redirect_stdout, redirect_stderr
from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
import sys
from unittest.mock import patch

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))
sys.path.insert(0, str(UNIT / "examples"))
from spice_canonical.canonical_netlist import CanonicalNetlist
from netlist_decomposition import (
    analyze_circuit, discover_power_domains, load_analysis, relations, relation_edges,
    save_analysis, typed_paths,
)
import inspect_domains
from recognition_corpus import cases, prepare


DEVELOPMENT_IDS = (
    "additional/infineon-vcomp-amplifier", "additional/infineon-bandgap",
    "ldo/sky130_ldo_rl", "regulator/sky130-rl-parent-fixture",
    "parallel/buf_001_super_follower", "loadbench/SimpleThreeStageOpAmp_SimpleOpAmp47_2_pfc2",
)


def run(output):
    output = output.resolve()
    report_path = output if output.suffix == ".json" else output / "evidence.json"
    if output.suffix == ".json":
        output = output.parent / "usability-review"
    output.mkdir(parents=True, exist_ok=True)
    questions = UNIT / "evaluation/runs/2026-10-05-domain-iteration/usability-review/questions.json"
    if not questions.exists():
        raise ValueError("Use the assigned usability-review directory containing the frozen task questions")
    checks, rows, analyses = [], [], {}
    def check(name, value):
        checks.append({"name": name, "passed": bool(value)})
    def rejects(name, action):
        try:
            action()
        except (ValueError, TypeError):
            check(name, True)
        else:
            check(name, False)

    baseline_path = UNIT / "evaluation/runs/2026-10-05-iterations/after.json"
    baseline = {row["id"]: row for row in json.loads(baseline_path.read_text())["cases"]}
    inventory = {case["id"]: case for case in cases(UNIT.parent, include_reserve=True)}
    selected = [inventory[identifier] for identifier in DEVELOPMENT_IDS]
    sky_manifest = UNIT / "evaluation/fixtures/bcd/sources.json"
    for source in json.loads(sky_manifest.read_text())["cases"]:
        selected.append({"id": "existing-sky/" + source["cell"], "path": UNIT / source["path"],
                         "circuit": source["cell"], "spice_format": "eldo",
                         "vdd_nets": source["vdd_nets"], "vss_nets": source["vss_nets"]})

    for case in selected:
        identifier = case["id"]
        circuit, extraction = prepare(case["path"], case)
        # Independent operation: no corpus rail declarations enter discovery.
        with patch("netlist_decomposition.logic.recognize_logic", side_effect=AssertionError("power called logic")):
            independent_power = discover_power_domains(circuit)
        analysis = analyze_circuit(circuit, **{key: case[key] for key in ("vdd_nets", "vss_nets")}, source_evidence=extraction)
        analyses[identifier] = analysis
        power = analysis.power_evidence
        check(identifier + "/default_power_is_independent_query", power == independent_power)
        check(identifier + "/topology_does_not_mutate_declared_rails", set(analysis.vdd_nets) == set(case["vdd_nets"])
              and set(analysis.vss_nets) == set(case["vss_nets"]))
        check(identifier + "/device_channel_behavior_not_invented", all(d.channel_behavior == "unproved" for d in power.devices))
        check(identifier + "/topology_authority_visible", all(p.authority == "topology_only" for p in power.pairs))
        if identifier in baseline:
            check(identifier + "/prior_measurement_records_preserved", [m.to_dict() for m in analysis.measurements] == baseline[identifier]["measurement_candidates"])
        safe_name = identifier.replace("/", "--")
        saved = output / (safe_name + ".analysis.json")
        save_analysis(analysis, saved)
        summary = inspect_domains.summarize(analysis)
        with ExitStack() as stack:
            for target in (
                "netlist_decomposition.analysis.decompose",
                "netlist_decomposition.analysis.recognize_logic",
                "netlist_decomposition.analysis.discover_power_domains",
                "netlist_decomposition.power_domains.discover_power_domains",
                "inspect_domains.from_canonical_file",
            ):
                stack.enter_context(patch(target, side_effect=AssertionError("saved query reran " + target)))
            loaded = load_analysis(saved)
            check(identifier + "/saved_evidence_exact_roundtrip", loaded == analysis)
            check(identifier + "/saved_summary_no_discovery", inspect_domains.summarize(loaded) == summary)
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                exit_code = inspect_domains.main(["--load-analysis", str(saved)])
            check(identifier + "/runnable_saved_example", exit_code == 0 and
                  json.loads(stdout.getvalue()) == json.loads(json.dumps(summary)))
        (output / (safe_name + ".summary.json")).write_text(json.dumps(summary, indent=2) + "\n")
        rows.append({"id": identifier, "source_path": str(case["path"]),
            "source_sha256": hashlib.sha256(Path(case["path"]).read_bytes()).hexdigest(),
            "devices": len(circuit.devices), "source_root_facts": len(power.pairs),
            "source_root_pairs": sorted({(p.high, p.low) for p in power.pairs}),
            "voltage_constraints": len(power.voltages), "power_issues": [(i.code, i.witnesses) for i in power.issues],
            "logic_gates": len(analysis.logic_views[0].result.gates),
            "output_relations": len(relations(analysis, kinds=inspect_domains.OUTPUT_KINDS)),
            "measurement_options": len(analysis.measurements), "saved": saved.name})

    # Task answers are from literal terminals and exposed provenance, not a
    # desired stage count inferred from a cell/family name.
    amp = analyses["additional/infineon-vcomp-amplifier"]
    power = amp.power_evidence
    check("task/infineon_channel_pair", any((p.high, p.low) == ("inh_hsup", "inh_lsup") for p in power.pairs))
    body_nets = {t.net for d in power.devices for t in d.terminals if t.role == "body"}
    check("task/infineon_distinct_body_nets", {"inh_bulk_n", "inh_bulk_p"} <= body_nets)
    check("task/infineon_current_input_root_not_supply_authority", any(p.low == "ibn_2u5_ai" and p.authority == "topology_only" for p in power.pairs))
    check("task/infineon_missing_boolean_evidence_preserved", not amp.logic_views[0].result.gates)
    body_summary = inspect_domains.summarize(amp, net="inh_bulk_n")
    check("task/infineon_body_net_inspection", bool(body_summary["device_body_and_model_facts"]) and
          all(any(b["net"] == "inh_bulk_n" for b in d["body_or_isolation"]) for d in body_summary["device_body_and_model_facts"]))

    bandgap = analyses["additional/infineon-bandgap"]
    check("task/bandgap_return_path_visible", any((p.high, p.low) == ("inh_hsupanalog", "inh_lsup") for p in bandgap.power_evidence.pairs))
    check("task/bandgap_unknown_leaves_preserved", bool(bandgap.source_evidence["boundaries"]))

    open_rl = analyses["ldo/sky130_ldo_rl"]
    tails = [path for p in open_rl.power_evidence.pairs if (p.high, p.low) == ("vdd", "vss") for path in p.channel_paths]
    check("task/rl_tail_trace_to_return", any(any(device.endswith("/XM5") for device in path.devices) and path.root == "vss" for path in tails))
    check("task/rl_body_and_tail_remain_distinct", any(p.low == "x1/net2" for p in open_rl.power_evidence.pairs))
    check("task/rl_no_numeric_bias_invented", not open_rl.power_evidence.voltages)
    check("task/rl_no_closed_loop_across_opaque_feedback", not relations(open_rl, kinds=("regulator_loop_candidate",)))
    parent = analyses["regulator/sky130-rl-parent-fixture"]
    check("task/parent_separate_channel_domains", {("vdd", "gnd"), ("vdd1", "gnd")} <= {(p.high, p.low) for p in parent.power_evidence.pairs})
    # The exact constant DC/AC source interpreter now also exposes Vprobe1's
    # DC condition; stage graph controls separately retain its AC excitation.
    check("task/parent_numeric_probe_preserved", {
          (v.device, v.positive, v.negative, v.value) for v in parent.power_evidence.voltages
          } == {("Vprobe2", "probe", "net4", "0"), ("Vprobe1", "probe", "vreg1", "0")})
    check("task/parent_symbolic_sources_unresolved", {"Vdd", "Vdd1", "Vb", "Vb1", "Vref", "Vref1"} <=
          {d for issue in parent.power_evidence.issues if issue.code == "unresolved_voltage_source" for d in issue.witnesses})
    loop = relations(parent, kinds=("regulator_loop_candidate",))
    check("task/parent_probe_not_unconditional_wire", len(loop) == 1 and all(not d.startswith("x2/") for d in loop[0].members))

    follower = analyses["parallel/buf_001_super_follower"]
    feed, = relations(follower, kinds=("source_output_feedback_feed",), nets=("na",))
    check("task/follower_exact_roles", feed.devices_for("source_output_device") == ("XM1",) and
          feed.devices_for("feedback_device") == ("XM2",) and feed.devices_for("feeding_stack") == ("XMPB",))
    check("task/follower_capacitor_context_not_feed_member", "CC" in feed.devices_for("feedback_node_other_devices") and "CC" not in feed.members)
    check("task/follower_feed_witness_resolves", any(t.id == dict(feed.properties)["feed_segment_1_tag"] and t.kind == "current_mirror_branch" for t in follower.tags))
    follower_summary = inspect_domains.summarize(follower, net="na")
    check("task/follower_example_resolves_witness", len(follower_summary["output_interfaces"]) == 1 and
          follower_summary["output_interfaces"][0]["witnesses"]["feed_segment_1_tag"]["kind"] == "current_mirror_branch")

    loadbench = analyses["loadbench/SimpleThreeStageOpAmp_SimpleOpAmp47_2_pfc2"]
    pair, = relations(loadbench, kinds=("stage_driven_output_pair",), nets=("out",))
    check("task/output_exact_branch_bindings", pair.devices_for("n_device") == ("XNormalTransistorNmos7",) and
          pair.devices_for("p_device") == ("XNormalTransistorPmos12",) and pair.net_for("n_control") == "outsecondstage" and
          pair.net_for("p_control") == "outfirststage")
    tags = {t.id: t for t in loadbench.tags}
    props = dict(pair.properties)
    np, pp = tags[props["n_producer_tag"]], tags[props["p_producer_tag"]]
    check("task/output_real_producer_roles", np.net_for(props["n_producer_output"]) == "outsecondstage" and pp.net_for(props["p_producer_output"]) == "outfirststage")
    check("task/output_controls_not_called_independent", props["producer_relation"] == "device_disjoint_stages" and
          any(t.kind == "stage_signal_connection" and dict(t.properties).get("producer_tag") == pp.id
              and dict(t.properties).get("consumer_tag") == np.id for t in loadbench.tags))
    check("task/output_operations_unresolved", props["operation"] == "unresolved")
    final_summary = inspect_domains.summarize(loadbench, net="out")
    represented = [i for i in final_summary["output_interfaces"] if i["kind"] == "stage_driven_output_pair"]
    check("task/output_one_query_resolves_both_producers", len(represented) == 1 and
          {"n_producer_tag", "p_producer_tag"} <= represented[0]["witnesses"].keys())
    # This is a recorded usability boundary, not a false demand that existing
    # typed_paths silently change its topology vocabulary.
    edge_projection = any(pair.id in {e.source, e.target} for e in relation_edges(loadbench))
    missing_typed_path = not typed_paths(loadbench, np.id, pair.id).paths

    for suffix, expected in (("refgen_ls", {("vcc_io", "vgnd")}),
                             ("pwrdet_lshv2hv_0", {("vpwrin", "vgnd"), ("vpwrout", "vgnd")}),
                             ("amx_ls_bkp", {("vhv", "vgnd")})):
        a = analyses["existing-sky/sky130_fd_io__" + suffix]
        check("task/sky/" + suffix + "/automatic_roots", expected <= {(p.high, p.low) for p in a.power_evidence.pairs})
        check("task/sky/" + suffix + "/no_voltage_function_promoted", not a.power_evidence.voltages and
              all(p.authority == "topology_only" for p in a.power_evidence.pairs))

    # The new field is additive: old saved results must not secretly run a new
    # discovery step while loading an artifact with different provenance.
    legacy_path = output / "legacy-without-power.analysis.json"
    legacy_data = follower.to_dict()
    legacy_data.pop("power_evidence")
    legacy_path.write_text(json.dumps(legacy_data) + "\n")
    with patch("netlist_decomposition.analysis.discover_power_domains", side_effect=AssertionError("legacy rederived")):
        legacy = load_analysis(legacy_path)
        check("saved/old_snapshot_missing_is_explicit", legacy.power_evidence is None and
              not inspect_domains.summarize(legacy)["power_evidence_present"])
    rejects("saved/foreign_power_scope_rejected", lambda: replace(follower, power_evidence=loadbench.power_evidence))
    rejects("example/absent_net_rejected", lambda: inspect_domains.summarize(follower, net="invented"))

    artifact = output / "super-follower.canonical.txt"
    artifact.write_text(CanonicalNetlist(follower.circuit, ()).render())
    created = output / "example-created.analysis.json"
    stdout = io.StringIO()
    with redirect_stdout(stdout):
        inspect_domains.main(["--canonical", str(artifact), "--vdd", "vdd", "--vss", "vss", "--net", "na", "--save", str(created)])
    check("example/canonical_creation", bool(json.loads(stdout.getvalue())["output_interfaces"]) and created.exists())
    check("example/creation_power_saved", load_analysis(created).power_evidence == follower.power_evidence)
    with redirect_stderr(io.StringIO()):
        try:
            inspect_domains.main(["--load-analysis", str(created), "--vdd", "wrong"])
        except SystemExit as error:
            check("example/saved_context_override_rejected", error.code != 0)
        else:
            check("example/saved_context_override_rejected", False)

    findings = [
        {"kind": "supported", "question": "Inspect independent device/source/reference facts without per-circuit bias or supply labels",
         "scope": "All nine existing development scopes; facts retain topology-only authority and unresolved model behavior."},
        {"kind": "supported", "question": "Resolve feed and both final-output producer interfaces from saved tags",
         "scope": "Super follower and the selected LOADBench source; exact witness joins implemented in the public-API example."},
        {"kind": "supported", "question": "Reuse evidence without parsing, decomposition, logic recognition or source discovery",
         "scope": "All nine roundtrips, plus the command-line example under failing rerun guards."},
        {"kind": "usability_gap", "question": "Traverse new output-pair relations with typed_paths",
         "observed": {"edge_projection_present": edge_projection, "default_typed_path_missing": missing_typed_path},
         "scope": "Original tags support the question; typed path projection does not yet include this relation vocabulary."},
        {"kind": "evidence_boundary", "question": "Automatically prove powered and voltage-compatible domains",
         "scope": "Source roots, symbolic fixtures and model identity do not establish this; rail declarations used by analog/logic recognition remain separately supplied."},
        {"kind": "evidence_boundary", "question": "Upgrade an older saved analysis with new discovery facts",
         "scope": "Explicit re-analysis is required; loading preserves the missing evidence instead of changing provenance."},
    ]
    summary = {"passed": sum(c["passed"] for c in checks), "total": len(checks), "existing_scopes": len(rows),
               "scope": "Independent A/C/shared consumer operation; not held-out accuracy, electrical validation or review of lane B"}
    result = {"date": "2026-10-05", "summary": summary, "checks": checks, "circuits": rows, "findings": findings,
        "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in
            (Path(__file__), UNIT / "examples/inspect_domains.py", questions, baseline_path, sky_manifest,
             *sorted((UNIT / "src/netlist_decomposition").glob("*.py")))}}
    serialized = json.dumps(result, indent=2) + "\n"
    (output / "evidence.json").write_text(serialized)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(serialized)
    print(json.dumps(summary))
    for item in checks:
        if not item["passed"]:
            print("FAIL", item["name"])
    return int(summary["passed"] != summary["total"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="JSON controls report, or an artifact directory")
    raise SystemExit(run(parser.parse_args().output))
