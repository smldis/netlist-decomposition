"""Authored connectivity controls for local signal-path stage candidates.

Real MOS circuits exercise the public decomposition API. Explicit synthetic
upstream stage tags isolate route admission, multiple parents and feedback.
These controls establish connectivity behavior, not electrical operation or
independent corpus accuracy. Run with the containing ASS .venv/bin/python.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))

from spice_canonical.canonical_netlist import from_text  # noqa: E402
from netlist_decomposition import decompose  # noqa: E402
from netlist_decomposition.engine import BlockCandidate, BlockIndex, CircuitGraph  # noqa: E402
from recognition_corpus import renamed_match  # noqa: E402

RAILS = {"vdd_nets": ["vdd"], "vss_nets": ["0"]}
SIGNAL_BASES = {"mirror_signal_path", "direct_signal_path"}


def parsed(body):
    text = ("* Authored local signal-path control\n.model N NMOS\n.model P PMOS\n"
            ".subckt DUT in1 in2 ctrl vdd\n" + body + ".ends DUT\n")
    result = from_text(text, spice_format="ngspice")
    return text, result.subcircuits[0], result.diagnostics


def transistor(name, drain, gate, source, polarity):
    body = "0" if polarity == "N" else "vdd"
    return f"{name} {drain} {gate} {source} {body} {polarity}\n"


def root(polarity="N"):
    own, other, opposite = ("0", "vdd", "P") if polarity == "N" else ("vdd", "0", "N")
    return (transistor("MI1", "left", "in1", "tail", polarity)
            + transistor("MI2", "right", "in2", "tail", polarity)
            + transistor("MT", "tail", "ctrl", own, polarity)
            + transistor("ML1", "left", "left", other, opposite)
            + transistor("ML2", "right", "left", other, opposite))


def feed(polarity, variant="strict", output="out"):
    rail = "0" if polarity == "N" else "vdd"
    if variant == "series":
        body = (transistor("MF1", "feedmid", "b1", rail, polarity)
                + transistor("MF2", output, "b2", "feedmid", polarity)
                + transistor("MR1", "b1", "b1", rail, polarity)
                + transistor("MR2", "b2", "b2", "feedmid", polarity))
        return body, ("MF1", "MF2"), ("b1", "b2")
    if variant == "diode":
        body = (transistor("MFD", "feedmid", "feedmid", rail, polarity)
                + transistor("MF", output, "fb", "feedmid", polarity)
                + transistor("MR", "fb", "feedmid", rail, polarity))
        return body, ("MFD", "MF"), ("fb",)
    body = transistor("MF", output, "fb", rail, polarity)
    if variant != "unsupported":
        body += transistor("MR", "fb", "fb", rail, polarity)
    if variant == "mirror_only":
        # The feed output drives a same-polarity gate: strict bias recognition
        # abstains, but the reference/output mirror connectivity remains.
        body += transistor("MSENSE", "sense", output, rail, polarity)
    return body, ("MF",), ("fb",)


def cases():
    for polarity in ("N", "P"):
        rail = "0" if polarity == "N" else "vdd"
        opposite = "P" if polarity == "N" else "N"
        opposite_rail = "vdd" if polarity == "N" else "0"
        for variant in ("strict", "series", "diode", "mirror_only", "unsupported"):
            feed_body, feeding, controls = feed(opposite, variant)
            yield {"name": f"direct_{polarity.lower()}_{variant}",
                   "body": root(polarity) + transistor("MS", "out", "right", rail, polarity) + feed_body,
                   "recognition": "direct_signal_path", "signal": ("MS",), "feeding": feeding,
                   "controls": controls, "positive": variant != "unsupported", "variant": variant}
        feed_body, feeding, controls = feed(polarity)
        body = (root(polarity) + transistor("MS", "mirror", "right", rail, polarity)
                + transistor("MMR", "mirror", "mirror", opposite_rail, opposite)
                + transistor("MMO", "out", "mirror", opposite_rail, opposite) + feed_body)
        yield {"name": f"mirror_{polarity.lower()}", "body": body,
               "recognition": "mirror_signal_path", "signal": ("MS",), "feeding": feeding,
               "controls": controls, "reference": ("MMR",), "output_branch": ("MMO",), "positive": True}
        # A further direct stage must activate from the mirror-composed output.
        continuation = (transistor("MNEXT", "final", "out", opposite_rail, opposite)
                        + transistor("MFNEXT", "final", "fb", rail, polarity))
        yield {"name": f"mirror_{polarity.lower()}_then_direct", "body": body + continuation,
               "recognition": "mirror_signal_path", "signal": ("MS",), "feeding": feeding,
               "controls": controls, "reference": ("MMR",), "output_branch": ("MMO",),
               "positive": True, "continuation": True}
        yield {"name": f"mirror_{polarity.lower()}_missing_feed",
               "body": body.replace(feed_body, ""), "recognition": "mirror_signal_path",
               "signal": ("MS",), "positive": False}

    # A recognized bias branch still cannot be called an independent feed when
    # its external gate is driven by another differential-stage output.
    dual = (root() + transistor("MS", "out", "right", "vdd", "P")
            + transistor("MF", "out", "left", "0", "N")
            + transistor("MR", "left", "left", "0", "N"))
    yield {"name": "dual_output_drives", "body": dual, "recognition": "direct_signal_path",
           "signal": ("MS",), "positive": False}
    # A first-stage load plus an added sink is inverter-shaped but reuses its
    # supposed driver's ML2, so it is not a separately activated stage.
    overlap = (root() + transistor("MF", "right", "fb", "0", "N")
               + transistor("MR", "fb", "fb", "0", "N"))
    yield {"name": "driver_member_reuse", "body": overlap,
           "recognition": "direct_signal_path", "signal": ("ML2",), "positive": False}
    cascoded = (root() + transistor("MS", "inner", "right", "vdd", "P")
                + transistor("MC", "out", "left", "inner", "P") + feed("N")[0])
    yield {"name": "cascode_driven_by_other_output", "body": cascoded,
           "recognition": "direct_signal_path", "signal": ("MS", "MC"), "positive": False}
    yield {"name": "unattached_local_path", "body": transistor("MS", "out", "right", "vdd", "P") + feed("N")[0],
           "recognition": "direct_signal_path", "signal": ("MS",), "positive": False}


def serial(tag):
    return {**asdict(tag), "members": sorted(tag.members)}


def signal_tags(tags):
    return [t for t in tags if t.kind == "amplification_stage_candidate"
            and dict(t.properties).get("recognition") in SIGNAL_BASES]


def run():
    checks, rows = [], []

    def check(name, passed, detail=None):
        checks.append({"name": name, "passed": bool(passed),
                       **({"detail": detail} if detail is not None else {})})

    def connection_checks(name, tags):
        by_id = {t.id: t for t in tags}
        connections = [t for t in tags if t.kind == "stage_signal_connection"]
        for i, connection in enumerate(connections):
            props = dict(connection.properties)
            producer, consumer = by_id.get(props.get("producer_tag")), by_id.get(props.get("consumer_tag"))
            check(f"{name}/edge_{i}_references", producer is not None and consumer is not None)
            if producer is None or consumer is None:
                continue
            outs = {net for role, net in producer.nets if role.startswith("out_")}
            ins = {net for role, net in consumer.nets if role.startswith("in_")}
            check(f"{name}/edge_{i}_local_proof", bool(outs & ins)
                  and not producer.members & consumer.members
                  and props.get("relation") == "local_signal_attachment")
            check(f"{name}/edge_{i}_owned_roles",
                  set(connection.devices_for("producer")) == producer.members
                  and set(connection.devices_for("consumer")) == consumer.members)

    for case in cases():
        name = case["name"]
        text, circuit, diagnostics = parsed(case["body"])
        tags = decompose(circuit, **RAILS)
        candidates = signal_tags(tags)
        selected = [t for t in candidates if tuple(t.devices_for("signal_stack")) == case["signal"]
                    and dict(t.properties).get("recognition") == case["recognition"]]
        check(name + "/extraction", not diagnostics, [d.message for d in diagnostics])
        check(name + "/expected_candidate", len(selected) == int(case["positive"]), [serial(t) for t in selected])
        check(name + "/unresolved_without_number", all(t.level == 4
              and dict(t.properties).get("operation") == "unresolved"
              and "stage_index" not in dict(t.properties) for t in candidates))
        check(name + "/rename", renamed_match(circuit, tags, RAILS))
        if selected:
            tag = selected[0]
            by_id = {t.id: t for t in tags}
            props = dict(tag.properties)
            expected = set(case["signal"]) | set(case["feeding"]) | set(case.get("reference", ())) | set(case.get("output_branch", ()))
            check(name + "/local_members_only", tag.members == expected)
            check(name + "/ordered_feed", tag.devices_for("feeding_stack") == case["feeding"])
            check(name + "/ports", tag.net_for("in_1") == "right" and tag.net_for("out_1") == "out")
            check(name + "/feed_controls_retained", set(case["controls"]) <=
                  {net for role, net in tag.nets if role.startswith("control_")})
            segments = [(role, names) for role, names in tag.roles if role.startswith("feed_segment_")]
            check(name + "/ordered_segment_coverage", tuple(n for _, names in segments for n in names) == case["feeding"])
            for role, names in segments:
                evidence = by_id.get(props.get(role + "_tag"))
                check(name + "/" + role + "_reference", evidence is not None
                      and evidence.kind == props.get(role + "_basis")
                      and (evidence.devices_for("ordered_devices") or evidence.devices_for("current_mirror_branch")
                           or evidence.devices_for("current_branch")) == names)
            if case.get("reference"):
                check(name + "/mirror_roles", tag.devices_for("mirror_reference") == case["reference"]
                      and tag.devices_for("mirror_output") == case["output_branch"]
                      and tag.net_for("mirror_node") == "mirror")
                mirror = by_id.get(props.get("mirror_tag"))
                check(name + "/mirror_reference_evidence", mirror is not None
                      and mirror.kind == props.get("mirror_basis")
                      and mirror.members == set(case["reference"]) | set(case["output_branch"]))
            if case.get("variant") == "series":
                biases = [t for t in tags if t.kind == "current_mirror_branch"]
                check(name + "/separate_bias_evidence", all(any(t.members == {member} for t in biases)
                      for member in case["feeding"]) and not any(t.members == set(case["feeding"]) for t in biases))
            if case.get("variant") == "mirror_only":
                check(name + "/strict_bias_absent", not any(t.kind == "current_mirror_branch" and "MF" in t.members for t in tags))
                check(name + "/mirror_feed_evidence", any(t.kind == "current_mirror_block_candidate"
                      and set(t.devices_for("current_branch")) == {"MF"} for t in tags))
        if case.get("continuation"):
            next_tags = [t for t in candidates if t.devices_for("signal_stack") == ("MNEXT",)]
            check(name + "/continuation_once", len(next_tags) == 1)
            check(name + "/continuation_edge", bool(selected and next_tags) and any(
                  dict(t.properties).get("producer_tag") == selected[0].id
                  and dict(t.properties).get("consumer_tag") == next_tags[0].id
                  for t in tags if t.kind == "stage_signal_connection"))
        if name == "mirror_n":
            for level in (1, 2, 3, 4):
                limited = decompose(circuit, max_level=level, **RAILS)
                check(name + f"/max_level_{level}", all(t.level is None or t.level <= level for t in limited)
                      and bool(signal_tags(limited)) == (level == 4)
                      and any(t.kind == "stage_signal_connection" for t in limited) == (level == 4))
        connection_checks(name, tags)
        rows.append({"name": name, "netlist": text,
                     "interpretations": [serial(t) for t in tags if t.kind in
                       {"amplification_stage", "amplification_stage_candidate", "stage_signal_connection"}]})

    synthetic_controls(check, connection_checks, rows)
    sources = [Path(__file__), UNIT / "scripts/recognition_corpus.py", *sorted((UNIT / "src/netlist_decomposition").glob("*.py"))]
    return {"scope": "Authored connectivity controls; synthetic upstream evidence is explicitly identified; no simulation or accuracy claim",
            "python": sys.version,
            "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
            "circuits": rows, "checks": checks, "passed": sum(c["passed"] for c in checks), "total": len(checks)}


def synthetic_controls(check, connection_checks, rows):
    # Seeded evidence isolates graph behavior from the differential recognizer.
    from netlist_decomposition.signal_paths import resolve_signal_paths

    body = (transistor("MA", "b", "a", "vdd", "P")
            + transistor("MFA", "b", "bias", "0", "N")
            + transistor("MB", "c", "b", "vdd", "P")
            + transistor("MFB", "c", "bias", "0", "N")
            + transistor("MC", "d", "c", "vdd", "P")
            + transistor("MFC", "d", "bias", "0", "N")
            + transistor("MR", "bias", "bias", "0", "N")
            + transistor("MX", "unused1", "ctrl", "0", "N")
            + transistor("MY", "unused2", "ctrl", "0", "N"))
    for name, seeds, expected, cycle in (
        ("ancestor_reuse", (("MC", "a"),), {"MA", "MB"}, False),
        ("alternate_route", (("MC", "a"), ("MX", "b")), {"MA", "MB", "MC"}, False),
        ("multiple_parents", (("MX", "a"), ("MY", "a")), {"MA", "MB", "MC"}, False),
        ("feedback_cycle", (("MX", "a"),), {"MA", "MB"}, True),
    ):
        case_body = body if not cycle else body.replace("MB c b", "MB a b").replace("MFB c bias", "MFB a bias")
        text, circuit, diagnostics = parsed(case_body)
        graph, blocks = CircuitGraph(circuit, **RAILS), BlockIndex()
        for tag in decompose(circuit, max_level=2, **RAILS):
            blocks.add(BlockCandidate(tag.kind, tag.members, tag.roles, tag.nets, tag.properties), rule=tag.rule)
        for owned, output in seeds:
            blocks.add(BlockCandidate("amplification_stage_candidate", frozenset({owned}),
                       (("transconductance", (owned,)),),
                       (("in_1", "in1"), ("in_2", "in2"), ("out_1", output)),
                       (("recognition", "automatic_current_path"), ("operation", "unresolved"))),
                       rule="Authored synthetic differential root")
        resolve_signal_paths(graph, blocks)
        tags = blocks.as_tuple()
        candidates = signal_tags(tags)
        observed = [t.devices_for("signal_stack")[0] for t in candidates]
        check(name + "/extraction", not diagnostics)
        check(name + "/admitted_members", set(observed) == expected, observed)
        check(name + "/local_identity_not_route_count", len(observed) == len(set(observed)))
        connection_checks(name, tags)
        by_signal = {t.devices_for("signal_stack")[0]: t for t in candidates}
        edges = {(dict(t.properties).get("producer_tag"), dict(t.properties).get("consumer_tag"))
                 for t in tags if t.kind == "stage_signal_connection"}
        if name == "multiple_parents" and "MA" in by_signal:
            check(name + "/all_parents_retained", sum(consumer == by_signal["MA"].id for _, consumer in edges) == 2)
        if cycle and {"MA", "MB"} <= by_signal.keys():
            check(name + "/cycle_edges_retained", (by_signal["MA"].id, by_signal["MB"].id) in edges
                  and (by_signal["MB"].id, by_signal["MA"].id) in edges)
        rows.append({"name": name, "netlist": text,
                     "scope": "Synthetic differential-root membership/output evidence; actual lower-level recognition and signal-path composition",
                     "seed_owned_members_and_outputs": seeds,
                     "interpretations": [serial(t) for t in tags if t.kind in
                       {"amplification_stage_candidate", "stage_signal_connection"}]})

    # A pre-existing formal stage is structural evidence too. Its secondary
    # gate must not disappear when the new route checker wraps that stage.
    # The local root->formal attachment may be represented only if the formal
    # node is activated through a valid route; its mere prior existence does
    # not establish a single-driven route to the following inferred stage.
    name = "formal_node_secondary_control"
    case_body = body.replace("MFA b bias", "MFA b driven_control")
    case_body += transistor("MRC", "driven_control", "driven_control", "0", "N")
    text, circuit, diagnostics = parsed(case_body)
    graph, blocks = CircuitGraph(circuit, **RAILS), BlockIndex()
    for tag in decompose(circuit, max_level=2, **RAILS):
        blocks.add(BlockCandidate(tag.kind, tag.members, tag.roles, tag.nets, tag.properties), rule=tag.rule)
    blocks.add(BlockCandidate("amplification_stage_candidate", frozenset({"MX"}),
               (("transconductance", ("MX",)),),
               (("in_1", "in1"), ("in_2", "in2"), ("out_1", "a"), ("out_2", "driven_control")),
               (("recognition", "automatic_current_path"), ("operation", "unresolved"))),
               rule="Authored synthetic differential root")
    blocks.add(BlockCandidate("amplification_stage", frozenset({"MA", "MFA"}),
               (("transconductance", ("MA",)), ("stage_bias", ("MFA",))),
               (("in_1", "a"), ("out_1", "b")),
               (("inverting", "true"), ("stage_class", "ainvc"), ("stage_index", "2"))),
               rule="Authored synthetic pre-existing formal stage")
    resolve_signal_paths(graph, blocks)
    tags = blocks.as_tuple()
    check(name + "/extraction", not diagnostics)
    check(name + "/no_route_through_driven_bias", not signal_tags(tags),
          [serial(t) for t in signal_tags(tags)])
    check(name + "/formal_tag_preserved", len(blocks.of_kind("amplification_stage")) == 1)
    connection_checks(name, tags)
    rows.append({"name": name, "netlist": text,
                 "scope": "Synthetic differential root and pre-existing formal stage; real secondary gate and downstream circuitry",
                 "interpretations": [serial(t) for t in tags if t.kind in
                   {"amplification_stage", "amplification_stage_candidate", "stage_signal_connection"}]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"{result['passed']}/{result['total']} signal-path controls pass; {args.output}")
    for check in result["checks"]:
        if not check["passed"]:
            print("FAILED", check["name"], check.get("detail", ""))
    return int(result["passed"] != result["total"])


if __name__ == "__main__":
    raise SystemExit(main())
