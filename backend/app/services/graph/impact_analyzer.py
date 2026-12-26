"""Change impact analysis service powered by NetworkX reverse dependency traversal."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import networkx as nx

from app.models.graph import RepositoryGraphEdge, RepositoryGraphNode

# Edges where source depends on target -> reverse traversal finds dependents of target.
_DEPENDENCY_EDGE_TYPES = frozenset(
    {"IMPORTS", "CALLS", "INHERITS", "USES", "DEPENDS_ON", "RELATES_TO", "EXPOSES"}
)


@dataclass(frozen=True)
class ImpactedComponent:
    node_key: str
    node_type: str
    label: str
    file_path: str | None
    line_start: int | None
    impact_kind: str  # direct | transitive
    distance: int
    relationship_path: list[str]
    confidence: str
    evidence: str


@dataclass(frozen=True)
class ImpactAnalysisResult:
    target_query: str
    seed_nodes: list[str]
    direct_impacts: list[ImpactedComponent]
    transitive_impacts: list[ImpactedComponent]
    affected_endpoints: list[ImpactedComponent]
    affected_models: list[ImpactedComponent]


def analyze_change_impact(
    *,
    nodes: list[RepositoryGraphNode],
    edges: list[RepositoryGraphEdge],
    target: str,
    max_depth: int = 4,
) -> ImpactAnalysisResult:
    """Calculate direct and transitive potential impacts using NetworkX reverse BFS.

    Never claims a component is definitely broken; reports static evidence and confidence.
    """
    node_by_key = {n.node_key: n for n in nodes}
    rev_graph = nx.DiGraph()
    edge_meta: dict[tuple[str, str], RepositoryGraphEdge] = {}

    for n in nodes:
        rev_graph.add_node(n.node_key)

    for e in edges:
        if e.relationship_type not in _DEPENDENCY_EDGE_TYPES:
            continue
        # If A --IMPORTS/CALLS/USES--> B, then changing B potentially impacts A.
        rev_graph.add_edge(e.target_node_key, e.source_node_key)
        edge_meta[(e.target_node_key, e.source_node_key)] = e

    # Match seed nodes by exact node_key, file_path, label, or qualified_name
    needle = target.strip().lower()
    seed_keys = [
        n.node_key
        for n in nodes
        if n.node_key.lower() == needle
        or (n.file_path and n.file_path.lower() == needle)
        or n.label.lower() == needle
        or (n.qualified_name and n.qualified_name.lower() == needle)
    ]

    if not seed_keys:
        return ImpactAnalysisResult(
            target_query=target,
            seed_nodes=[],
            direct_impacts=[],
            transitive_impacts=[],
            affected_endpoints=[],
            affected_models=[],
        )

    visited: dict[str, tuple[int, list[str], str, str]] = {}
    queue: deque[tuple[str, int, list[str]]] = deque()
    for sk in seed_keys:
        visited[sk] = (0, [sk], "detected", "seed")
        queue.append((sk, 0, [sk]))

    while queue:
        current, depth, path = queue.popleft()
        if depth >= max_depth:
            continue
        for dependent in rev_graph.successors(current):
            if dependent in visited or dependent not in node_by_key:
                continue
            em = edge_meta.get((current, dependent))
            rel_label = em.relationship_type if em else "DEPENDS_ON"
            conf = em.confidence if em else "inferred"
            ev = em.evidence if em else f"Dependent of {current}"
            new_path = path + [f"{rel_label} -> {dependent}"]
            visited[dependent] = (depth + 1, new_path, conf, ev)
            queue.append((dependent, depth + 1, new_path))

    direct: list[ImpactedComponent] = []
    transitive: list[ImpactedComponent] = []
    endpoints: list[ImpactedComponent] = []
    models: list[ImpactedComponent] = []

    for key, (dist, path, conf, ev) in sorted(visited.items(), key=lambda x: (x[1][0], x[0])):
        if dist == 0:
            continue
        node = node_by_key[key]
        kind = "direct" if dist == 1 else "transitive"
        item = ImpactedComponent(
            node_key=node.node_key,
            node_type=node.node_type,
            label=node.label,
            file_path=node.file_path,
            line_start=node.line_start,
            impact_kind=kind,
            distance=dist,
            relationship_path=path,
            confidence=conf if dist == 1 else "inferred",
            evidence=ev,
        )
        if kind == "direct":
            direct.append(item)
        else:
            transitive.append(item)
        if node.node_type == "api_endpoint":
            endpoints.append(item)
        if node.node_type == "database_model":
            models.append(item)

    return ImpactAnalysisResult(
        target_query=target,
        seed_nodes=seed_keys,
        direct_impacts=direct,
        transitive_impacts=transitive,
        affected_endpoints=endpoints,
        affected_models=models,
    )
