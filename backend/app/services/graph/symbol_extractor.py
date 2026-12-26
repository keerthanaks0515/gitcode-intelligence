"""Language-aware static symbol, route, model, and call extractor (Python AST + JS/TS parser).

Never executes untrusted repository code. Unsupported syntax is handled gracefully
without crashing repository analysis.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field

SUPPORTED_GRAPH_EXTENSIONS: dict[str, str] = {
    ".py": "Python",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
}

_FASTAPI_METHODS = frozenset({"get", "post", "put", "delete", "patch", "options", "head", "api_route"})

_JS_IMPORT_RE = re.compile(
    r"""^\s*import\s+(?:(?P<default>[A-Za-z_$][A-Za-z0-9_$]*)\s*,?\s*)?(?:\{(?P<named>[^}]*)\}\s*)?(?:\*\s+as\s+(?P<ns>[A-Za-z_$][A-Za-z0-9_$]*)\s*)?(?:from\s+)?['"](?P<source>[^'"]+)['"]""",
    re.MULTILINE,
)
_JS_REQUIRE_RE = re.compile(
    r"""(?:const|let|var)\s+(?:[A-Za-z_$][A-Za-z0-9_$]*|\{[^}]*\})\s*=\s*require\(\s*['"](?P<source>[^'"]+)['"]\s*\)"""
)
_JS_EXPORT_RE = re.compile(
    r"""^\s*export\s+(?:default\s+)?(?:async\s+)?(?:function|class|const|let|var|interface|type)\s+([A-Za-z_$][A-Za-z0-9_$]*)""",
    re.MULTILINE,
)
_JS_CLASS_RE = re.compile(
    r"""^\s*(?:export\s+)?(?:default\s+)?class\s+([A-Za-z_$][A-Za-z0-9_$]*)(?:\s+extends\s+([A-Za-z_$][A-Za-z0-9_$.]*))?""",
    re.MULTILINE,
)
_JS_FUNC_RE = re.compile(
    r"""^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*\(""",
    re.MULTILINE,
)
_JS_ARROW_FUNC_RE = re.compile(
    r"""^\s*(?:export\s+)?const\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][A-Za-z0-9_$]*)\s*=>""",
    re.MULTILINE,
)
_EXPRESS_ROUTE_RE = re.compile(
    r"""\b(?:app|router)\.(get|post|put|delete|patch|use)\(\s*['"]([^'"]+)['"](?:\s*,\s*([A-Za-z_$][A-Za-z0-9_$]*))?""",
    re.MULTILINE,
)
_JS_CALL_RE = re.compile(r"""\b([A-Za-z_$][A-Za-z0-9_$]*)\s*\(""")
_JS_KEYWORDS = frozenset(
    {
        "if",
        "for",
        "while",
        "switch",
        "catch",
        "return",
        "function",
        "class",
        "new",
        "typeof",
        "super",
        "import",
        "require",
        "console",
        "await",
    }
)


@dataclass(frozen=True)
class ExtractedSymbol:
    """Single extracted symbol or code entity with exact source location."""

    file_path: str
    name: str
    qualified_name: str
    symbol_type: str  # class | function | method | import | export | api_endpoint | database_model | call
    language: str
    line_start: int
    line_end: int
    parent_symbol: str | None = None
    metadata: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ExtractedRelation:
    """Extracted raw relationship with detection metadata before graph resolution."""

    source_qualified_name: str
    source_type: str
    target_name: str
    relationship_type: str  # IMPORTS | CALLS | INHERITS | EXPOSES | USES | RELATES_TO
    source_file: str
    line_number: int | None
    detection_method: str
    confidence: str  # detected | inferred | unresolved
    evidence: str


@dataclass(frozen=True)
class FileExtractionResult:
    """All symbols and candidate relationships extracted from a single file."""

    file_path: str
    language: str
    symbols: list[ExtractedSymbol] = field(default_factory=list)
    relations: list[ExtractedRelation] = field(default_factory=list)
    parse_error: str | None = None


def _module_name_from_path(file_path: str) -> str:
    clean = file_path.strip().lstrip("/").replace("\\", "/")
    if "." in clean.rsplit("/", 1)[-1]:
        clean = clean.rsplit(".", 1)[0]
    return clean.replace("/", ".")


def _is_sqlalchemy_model(node: ast.ClassDef) -> bool:
    for base in node.bases:
        base_name = ast.unparse(base) if hasattr(ast, "unparse") else ""
        if base_name in {"Base", "DeclarativeBase", "db.Model", "Model"} or base_name.endswith(".Model"):
            return True
    for stmt in node.body:
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name) and target.id == "__tablename__":
                    return True
    return False


def _extract_python_relationships_in_model(
    node: ast.ClassDef,
    file_path: str,
    model_qname: str,
) -> list[ExtractedRelation]:
    rels: list[ExtractedRelation] = []
    for stmt in node.body:
        # Check ForeignKey(...) inside mapped_column or Column
        if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            value = stmt.value
            if value is None:
                continue
            for sub in ast.walk(value):
                if isinstance(sub, ast.Call):
                    func_name = (
                        sub.func.id
                        if isinstance(sub.func, ast.Name)
                        else (sub.func.attr if isinstance(sub.func, ast.Attribute) else "")
                    )
                    if func_name == "ForeignKey" and sub.args:
                        arg0 = sub.args[0]
                        if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                            target_table = arg0.value.split(".", 1)[0]
                            rels.append(
                                ExtractedRelation(
                                    source_qualified_name=model_qname,
                                    source_type="database_model",
                                    target_name=target_table,
                                    relationship_type="RELATES_TO",
                                    source_file=file_path,
                                    line_number=getattr(stmt, "lineno", node.lineno),
                                    detection_method="sqlalchemy_foreign_key",
                                    confidence="detected",
                                    evidence=f"ForeignKey('{arg0.value}') in model {node.name}",
                                )
                            )
                    elif func_name == "relationship":
                        # Check Mapped[list[Target]] annotation or first string argument
                        target_model: str | None = None
                        if sub.args and isinstance(sub.args[0], ast.Constant) and isinstance(sub.args[0].value, str):
                            target_model = sub.args[0].value
                        if target_model:
                            rels.append(
                                ExtractedRelation(
                                    source_qualified_name=model_qname,
                                    source_type="database_model",
                                    target_name=target_model,
                                    relationship_type="RELATES_TO",
                                    source_file=file_path,
                                    line_number=getattr(stmt, "lineno", node.lineno),
                                    detection_method="sqlalchemy_relationship",
                                    confidence="detected",
                                    evidence=f"relationship('{target_model}') in model {node.name}",
                                )
                            )
    return rels


def _extract_route_decorator(
    decorator: ast.expr,
) -> tuple[str, str, str] | None:
    """Detect FastAPI/Flask route decorators and return (framework, http_method, path)."""
    if not isinstance(decorator, ast.Call):
        return None
    if not isinstance(decorator.func, ast.Attribute):
        return None
    attr = decorator.func.attr.lower()
    if attr in _FASTAPI_METHODS and decorator.args:
        arg0 = decorator.args[0]
        if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
            return ("fastapi", attr.upper() if attr != "api_route" else "ANY", arg0.value)
    if attr == "route" and decorator.args:
        arg0 = decorator.args[0]
        if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
            return ("flask", "ROUTE", arg0.value)
    return None


def _extract_django_routes(
    tree: ast.Module,
    file_path: str,
    mod_name: str,
) -> tuple[list[ExtractedSymbol], list[ExtractedRelation]]:
    symbols: list[ExtractedSymbol] = []
    relations: list[ExtractedRelation] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn = node.func.id if isinstance(node.func, ast.Name) else ""
            if fn in {"path", "re_path"} and len(node.args) >= 2:
                route_arg = node.args[0]
                view_arg = node.args[1]
                if isinstance(route_arg, ast.Constant) and isinstance(route_arg.value, str):
                    view_name = ast.unparse(view_arg) if hasattr(ast, "unparse") else ""
                    if view_name:
                        route_label = f"ROUTE /{route_arg.value.lstrip('/')}"
                        qname = f"{mod_name}::route::{route_label}"
                        symbols.append(
                            ExtractedSymbol(
                                file_path=file_path,
                                name=route_label,
                                qualified_name=qname,
                                symbol_type="api_endpoint",
                                language="Python",
                                line_start=node.lineno,
                                line_end=getattr(node, "end_lineno", node.lineno) or node.lineno,
                                metadata={"framework": "django", "path": route_arg.value},
                            )
                        )
                        relations.append(
                            ExtractedRelation(
                                source_qualified_name=qname,
                                source_type="api_endpoint",
                                target_name=view_name.split(".")[-1],
                                relationship_type="USES",
                                source_file=file_path,
                                line_number=node.lineno,
                                detection_method="django_urlpatterns",
                                confidence="inferred",
                                evidence=f"{fn}('{route_arg.value}', {view_name})",
                            )
                        )
    return symbols, relations


def _extract_calls_in_node(
    node: ast.AST,
    caller_qname: str,
    caller_type: str,
    file_path: str,
    local_defined_names: set[str],
    imported_names: set[str],
) -> list[ExtractedRelation]:
    rels: list[ExtractedRelation] = []
    seen_targets: set[str] = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call):
            target: str | None = None
            if isinstance(sub.func, ast.Name):
                target = sub.func.id
            elif isinstance(sub.func, ast.Attribute):
                target = sub.func.attr
            if not target or target in seen_targets or target == caller_qname.split(".")[-1]:
                continue
            # Only emit high-signal CALLS for locally defined or explicitly imported symbols
            if target in local_defined_names or target in imported_names:
                seen_targets.add(target)
                confidence = "detected" if target in local_defined_names else "inferred"
                rels.append(
                    ExtractedRelation(
                        source_qualified_name=caller_qname,
                        source_type=caller_type,
                        target_name=target,
                        relationship_type="CALLS",
                        source_file=file_path,
                        line_number=getattr(sub, "lineno", None),
                        detection_method="python_ast_call",
                        confidence=confidence,
                        evidence=f"Call to '{target}()' inside {caller_qname}",
                    )
                )
    return rels


def extract_python_symbols(file_path: str, content: str) -> FileExtractionResult:
    """Extract classes, models, functions, methods, imports, routes, inheritance, and calls."""
    try:
        tree = ast.parse(content, filename=file_path)
    except SyntaxError as exc:
        return FileExtractionResult(
            file_path=file_path,
            language="Python",
            parse_error=f"SyntaxError at line {exc.lineno}",
        )

    mod_name = _module_name_from_path(file_path)
    symbols: list[ExtractedSymbol] = []
    relations: list[ExtractedRelation] = []
    imported_names: set[str] = set()
    local_defined_names: set[str] = set()

    # Pass 1: Collect imports and locally defined names
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported_names.add(alias.asname or alias.name.split(".")[0])
                symbols.append(
                    ExtractedSymbol(
                        file_path=file_path,
                        name=alias.name,
                        qualified_name=f"{mod_name}::import::{alias.name}",
                        symbol_type="import",
                        language="Python",
                        line_start=node.lineno,
                        line_end=getattr(node, "end_lineno", node.lineno) or node.lineno,
                    )
                )
                relations.append(
                    ExtractedRelation(
                        source_qualified_name=file_path,
                        source_type="file",
                        target_name=alias.name,
                        relationship_type="IMPORTS",
                        source_file=file_path,
                        line_number=node.lineno,
                        detection_method="python_ast_import",
                        confidence="detected",
                        evidence=f"import {alias.name}",
                    )
                )
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            full_target = ("." * node.level) + mod if node.level else mod
            if full_target:
                relations.append(
                    ExtractedRelation(
                        source_qualified_name=file_path,
                        source_type="file",
                        target_name=full_target,
                        relationship_type="IMPORTS",
                        source_file=file_path,
                        line_number=node.lineno,
                        detection_method="python_ast_import_from",
                        confidence="detected",
                        evidence=f"from {full_target} import {', '.join(a.name for a in node.names[:5])}",
                    )
                )
            for alias in node.names:
                imported_names.add(alias.asname or alias.name)
                symbols.append(
                    ExtractedSymbol(
                        file_path=file_path,
                        name=f"{full_target}.{alias.name}" if full_target else alias.name,
                        qualified_name=f"{mod_name}::import::{full_target}.{alias.name}",
                        symbol_type="import",
                        language="Python",
                        line_start=node.lineno,
                        line_end=getattr(node, "end_lineno", node.lineno) or node.lineno,
                    )
                )

    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            local_defined_names.add(node.name)

    # Pass 2: Extract classes, models, methods, functions, inheritance, routes, and calls
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            is_model = _is_sqlalchemy_model(node)
            sym_type = "database_model" if is_model else "class"
            class_qname = f"{mod_name}.{node.name}"
            end_line = getattr(node, "end_lineno", node.lineno) or node.lineno
            meta: dict = {}
            if is_model:
                for stmt in node.body:
                    if (
                        isinstance(stmt, ast.Assign)
                        and any(isinstance(t, ast.Name) and t.id == "__tablename__" for t in stmt.targets)
                        and isinstance(stmt.value, ast.Constant)
                    ):
                        meta["tablename"] = str(stmt.value.value)

            symbols.append(
                ExtractedSymbol(
                    file_path=file_path,
                    name=node.name,
                    qualified_name=class_qname,
                    symbol_type=sym_type,
                    language="Python",
                    line_start=node.lineno,
                    line_end=end_line,
                    metadata=meta,
                )
            )

            for base in node.bases:
                base_name = ast.unparse(base) if hasattr(ast, "unparse") else ""
                if base_name:
                    relations.append(
                        ExtractedRelation(
                            source_qualified_name=class_qname,
                            source_type=sym_type,
                            target_name=base_name.split("[", 1)[0].split(".")[-1],
                            relationship_type="INHERITS",
                            source_file=file_path,
                            line_number=node.lineno,
                            detection_method="python_ast_class_bases",
                            confidence="detected",
                            evidence=f"class {node.name}({base_name})",
                        )
                    )

            if is_model:
                relations.extend(
                    _extract_python_relationships_in_model(node, file_path, class_qname)
                )

            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    method_qname = f"{class_qname}.{item.name}"
                    m_end = getattr(item, "end_lineno", item.lineno) or item.lineno
                    symbols.append(
                        ExtractedSymbol(
                            file_path=file_path,
                            name=item.name,
                            qualified_name=method_qname,
                            symbol_type="method",
                            language="Python",
                            line_start=item.lineno,
                            line_end=m_end,
                            parent_symbol=node.name,
                        )
                    )
                    relations.extend(
                        _extract_calls_in_node(
                            item,
                            method_qname,
                            "method",
                            file_path,
                            local_defined_names,
                            imported_names,
                        )
                    )

        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fn_qname = f"{mod_name}.{node.name}"
            end_line = getattr(node, "end_lineno", node.lineno) or node.lineno
            symbols.append(
                ExtractedSymbol(
                    file_path=file_path,
                    name=node.name,
                    qualified_name=fn_qname,
                    symbol_type="function",
                    language="Python",
                    line_start=node.lineno,
                    line_end=end_line,
                )
            )

            # Check FastAPI / Flask route decorators
            for dec in node.decorator_list:
                route_info = _extract_route_decorator(dec)
                if route_info is not None:
                    framework, method, route_path = route_info
                    route_label = f"{method} {route_path}"
                    route_qname = f"{mod_name}::endpoint::{route_label}"
                    symbols.append(
                        ExtractedSymbol(
                            file_path=file_path,
                            name=route_label,
                            qualified_name=route_qname,
                            symbol_type="api_endpoint",
                            language="Python",
                            line_start=getattr(dec, "lineno", node.lineno),
                            line_end=end_line,
                            metadata={"framework": framework, "method": method, "path": route_path},
                        )
                    )
                    relations.append(
                        ExtractedRelation(
                            source_qualified_name=file_path,
                            source_type="file",
                            target_name=route_label,
                            relationship_type="EXPOSES",
                            source_file=file_path,
                            line_number=getattr(dec, "lineno", node.lineno),
                            detection_method=f"{framework}_route_decorator",
                            confidence="detected",
                            evidence=f"@{method.lower()}('{route_path}') -> {node.name}",
                        )
                    )
                    relations.append(
                        ExtractedRelation(
                            source_qualified_name=route_qname,
                            source_type="api_endpoint",
                            target_name=node.name,
                            relationship_type="USES",
                            source_file=file_path,
                            line_number=node.lineno,
                            detection_method=f"{framework}_route_handler",
                            confidence="detected",
                            evidence=f"Endpoint {route_label} handled by {node.name}",
                        )
                    )

            relations.extend(
                _extract_calls_in_node(
                    node,
                    fn_qname,
                    "function",
                    file_path,
                    local_defined_names,
                    imported_names,
                )
            )

    dj_syms, dj_rels = _extract_django_routes(tree, file_path, mod_name)
    symbols.extend(dj_syms)
    relations.extend(dj_rels)

    return FileExtractionResult(
        file_path=file_path,
        language="Python",
        symbols=symbols,
        relations=relations,
    )


def _line_number_at(content: str, offset: int) -> int:
    return content.count("\n", 0, offset) + 1


def extract_js_ts_symbols(file_path: str, content: str, language: str) -> FileExtractionResult:
    """Extract JS/TS imports, exports, classes, inheritance, functions, Express routes, and calls."""
    mod_name = _module_name_from_path(file_path)
    symbols: list[ExtractedSymbol] = []
    relations: list[ExtractedRelation] = []
    local_names: set[str] = set()

    # Imports (ES import + CommonJS require)
    for match in _JS_IMPORT_RE.finditer(content):
        src = match.group("source")
        line_no = _line_number_at(content, match.start())
        symbols.append(
            ExtractedSymbol(
                file_path=file_path,
                name=src,
                qualified_name=f"{mod_name}::import::{src}",
                symbol_type="import",
                language=language,
                line_start=line_no,
                line_end=line_no,
            )
        )
        relations.append(
            ExtractedRelation(
                source_qualified_name=file_path,
                source_type="file",
                target_name=src,
                relationship_type="IMPORTS",
                source_file=file_path,
                line_number=line_no,
                detection_method="js_ts_es_import",
                confidence="detected",
                evidence=f"import from '{src}'",
            )
        )

    for match in _JS_REQUIRE_RE.finditer(content):
        src = match.group("source")
        line_no = _line_number_at(content, match.start())
        relations.append(
            ExtractedRelation(
                source_qualified_name=file_path,
                source_type="file",
                target_name=src,
                relationship_type="IMPORTS",
                source_file=file_path,
                line_number=line_no,
                detection_method="js_ts_commonjs_require",
                confidence="detected",
                evidence=f"require('{src}')",
            )
        )

    # Exports
    for match in _JS_EXPORT_RE.finditer(content):
        name = match.group(1)
        line_no = _line_number_at(content, match.start())
        symbols.append(
            ExtractedSymbol(
                file_path=file_path,
                name=name,
                qualified_name=f"{mod_name}::export::{name}",
                symbol_type="export",
                language=language,
                line_start=line_no,
                line_end=line_no,
            )
        )

    # Classes and inheritance
    for match in _JS_CLASS_RE.finditer(content):
        cls_name = match.group(1)
        base_name = match.group(2)
        line_no = _line_number_at(content, match.start())
        local_names.add(cls_name)
        cls_qname = f"{mod_name}.{cls_name}"
        symbols.append(
            ExtractedSymbol(
                file_path=file_path,
                name=cls_name,
                qualified_name=cls_qname,
                symbol_type="class",
                language=language,
                line_start=line_no,
                line_end=line_no,
            )
        )
        if base_name:
            relations.append(
                ExtractedRelation(
                    source_qualified_name=cls_qname,
                    source_type="class",
                    target_name=base_name.split(".")[-1],
                    relationship_type="INHERITS",
                    source_file=file_path,
                    line_number=line_no,
                    detection_method="js_ts_class_extends",
                    confidence="detected",
                    evidence=f"class {cls_name} extends {base_name}",
                )
            )

    # Functions (declarations + arrow functions)
    for regex in (_JS_FUNC_RE, _JS_ARROW_FUNC_RE):
        for match in regex.finditer(content):
            fn_name = match.group(1)
            if fn_name in local_names:
                continue
            line_no = _line_number_at(content, match.start())
            local_names.add(fn_name)
            symbols.append(
                ExtractedSymbol(
                    file_path=file_path,
                    name=fn_name,
                    qualified_name=f"{mod_name}.{fn_name}",
                    symbol_type="function",
                    language=language,
                    line_start=line_no,
                    line_end=line_no,
                )
            )

    # Express routes
    for match in _EXPRESS_ROUTE_RE.finditer(content):
        method = match.group(1).upper()
        route_path = match.group(2)
        handler = match.group(3)
        line_no = _line_number_at(content, match.start())
        route_label = f"{method} {route_path}"
        route_qname = f"{mod_name}::endpoint::{route_label}"
        symbols.append(
            ExtractedSymbol(
                file_path=file_path,
                name=route_label,
                qualified_name=route_qname,
                symbol_type="api_endpoint",
                language=language,
                line_start=line_no,
                line_end=line_no,
                metadata={"framework": "express", "method": method, "path": route_path},
            )
        )
        relations.append(
            ExtractedRelation(
                source_qualified_name=file_path,
                source_type="file",
                target_name=route_label,
                relationship_type="EXPOSES",
                source_file=file_path,
                line_number=line_no,
                detection_method="express_route",
                confidence="detected",
                evidence=f"route.{method.lower()}('{route_path}')",
            )
        )
        if handler:
            relations.append(
                ExtractedRelation(
                    source_qualified_name=route_qname,
                    source_type="api_endpoint",
                    target_name=handler,
                    relationship_type="USES",
                    source_file=file_path,
                    line_number=line_no,
                    detection_method="express_route_handler",
                    confidence="inferred",
                    evidence=f"Express handler '{handler}'",
                )
            )

    # Conservative intra-file calls referencing locally declared symbols only
    seen_calls: set[str] = set()
    for match in _JS_CALL_RE.finditer(content):
        callee = match.group(1)
        if callee in _JS_KEYWORDS or callee not in local_names or callee in seen_calls:
            continue
        seen_calls.add(callee)
        line_no = _line_number_at(content, match.start())
        relations.append(
            ExtractedRelation(
                source_qualified_name=file_path,
                source_type="file",
                target_name=callee,
                relationship_type="CALLS",
                source_file=file_path,
                line_number=line_no,
                detection_method="js_ts_static_call",
                confidence="inferred",
                evidence=f"Detected reference to '{callee}()' in {file_path}",
            )
        )

    return FileExtractionResult(
        file_path=file_path,
        language=language,
        symbols=symbols,
        relations=relations,
    )


def extract_file_symbols(file_path: str, content: str) -> FileExtractionResult | None:
    """Dispatch symbol extraction based on file extension."""
    ext = ("." + file_path.rsplit(".", 1)[-1].lower()) if "." in file_path else ""
    language = SUPPORTED_GRAPH_EXTENSIONS.get(ext)
    if not language:
        return None
    if language == "Python":
        return extract_python_symbols(file_path, content)
    return extract_js_ts_symbols(file_path, content, language)
