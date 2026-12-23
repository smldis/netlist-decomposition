"""Authored controls for automatic tail-current paths, without supplied bias roles.

These static experiments check connectivity evidence, not current direction,
DC operation, transistor saturation, application intent or circuit accuracy.
Run with the containing ASS Python environment; no simulation or pytest.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))

from spice_canonical.canonical_netlist import from_text  # noqa: E402
from netlist_decomposition import decompose  # noqa: E402
from recognition_corpus import renamed_match  # noqa: E402


def cases():
    for polarity in ("N", "P"):
        bulk = "0" if polarity == "N" else "vdd"
        pair = f"M1 left in1 tail {bulk} {polarity}\nM2 right in2 tail {bulk} {polarity}\n"
        tail = f"Mtail tail ctrl return {bulk} {polarity}\n"
        base = {"common_source": "tail", "mos_type": polarity.lower() + "mos"}
        mos = {**base, "mechanism": "mos_stack", "feeding_devices": ["Mtail"],
               "ordered_devices": ["Mtail"], "return": "return", "control_1": "ctrl"}
        variants = [
            ("gate_port", pair + tail, "ctrl return", {**mos,
             "control_1_connection": "gate_only", "control_1_scope": "port"}),
            ("gate_undeclared", pair + tail, "return", {**mos,
             "control_1_connection": "gate_only", "control_1_scope": "undeclared"}),
            ("opaque_undeclared", pair + tail + "Xdrive ctrl return hidden_driver\n", "return", {**mos,
             "control_1_connection": "connected", "control_1_scope": "undeclared"}),
            ("stack", pair + tail.replace("Mtail tail", "Mtail middle")
             + f"Mcasc tail cas middle {bulk} {polarity}\n", "ctrl cas return", [{**mos,
             "feeding_devices": ["Mcasc"], "ordered_devices": ["Mcasc"],
             "return": "middle", "control_1": "cas", "control_1_connection": "gate_only",
             "control_1_scope": "port"}, {**mos,
             "feeding_devices": ["Mcasc", "Mtail"], "ordered_devices": ["Mtail", "Mcasc"],
             "control_1_connection": "gate_only", "control_1_scope": "port", "control_2": "cas",
             "control_2_connection": "gate_only", "control_2_scope": "port"}]),
            ("branched_port_endpoint", pair
             + f"Mup tail ctrl IB {bulk} {polarity}\nMlo IB lowctrl 0 {bulk} {polarity}\n"
             + "Iextra IB 0 AC 1\n", "IB ctrl lowctrl", [{**mos,
             "feeding_devices": ["Mup"], "ordered_devices": ["Mup"], "return": "IB",
             "control_1_connection": "gate_only", "control_1_scope": "port"}, {**mos,
             "feeding_devices": ["Mlo", "Mup"], "ordered_devices": ["Mlo", "Mup"], "return": "0",
             "control_1": "lowctrl", "control_1_connection": "gate_only", "control_1_scope": "port",
             "control_2": "ctrl", "control_2_connection": "gate_only", "control_2_scope": "port"}]),
            ("boundary", pair, "tail", {**base, "mechanism": "boundary_terminal",
             "feeding_devices": [], "ordered_devices": [], "return": None}),
            ("missing_top_ports", pair, None, None),
            ("rail_is_not_boundary", pair, "tail", None),
        ]
        for positive, negative in (("tail", "return"), ("return", "tail")):
            variants.append((f"isource_{positive}", pair + f"Itail {positive} {negative} AC 1\n",
                             "return", {**base, "mechanism": "ideal_current_source",
                             "feeding_devices": ["Itail"], "ordered_devices": [],
                             "return": "return", "positive": positive, "negative": negative}))
        for name, body, ports, expected in variants:
            yield {"name": f"{polarity.lower()}_{name}", "body": body, "ports": ports,
                   "expected": expected, "rail_tail": name == "rail_is_not_boundary",
                   "opaque": name == "opaque_undeclared"}
        for name, bad_pair in (
            ("cross_gates", pair.replace("left in1", "left right").replace("right in2", "right left")),
            ("one_cross_gate", pair.replace("left in1", "left right")),
            ("equal_gates", pair.replace("in2", "in1")),
            ("unknown_polarity", pair.replace(f" {polarity}\n", " U\n")),
            ("opposite_polarity", pair.replace(f"right in2 tail {bulk} {polarity}",
                                             f"right in2 tail {bulk} {'P' if polarity == 'N' else 'N'}")),
        ):
            yield {"name": f"{polarity.lower()}_{name}", "body": bad_pair + tail,
                   "ports": "ctrl return", "expected": None}


def matches(tag, expected):
    roles, nets, props = dict(tag.roles), dict(tag.nets), dict(tag.properties)
    feeding = expected["feeding_devices"]
    required_members = frozenset(("M1", "M2", *feeding))
    return (tag.members == required_members and tag.level == 2
            and set(roles.get("input_pair", ())) == {"M1", "M2"}
            and set(roles.get("feeding_devices", ())) == set(feeding)
            and list(roles.get("ordered_devices", ())) == expected["ordered_devices"]
            and props.get("operation") == "unresolved"
            and all((props if key in {"mechanism", "mos_type"} or key.endswith(("_scope", "_connection"))
                     else nets).get(key) == value for key, value in expected.items()
                    if key not in {"feeding_devices", "ordered_devices"}))


def run():
    rows = []
    for case in cases():
        ports = case["ports"]
        body = case["body"] if ports is None else f".subckt dut in1 in2 {ports}\n{case['body']}.ends dut\n"
        text = "* Authored automatic-current-path control\n.model N NMOS\n.model P PMOS\n" + body
        parsed = from_text(text, spice_format="ngspice")
        circuit = parsed.top if ports is None else parsed.subcircuits[0]
        rails = {"vdd_nets": ["vdd"], "vss_nets": ["0"]}
        if case.get("rail_tail"):
            rails["vss_nets"].append("tail")
        tags = decompose(circuit, **rails)
        found = [tag for tag in tags if tag.kind == "tail_current_path"
                 and set(tag.devices_for("input_pair")) == {"M1", "M2"}]
        expected = case["expected"]
        wanted = expected if isinstance(expected, list) else [expected] if expected else []
        correct = len(found) == len(wanted) and all(
            sum(matches(tag, item) for tag in found) == 1 for item in wanted)
        rename_ok = renamed_match(circuit, tags, rails)
        stronger_claim = any(t.kind in {"differential_pair", "transconductance", "amplification_stage"}
                             and {"M1", "M2"} <= t.members for t in tags)
        diagnostics = [d.message for d in parsed.diagnostics]
        extraction_ok = not diagnostics or (case.get("opaque", False)
                                            and all("hidden_driver" in d for d in diagnostics))
        rows.append({"name": case["name"], "netlist": text, "expected": expected,
                     "observed": [{"members": sorted(t.members), "roles": dict(t.roles),
                                   "nets": dict(t.nets), "properties": dict(t.properties)} for t in found],
                     "diagnostics": diagnostics, "rename_invariant": rename_ok,
                     "pair_promoted_to_stronger_claim": stronger_claim,
                     "passed": bool(correct and rename_ok and extraction_ok and not stronger_claim)})
    sources = [Path(__file__), UNIT / "scripts/recognition_corpus.py",
               *sorted((UNIT / "src/netlist_decomposition").glob("*.py"))]
    return {"scope": "Authored structural controls; no manual bias roles or electrical qualification",
            "python": sys.version, "source_sha256": {
                str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
            "cases": rows, "passed": sum(r["passed"] for r in rows), "total": len(rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"{result['passed']}/{result['total']} current-path controls pass; {args.output}")
    return 0 if result["passed"] == result["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
