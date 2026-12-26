"""NetworkX-backed dependency graph builder producing deduplicated nodes and edges."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import PurePosixPath
from uuid import UUID

import networkx as nx

from app.services.graph.symbol_extractor import FileExtractionResult


@dataclass(frozen=True)
class GraphNodeData:
    node_key: str
    node_type: str  # repository | directory | file | module | class | function | method | api_endpoint | database_model | external_dependency
    label: str
    qualified_name: str | None = None
    file_path: str | None = None
    line_start: int | None = None
    line_end: int | None = None
    language: str | None = None
    content_sha256: str | None = None
    metadata_json: dict = field(default_factory=dict)


@dataclass(frozen=True)
class GraphEdgeData:
    source_node_key: str
    target_node_key: str
    relationship_type: str  # CONTAINS | IMPORTS | CALLS | DEFINES | INHERITS | EXPOSES | USES | DEPENDS_ON | RELATES_TO
    source_file: str | None
    line_number: int | None
    detection_method: str
    confidence: str  # detected | inferred | unresolved
    evidence: str


@dataclass(frozen=True)
class BuiltGraphResult:
    nodes: list[GraphNodeData]
    edges: list[GraphEdgeData]
    is_partial: bool


def build_repository_graph(
    *,
    repository_id: UUID,
    repo_label: str,
    file_paths: list[str],
    extractions: list[FileExtractionResult],
    file_hashes: dict[str, str],
    external_dependencies: list[tuple[str, str, str]],  # (dep_name, ecosystem, source_manifest)
    max_nodes: int = 1000,
    max_edges: int = 2500,
) -> BuiltGraphResult:
    """Build a directed NetworkX dependency graph with deduplicated nodes and edges."""
    G = nx.DiGraph()
    node_map: dict[str, GraphNodeData] = {}
    edge_map: dict[tuple[str, str, str], GraphEdgeData] = {}
    is_partial = False

    def add_node(node: GraphNodeData) -> bool:
        nonlocal is_partial
        if node.node_key in node_map:
            return True
        if len(node_map) >= max_nodes:
            is_partial = True
            return False
        node_map[node.node_key] = node
        G.add_node(node.node_key, node_type=node.node_type, label=node.label)
        return True

    def add_edge(edge: GraphEdgeData) -> None:
        nonlocal is_partial
        if edge.source_node_key not in node_map or edge.target_node_key not in node_map:
            return
        key = (edge.source_node_key, edge.target_node_key, edge.relationship_type)
        if key in edge_map:
            return
        if len(edge_map) >= max_edges:
            is_partial = True
            return
        edge_map[key] = edge
        G.add_edge(
            edge.source_node_key,
            edge.target_node_key,
            relationship_type=edge.relationship_type,
        )

    # 1. Root repository node
    repo_key = f"repo:{repository_id}"
    add_node(
        GraphNodeData(
            node_key=repo_key,
            node_type="repository",
            label=repo_label,
            qualified_name=repo_label,
        )
    )

    # 2. Directories & files + CONTAINS edges
    module_to_file_key: dict[str, str] = {}
    for raw_path in sorted(set(file_paths)):
        parts = [p for p in raw_path.split("/") if p]
        parent_key = repo_key
        for i in range(len(parts) - 1):
            dir_path = "/".join(parts[: i + 1])
            dir_key = f"dir:{dir_path}"
            if add_node(
                GraphNodeData(
                    node_key=dir_key,
                    node_type="directory",
                    label=parts[i],
                    qualified_name=dir_path,
                    file_path=dir_path,
                )
            ):
                add_edge(
                    GraphEdgeData(
                        source_node_key=parent_key,
                        target_node_key=dir_key,
                        relationship_type="CONTAINS",
                        source_file=dir_path,
                        line_number=None,
                        detection_method="file_tree",
                        confidence="detected",
                        evidence=f"Directory {dir_path}",
                    )
                )
                parent_key = dir_key

        file_key = f"file:{raw_path}"
        posix = PurePosixPath(raw_path)
        mod_stem = raw_path.rsplit(".", 1)[0].replace("/", ".")
        module_to_file_key[mod_stem] = file_key
        module_to_file_key[mod_stem.rsplit(".", 1)[-1]] = file_key
        module_to_file_key[raw_path] = file_key

        if add_node(
            GraphNodeData(
                node_key=file_key,
                node_type="file",
                label=posix.name,
                qualified_name=raw_path,
                file_path=raw_path,
                content_sha256=file_hashes.get(raw_path),
            )
        ):
            add_edge(
                GraphEdgeData(
                    source_node_key=parent_key,
                    target_node_key=file_key,
                    relationship_type="CONTAINS",
                    source_file=raw_path,
                    line_number=None,
                    detection_method="file_tree",
                    confidence="detected",
                    evidence=f"File {raw_path}",
                )
            )

    # 3. Symbol nodes & DEFINES edges
    symbol_key_by_name: dict[str, str] = {}
    symbol_key_by_qname: dict[str, str] = {}
    table_to_model_key: dict[str, str] = {}

    for ext in extractions:
        file_key = f"file:{ext.file_path}"
        if file_key not in node_map:
            add_node(
                GraphNodeData(
                    node_key=file_key,
                    node_type="file",
                    label=PurePosixPath(ext.file_path).name,
                    qualified_name=ext.file_path,
                    file_path=ext.file_path,
                    language=ext.language,
                    content_sha256=file_hashes.get(ext.file_path),
                )
            )
        else:
            existing_f = node_map[file_key]
            if not existing_f.language:
                node_map[file_key] = GraphNodeData(
                    node_key=existing_f.node_key,
                    node_type=existing_f.node_type,
                    label=existing_f.label,
                    qualified_name=existing_f.qualified_name,
                    file_path=existing_f.file_path,
                    language=ext.language,
                    content_sha256=existing_f.content_sha256,
                    metadata_json=existing_f.metadata_json,
                )

        for sym in ext.symbols:
            if sym.symbol_type in {"import", "export", "call"}:
                continue
            node_key = f"{sym.symbol_type}:{sym.qualified_name}"
            if add_node(
                GraphNodeData(
                    node_key=node_key,
                    node_type=sym.symbol_type,
                    label=sym.name,
                    qualified_name=sym.qualified_name,
                    file_path=sym.file_path,
                    line_start=sym.line_start,
                    line_end=sym.line_end,
                    language=sym.language,
                    content_sha256=file_hashes.get(sym.file_path),
                    metadata_json=sym.metadata,
                )
            ):
                symbol_key_by_qname[sym.qualified_name] = node_key
                symbol_key_by_name.setdefault(sym.name, node_key)
                if sym.symbol_type == "database_model" and sym.metadata.get("tablename"):
                    table_to_model_key[str(sym.metadata["tablename"])] = node_key

                parent_key = file_key
                if sym.parent_symbol:
                    candidate = f"class:{ext.file_path.rsplit('.', 1)[0].replace('/', '.')}.{sym.parent_symbol}"
                    if candidate in node_map:
                        parent_key = candidate
                    else:
                        model_candidate = f"database_model:{ext.file_path.rsplit('.', 1)[0].replace('/', '.')}.{sym.parent_symbol}"
                        if model_candidate in node_map:
                            parent_key = model_candidate

                add_edge(
                    GraphEdgeData(
                        source_node_key=parent_key,
                        target_node_key=node_key,
                        relationship_type="DEFINES",
                        source_file=sym.file_path,
                        line_number=sym.line_start,
                        detection_method="symbol_extraction",
                        confidence="detected",
                        evidence=f"{sym.symbol_type} '{sym.name}' at {sym.file_path}:L{sym.line_start}",
                    )
                )

    # 4. External dependencies from manifests
    dep_key_by_name: dict[str, str] = {}
    for dep_name, ecosystem, manifest in external_dependencies:
        dep_key = f"ext:{ecosystem}:{dep_name.lower()}"
        if add_node(
            GraphNodeData(
                node_key=dep_key,
                node_type="external_dependency",
                label=dep_name,
                qualified_name=f"{ecosystem}:{dep_name}",
                file_path=manifest,
                metadata_json={"ecosystem": ecosystem},
            )
        ):
            dep_key_by_name[dep_name.lower()] = dep_key
            manifest_key = f"file:{manifest}"
            if manifest_key in node_map:
                add_edge(
                    GraphEdgeData(
                        source_node_key=manifest_key,
                        target_node_key=dep_key,
                        relationship_type="DEPENDS_ON",
                        source_file=manifest,
                        line_number=None,
                        detection_method="manifest_dependency",
                        confidence="detected",
                        evidence=f"Declared in {manifest}",
                    )
                )

    # 5. Resolve extracted relationships (IMPORTS, CALLS, INHERITS, EXPOSES, USES, RELATES_TO)
    for ext in extractions:
        for rel in ext.relations:
            if rel.source_type == "file":
                src_key = f"file:{rel.source_qualified_name}"
            else:
                src_key = symbol_key_by_qname.get(rel.source_qualified_name)
            if not src_key or src_key not in node_map:
                continue

            tgt_key: str | None = None
            confidence = rel.confidence

            if rel.relationship_type == "IMPORTS":
                # Try matching internal file first
                norm_target = rel.target_name.lstrip(".").replace("/", ".")
                matched_file = (
                    module_to_file_key.get(norm_target)
                    or next(
                        (
                            fk
                            for mod, fk in module_to_file_key.items()
                            if mod.endswith(f".{norm_target}") or mod == norm_target
                        ),
                        None,
                    )
                )
                if matched_file and matched_file != src_key:
                    tgt_key = matched_file
                elif norm_target.split(".")[0].lower() in dep_key_by_name:
                    tgt_key = dep_key_by_name[norm_target.split(".")[0].lower()]
                else:
                    # Record as external/module node without inventing internal link
                    mod_key = f"mod:{rel.target_name}"
                    if add_node(
                        GraphNodeData(
                            node_key=mod_key,
                            node_type="module",
                            label=rel.target_name,
                            qualified_name=rel.target_name,
                        )
                    ):
                        tgt_key = mod_key
                        confidence = "unresolved"
            elif rel.relationship_type == "EXPOSES":
                tgt_key = next(
                    (
                        k
                        for q, k in symbol_key_by_qname.items()
                        if q.endswith(f"::endpoint::{rel.target_name}")
                        or q.endswith(f"::route::{rel.target_name}")
                    ),
                    None,
                )
            elif rel.relationship_type == "RELATES_TO":
                tgt_key = (
                    table_to_model_key.get(rel.target_name)
                    or symbol_key_by_name.get(rel.target_name)
                )
            else:
                # CALLS, INHERITS, USES
                tgt_key = symbol_key_by_name.get(rel.target_name)

            if tgt_key and tgt_key != src_key:
                add_edge(
                    GraphEdgeData(
                        source_node_key=src_key,
                        target_node_key=tgt_key,
                        relationship_type=rel.relationship_type,
                        source_file=rel.source_file,
                        line_number=rel.line_number,
                        detection_method=rel.detection_method,
                        confidence=confidence,
                        evidence=rel.evidence,
                    )
                )

    return BuiltGraphResult(
        nodes=list(node_map.values()),
        edges=list(edge_map.values()),
        is_partial=is_partial,
    )
