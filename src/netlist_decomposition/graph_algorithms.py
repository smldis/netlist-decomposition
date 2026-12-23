"""Small deterministic graph operations shared by evidence consumers.

These operations know vertex identities, not circuit semantics. Each consumer
is responsible for the meaning and admissibility of its directed edges.
"""
from __future__ import annotations

from collections.abc import Iterable


def strongly_connected(vertices: Iterable[str], arcs: Iterable[tuple[str, str]]) -> tuple[tuple[str, ...], ...]:
    """Return all strongly connected components, including singleton vertices.

    Iterative two-pass traversal avoids recursion limits for long bias chains.
    Parallel edges affect witnesses in the caller, not component membership.
    """
    vertices = tuple(sorted(set(vertices)))
    if any(not isinstance(v, str) or not v for v in vertices):
        raise ValueError("Graph vertices require nonempty string identities")
    forward = {v: set() for v in vertices}
    backward = {v: set() for v in vertices}
    for source, target in arcs:
        if source not in forward or target not in forward:
            raise ValueError("Graph arc references an absent vertex")
        forward[source].add(target)
        backward[target].add(source)
    visited, order = set(), []
    for start in vertices:
        if start in visited:
            continue
        visited.add(start)
        stack = [(start, iter(sorted(forward[start])))]
        while stack:
            vertex, children = stack[-1]
            child = next(children, None)
            if child is None:
                order.append(vertex)
                stack.pop()
            elif child not in visited:
                visited.add(child)
                stack.append((child, iter(sorted(forward[child]))))
    assigned, components = set(), []
    for start in reversed(order):
        if start in assigned:
            continue
        assigned.add(start)
        component, stack = [], [start]
        while stack:
            vertex = stack.pop()
            component.append(vertex)
            for child in sorted(backward[vertex], reverse=True):
                if child not in assigned:
                    assigned.add(child)
                    stack.append(child)
        components.append(tuple(sorted(component)))
    return tuple(sorted(components))
