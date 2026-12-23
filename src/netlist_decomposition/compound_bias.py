"""Exact compound reference/control geometry, without named mirror variants.

Existing strict/candidate mirrors retain their claims. New relations expose
coupled gate/source references and two lower branches with distinct control nets
sharing an upper control; they do not infer current ratios or fixed biases.
"""
from __future__ import annotations

from itertools import combinations, product

from .engine import BlockCandidate
from .mos_interfaces import resolve_mos_terminals

RULE = "Compound reference and branch-control geometry"


def resolve_compound_bias(graph, blocks) -> None:
    """Append two source-witnessed compound relations after bias recognition."""
    pins = {d.name: p for d in graph.circuit.devices if d.type in {"nmos", "pmos"}
            and (p := resolve_mos_terminals(d)) is not None and p.drain != p.source and p.gate != p.source}
    if len(graph.devices) != len(graph.circuit.devices):
        return
    def same(names):
        return len({graph.devices[n].type for n in names}) == 1
    def body_roles(names):
        return tuple((f"device_{i}_{role}", net) for i, name in enumerate(names, 1)
                     for role, net in (("body", pins[name].body), ("pwell", pins[name].pwell), ("nwell", pins[name].nwell))
                     if net is not None)
    def body_basis(names):
        return tuple((f"device_{i}_body_basis", pins[name].body_basis) for i, name in enumerate(names, 1)
                     if pins[name].body_basis == "implicit_source_tie")
    for mirror in tuple(blocks):
        if mirror.kind not in {"current_mirror_block", "current_mirror_block_candidate"}:
            continue
        ref = mirror.devices_for("voltage_bias") or mirror.devices_for("voltage_branch")
        out = mirror.devices_for("current_mirror_branch") or mirror.devices_for("current_branch")
        if any(n not in pins for n in (*ref, *out)):
            continue
        # Containment pruning legitimately removes the simple sub-mirror in
        # the LOADBench witness. Consume the retained complete mirror's exact
        # two branch roles instead of requiring that deleted intermediate tag.
        if len(ref) == len(out) == 2:
            fn, dn = ref
            rn, cn = out
            r, f, d, c = (pins[n] for n in (rn, fn, dn, cn))
            names = (rn, fn, dn, cn)
            if (len(set(names)) == 4 and same(names) and r.gate == r.drain == f.gate
                    and r.source == f.source and d.source == f.drain and d.gate == d.drain == c.gate
                    and c.source == r.drain and len({r.source, r.drain, f.drain, d.drain, c.drain}) == 5):
                blocks.add(BlockCandidate("coupled_gate_source_reference", frozenset(names),
                    (("source_reference", (rn,)), ("feeding_branch", (fn,)), ("gate_reference", (dn,)), ("consumer", (cn,))),
                    (("root", r.source), ("source_reference", r.drain), ("intermediate", f.drain),
                     ("gate_reference", d.drain), ("output", c.drain), *body_roles(names)),
                    (("mirror_tag", mirror.id), ("reference_authority", mirror.kind),
                     ("claim", "exact_coupled_gate_and_source_reference_incidence"), ("operation", "unresolved"),
                     *body_basis(names))), rule=RULE)
        if len(ref) != 1 or len(out) != 1:
            continue
        r, f = pins[ref[0]], pins[out[0]]
        if not same((*ref, *out)) or not (r.drain == r.gate == f.gate and r.source == f.source):
            continue
        for dn, d in pins.items():
            if dn in (*ref, *out) or not same((*ref, dn)) or d.gate != d.drain or d.source != f.drain:
                continue
            for cn, c in pins.items():
                names = (*ref, *out, dn, cn)
                if (len(set(names)) != 4 or not same(names) or c.gate != d.drain or c.source != r.drain
                        or len({r.source, r.drain, f.drain, d.drain, c.drain}) != 5):
                    continue
                blocks.add(BlockCandidate("coupled_gate_source_reference", frozenset(names),
                    (("source_reference", ref), ("feeding_branch", out), ("gate_reference", (dn,)), ("consumer", (cn,))),
                    (("root", r.source), ("source_reference", r.drain), ("intermediate", f.drain),
                     ("gate_reference", d.drain), ("output", c.drain), *body_roles(names)),
                    (("mirror_tag", mirror.id), ("reference_authority", mirror.kind),
                     ("claim", "exact_coupled_gate_and_source_reference_incidence"), ("operation", "unresolved"),
                     *body_basis(names))), rule=RULE)
    # Two-device same-polarity source-to-drain paths. Neither lower control is
    # silently identified with the other; all three controls have independent
    # literal diode references at the common branch source.
    paths = []
    for low_name, low in pins.items():
        for high_name, high in pins.items():
            if (low_name == high_name or not same((low_name, high_name)) or low.drain != high.source
                    or low.gate == low.drain or high.gate == high.drain
                    or len({low.source, low.drain, high.drain}) != 3):
                continue
            paths.append((low_name, high_name))
    for first, second in combinations(paths, 2):
        a, b, c, d = (pins[n] for n in (*first, *second))
        if (len(set((*first, *second))) != 4 or not same((*first, *second))
                or a.source != c.source or b.gate != d.gate or a.gate == c.gate
                or len({a.source, a.drain, b.drain, c.drain, d.drain}) != 5
                or len({a.gate, c.gate, b.gate}) != 3
                or {a.gate, c.gate, b.gate} & {a.source, a.drain, b.drain, c.drain, d.drain}):
            continue
        controls = (a.gate, c.gate, b.gate)
        references = [tuple(name for name, p in pins.items() if name not in (*first, *second)
                            and same((*first, name)) and p.source == a.source and p.drain == p.gate == control)
                      for control in controls]
        for diodes in product(*references):
            names = (*first, *second, *diodes)
            if len(set(names)) != 7:
                continue
            blocks.add(BlockCandidate("multi_reference_controlled_stacks", frozenset(names),
                (("branch_1", first), ("branch_2", second), ("lower_reference_1", (diodes[0],)),
                 ("lower_reference_2", (diodes[1],)), ("upper_reference", (diodes[2],))),
                (("source", a.source), ("output_1", b.drain), ("output_2", d.drain),
                 ("lower_control_1", a.gate), ("lower_control_2", c.gate), ("shared_upper_control", b.gate),
                 ("internal_1", a.drain), ("internal_2", c.drain), *body_roles(names)),
                (("claim", "distinct_lower_controls_and_shared_upper_control_with_diode_references"),
                 ("operation", "unresolved"), ("mirror_ratio", "unproved"), *body_basis(names))), rule=RULE)
