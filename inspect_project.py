#!/usr/bin/env python3
"""
Project inspection and wiring verification utility for PlaidBridge.

Usage:
    python inspect_project.py
    python inspect_project.py --root .
    python inspect_project.py --templates app/templates
    python inspect_project.py --json project_inspection.json
    python inspect_project.py --verify
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

TEMPLATE_EXTENSIONS = {
    ".html",
    ".jinja",
    ".jinja2",
    ".j2",
    ".xml",
    ".txt",
    ".md",
    ".svg",
}

ROUTE_DECORATORS = {
    "route",
    "get",
    "post",
    "put",
    "patch",
    "delete",
    "options",
    "head",
}

CONFIG_NAMES = {
    "Config",
    "TestingConfig",
    "TestConfig",
    "DevelopmentConfig",
    "ProductionConfig",
    "BaseConfig",
    "Development",
    "Testing",
    "Production",
}

EXPECTED_BLUEPRINT_RULE_COUNTS: dict[str, int] = {
    "admin": 51,
    "admin_api": 8,
    "admin_ui": 51,
    "api": 20,
    "api_v1": 16,
    "auth": 22,
    "banking": 19,
    "cfpb": 2,
    "cockpit_bp": 1,
    "compat": 4,
    "debug": 5,
    "diagnostics": 6,
    "drilldown": 1,
    "email": 2,
    "fintech_bp": 24,
    "flasgger": 5,
    "grants": 2,
    "introspection": 3,
    "lender": 3,
    "lender_risk_tile_bp": 4,
    "letters": 2,
    "liquidity_bp": 1,
    "main": 14,
    "oauth": 5,
    "plaid": 3,
    "polsia": 1,
    "probe_bp": 1,
    "pulse": 4,
    "registry_api": 1,
    "registry_ui": 1,
    "repair": 3,
    "root": 7,
    "sub_ui": 15,
    "subscriber": 8,
    "todo": 5,
    "tracer": 1,
    "treasury_bp": 2,
    "webhooks": 4,
}

EXPECTED_TOTAL_URL_RULES = 327

EXPECTED_UNWIRED_OR_SHADOWED_ROUTE_FILES: set[str] = {
    "app/routes/cockpit/transfers.py",
    "app/api/disputes.py",
    "app/debug/debug_login.py",
    "app/routes/api/token.py",
    "app/cockpit/api/login_trace.py",
}

EXPECTED_ORPHAN_GRANT_TEMPLATES: set[str] = {
    "admin/grant_decisions.html",
    "admin/grants_heatmap.html",
}

EXPECTED_MIRRORED_COCKPIT_BASENAMES: set[str] = {
    "borrower_card_grid.html",
    "card_audit.html",
    "card_vault.html",
    "card_vault_export.html",
    "underwriter_intake.html",
    "vault_intake.html",
    "vault_metrics.html",
    "ignite_dashboard.html",
}

EXPECTED_ORPHAN_ANOMALY_FLOW_TEMPLATES: set[str] = {
    "admin/dashboard_anomalies.html",
}

EXPECTED_ORPHAN_ADMIN_VIEW_TEMPLATES: set[str] = {
    "admin/cockpit_identity_sources.html",
    "admin/cockpit_intake_freshness.html",
    "admin/cockpit_oauth_audit.html",
    "admin/cockpit_route_registry.html",
    "admin/oauth_sync_tile.html",
    "admin/freeze_log.html",
    "admin/link_account.html",
    "admin/bundle_preview.html",
    "admin/model_summary.html",
    "admin/pulse_tile.html",
}

EXPECTED_ORPHAN_SUBSCRIBER_TEMPLATES: set[str] = {
    "account_txns.html",
    "sub/gemini_insights_dashboard.html",
}

EXPECTED_NON_HTML_TEMPLATE_ARTIFACTS: set[str] = {
    "app/templates/foo/bar.html",
    "app/templates/admin/system",
    "app/templates/identity_theft.txt",
    "app/templates/letters/purchase_agreement.md",
}

EXPECTED_GRANT_ENGINES: set[str] = {
    "budget_defense_engine.py",
    "compliance_engine.py",
    "eligibility_engine.py",
    "evaluation_engine.py",
    "evidence_engine.py",
    "funder_alignment_engine.py",
    "grant_intelligence.py",
    "program_design_engine.py",
    "readiness_engine.py",
    "red_team_engine.py",
    "trust_engine.py",
}


@dataclass
class FunctionInfo:
    name: str
    line: int
    end_line: int | None
    is_async: bool
    decorators: list[str] = field(default_factory=list)
    arguments: list[str] = field(default_factory=list)
    returns: str | None = None


@dataclass
class ClassInfo:
    name: str
    line: int
    end_line: int | None
    bases: list[str] = field(default_factory=list)
    decorators: list[str] = field(default_factory=list)
    methods: list[str] = field(default_factory=list)
    config_keys: list[str] = field(default_factory=list)


@dataclass
class RouteInfo:
    file: str
    line: int
    function: str
    decorator: str
    expression: str
    rule_path: str | None = None
    methods: list[str] = field(default_factory=list)


@dataclass
class PythonFileInfo:
    file: str
    imports: list[str] = field(default_factory=list)
    functions: list[FunctionInfo] = field(default_factory=list)
    classes: list[ClassInfo] = field(default_factory=list)
    routes: list[RouteInfo] = field(default_factory=list)
    config_keys: list[str] = field(default_factory=list)
    rendered_templates: list[str] = field(default_factory=list)
    url_for_endpoints: list[str] = field(default_factory=list)
    blueprint_names: list[str] = field(default_factory=list)
    registered_blueprints: list[str] = field(default_factory=list)
    syntax_error: str | None = None


@dataclass
class TemplateInfo:
    file: str
    extends: list[str] = field(default_factory=list)
    includes: list[str] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)
    macros: list[str] = field(default_factory=list)
    referenced_templates: list[str] = field(default_factory=list)


def node_text(node: ast.AST) -> str:
    """Return readable source-like text for an AST node."""
    try:
        return ast.unparse(node)
    except Exception:
        return type(node).__name__


def decorator_name(node: ast.AST) -> str:
    if isinstance(node, ast.Call):
        return decorator_name(node.func)

    if isinstance(node, ast.Attribute):
        return node.attr

    if isinstance(node, ast.Name):
        return node.id

    return node_text(node)


def get_decorators(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    return [node_text(item) for item in node.decorator_list]


def get_arguments(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    args = []

    positional = [*node.args.posonlyargs, *node.args.args]
    args.extend(arg.arg for arg in positional)

    if node.args.vararg:
        args.append(f"*{node.args.vararg.arg}")

    args.extend(arg.arg for arg in node.args.kwonlyargs)

    if node.args.kwarg:
        args.append(f"**{node.args.kwarg.arg}")

    return args


def extract_string_value(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value

    return None


def extract_route_decorator_details(
    decorator: ast.AST,
    short_name: str,
) -> tuple[str | None, list[str]]:
    """Extract rule path and HTTP methods from route decorator calls."""
    if not isinstance(decorator, ast.Call):
        return None, []

    rule_path: str | None = None
    if decorator.args:
        rule_path = extract_string_value(decorator.args[0])

    methods: list[str] = []
    if short_name in {
        "get",
        "post",
        "put",
        "patch",
        "delete",
        "options",
        "head",
    }:
        methods = [short_name.upper()]

    for kw in decorator.keywords:
        if kw.arg == "rule" and rule_path is None:
            rule_path = extract_string_value(kw.value)
        elif kw.arg == "methods" and isinstance(
            kw.value, (ast.List, ast.Tuple, ast.Set)
        ):
            extracted = [
                val.upper()
                for elt in kw.value.elts
                if (val := extract_string_value(elt)) is not None
            ]
            if extracted:
                methods = extracted

    return rule_path, methods


def call_target_name(node: ast.Call) -> str:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return ""


def inspect_python_file(path: Path, project_root: Path) -> PythonFileInfo:
    relative_path = path.relative_to(project_root).as_posix()
    result = PythonFileInfo(file=relative_path)

    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
    except SyntaxError as exc:
        result.syntax_error = (
            f"{exc.msg} at line {exc.lineno}, column {exc.offset}"
        )
        return result
    except UnicodeDecodeError as exc:
        result.syntax_error = f"Unable to decode file as UTF-8: {exc}"
        return result

    rendered_templates: list[str] = []
    url_for_endpoints: list[str] = []
    blueprint_names: list[str] = []
    registered_blueprints: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            result.imports.extend(alias.name for alias in node.names)

        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            result.imports.append(module)

        elif isinstance(node, ast.Call):
            callee = call_target_name(node)

            if callee == "render_template" and node.args:
                tpl = extract_string_value(node.args[0])
                if tpl:
                    rendered_templates.append(tpl)

            elif callee == "url_for" and node.args:
                ep = extract_string_value(node.args[0])
                if ep:
                    url_for_endpoints.append(ep)

            elif callee == "Blueprint" and node.args:
                bp_name = extract_string_value(node.args[0])
                if bp_name:
                    blueprint_names.append(bp_name)

            elif callee == "register_blueprint" and node.args:
                registered_blueprints.append(node_text(node.args[0]))

        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            decorators = get_decorators(node)

            function_info = FunctionInfo(
                name=node.name,
                line=node.lineno,
                end_line=getattr(node, "end_lineno", None),
                is_async=isinstance(node, ast.AsyncFunctionDef),
                decorators=decorators,
                arguments=get_arguments(node),
                returns=node_text(node.returns) if node.returns else None,
            )
            result.functions.append(function_info)

            for decorator in node.decorator_list:
                decorator_short_name = decorator_name(decorator)

                if decorator_short_name in ROUTE_DECORATORS:
                    rule_path, methods = extract_route_decorator_details(
                        decorator,
                        decorator_short_name,
                    )
                    result.routes.append(
                        RouteInfo(
                            file=relative_path,
                            line=node.lineno,
                            function=node.name,
                            decorator=decorator_short_name,
                            expression=node_text(decorator),
                            rule_path=rule_path,
                            methods=methods,
                        )
                    )

        elif isinstance(node, ast.ClassDef):
            class_info = ClassInfo(
                name=node.name,
                line=node.lineno,
                end_line=getattr(node, "end_lineno", None),
                bases=[node_text(base) for base in node.bases],
                decorators=[node_text(item) for item in node.decorator_list],
            )

            for child in node.body:
                if isinstance(
                    child,
                    (ast.FunctionDef, ast.AsyncFunctionDef),
                ):
                    class_info.methods.append(child.name)

            result.classes.append(class_info)

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets = node.targets

            for target in targets:
                if isinstance(target, ast.Name):
                    name = target.id

                    if (
                        name.isupper()
                        or name in CONFIG_NAMES
                        or "CONFIG" in name.upper()
                    ):
                        result.config_keys.append(name)

                elif isinstance(target, ast.Subscript):
                    key = extract_subscript_key(target)
                    if key:
                        result.config_keys.append(key)

        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name):
                name = node.target.id
                if name.isupper() or "CONFIG" in name.upper():
                    result.config_keys.append(name)

    result.imports = sorted(set(result.imports))
    result.config_keys = sorted(set(result.config_keys))
    result.rendered_templates = sorted(set(rendered_templates))
    result.url_for_endpoints = sorted(set(url_for_endpoints))
    result.blueprint_names = sorted(set(blueprint_names))
    result.registered_blueprints = sorted(set(registered_blueprints))

    return result


def extract_subscript_key(node: ast.Subscript) -> str | None:
    """Extract config['KEY'] or app.config['KEY']."""
    if not isinstance(node, ast.Subscript):
        return None

    key = extract_string_value(node.slice)
    if key:
        return key

    if isinstance(node.slice, ast.Index):  # Python < 3.9 compatibility
        return extract_string_value(node.slice.value)

    return None


def inspect_template(path: Path, project_root: Path) -> TemplateInfo:
    relative_path = path.relative_to(project_root).as_posix()
    info = TemplateInfo(file=relative_path)

    try:
        content = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return info

    patterns = {
        "extends": r"{%\s*extends\s+[\"']([^\"']+)[\"']\s*%}",
        "includes": r"{%\s*include\s+[\"']([^\"']+)[\"']",
        "imports": r"{%\s*import\s+[\"']([^\"']+)[\"']",
        "macros": r"{%\s*macro\s+([a-zA-Z_][a-zA-Z0-9_]*)",
    }

    info.extends = sorted(set(re.findall(patterns["extends"], content)))
    info.includes = sorted(set(re.findall(patterns["includes"], content)))
    info.imports = sorted(set(re.findall(patterns["imports"], content)))
    info.macros = sorted(set(re.findall(patterns["macros"], content)))

    info.referenced_templates = sorted(
        set(info.extends + info.includes + info.imports)
    )

    return info


def collect_python_files(root: Path) -> list[Path]:
    ignored_parts = {
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        "node_modules",
        ".mypy_cache",
        ".pytest_cache",
    }

    files = []

    for path in root.rglob("*.py"):
        if any(part in ignored_parts for part in path.parts):
            continue
        files.append(path)

    return sorted(files)


def collect_template_files(templates_dir: Path) -> list[Path]:
    if not templates_dir.exists():
        return []

    return sorted(
        path
        for path in templates_dir.rglob("*")
        if path.is_file() and path.suffix.lower() in TEMPLATE_EXTENSIONS
    )


def template_lookup(
    template_files: list[Path],
    templates_dir: Path,
) -> dict[str, Path]:
    lookup: dict[str, Path] = {}

    for path in template_files:
        relative = path.relative_to(templates_dir).as_posix()
        lookup[relative] = path

    return lookup


def resolve_template_reference(
    reference: str,
    source_template: str,
    known_templates: dict[str, Path],
) -> bool:
    """Resolve Jinja references relative to template root or parent dir."""
    reference = reference.strip()

    if reference in known_templates:
        return True

    source_dir = Path(source_template).parent
    candidate = (source_dir / reference).as_posix()

    if candidate in known_templates:
        return True

    normalized = Path(reference).as_posix().lstrip("./")
    return normalized in known_templates


def find_missing_template_references(
    template_infos: list[TemplateInfo],
    known_templates: dict[str, Path],
) -> list[dict[str, str]]:
    missing = []

    for info in template_infos:
        for reference in info.referenced_templates:
            if not resolve_template_reference(
                reference,
                info.file,
                known_templates,
            ):
                missing.append(
                    {
                        "source": info.file,
                        "reference": reference,
                    }
                )

    return missing


def duplicate_template_basenames(
    template_files: list[Path],
    root: Path,
) -> dict[str, list[str]]:
    grouped: defaultdict[str, list[str]] = defaultdict(list)

    for path in template_files:
        grouped[path.name].append(path.relative_to(root).as_posix())

    return {
        name: paths
        for name, paths in sorted(grouped.items())
        if len(paths) > 1
    }


# Schema v2: observations are not deployment or reachability claims.
SCHEMA_VERSION = 2
EXPECTED_GRANT_MODULE_FILENAMES = frozenset(EXPECTED_GRANT_ENGINES) - {
    "inspect_grants.py"
}
GRANT_PATH_PREFIXES = ("/admin/grant", "/admin/grants", "/grants")
SCAN_EXCLUDED = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    ".mypy_cache",
    ".pytest_cache",
}


def audit_files(directory: Path, suffixes: set[str]) -> list[Path]:
    """Inventory regular files without following directory or file symlinks."""

    def raise_walk_error(error):
        raise error

    files = []
    for parent, dirs, names in os.walk(directory, onerror=raise_walk_error):
        base = Path(parent)
        dirs[:] = sorted(
            name
            for name in dirs
            if name not in SCAN_EXCLUDED and not (base / name).is_symlink()
        )
        for name in names:
            path = base / name
            if (
                path.suffix.lower() in suffixes
                and not path.is_symlink()
                and path.is_file()
            ):
                files.append(path)
    return sorted(files)


def static_templates(paths, root, templates_dir, python_info):
    from jinja2 import Environment, TemplateSyntaxError, meta

    env = Environment()
    known = {p.relative_to(templates_dir).as_posix() for p in paths}
    python_literals = {
        ref for info in python_info for ref in info.rendered_templates
    }
    jinja_literals = set()
    errors, dynamic, inventory = [], [], []

    for path in paths:
        name = path.relative_to(templates_dir).as_posix()
        try:
            tree = env.parse(path.read_text(encoding="utf-8"))
            refs = list(meta.find_referenced_templates(tree))
        except (TemplateSyntaxError, UnicodeError, OSError) as exc:
            errors.append(
                {
                    "template": name,
                    "error_type": type(exc).__name__,
                    "line": getattr(exc, "lineno", None),
                }
            )
            continue

        literals = sorted({ref for ref in refs if ref is not None})
        jinja_literals.update(literals)
        if None in refs:
            dynamic.append(name)
        inventory.append(
            {
                "file": path.relative_to(root).as_posix(),
                "loader_name": name,
                "literal_references": literals,
                "has_dynamic_reference": None in refs,
            }
        )

    # A missing literal is a review item, not proof of a broken template:
    # Jinja allows fallback lists and `ignore missing`; custom loaders may
    # also resolve names outside this disk inventory.
    return {
        "inventory": inventory,
        "parse_errors": errors,
        "templates_with_dynamic_jinja_references": dynamic,
        "python_literal_render_references": sorted(python_literals),
        "jinja_literal_references": sorted(jinja_literals),
        "literal_names_not_in_template_inventory": sorted(
            (python_literals | jinja_literals) - known
        ),
        "templates_without_detected_literal_references": sorted(
            known - python_literals - jinja_literals
        ),
    }


def grant_module_inventory(python_files, root):
    directory = root / "app" / "services" / "grants"
    observed = {
        path.name
        for path in python_files
        if path.parent == directory
        and path.name not in {"__init__.py", "schemas.py"}
    }
    return {
        "expected_module_filenames_present": sorted(
            EXPECTED_GRANT_MODULE_FILENAMES & observed
        ),
        "expected_module_filenames_missing": sorted(
            EXPECTED_GRANT_MODULE_FILENAMES - observed
        ),
        "extra_python_module_filenames": sorted(
            observed - EXPECTED_GRANT_MODULE_FILENAMES
        ),
    }


def observe_url_map(flask_app, root):
    from inspect import getsourcefile, unwrap

    rules = []
    clusters = defaultdict(int)
    endpoints = defaultdict(list)
    for rule in flask_app.url_map.iter_rules():
        endpoint = rule.endpoint
        cluster = endpoint.split(".", 1)[0] if "." in endpoint else "root"
        callback = flask_app.view_functions.get(endpoint)
        source = None
        if callback is not None:
            try:
                filename = getsourcefile(unwrap(callback))
                if filename:
                    candidate = Path(filename).resolve()
                    if candidate.is_file():
                        source = candidate.relative_to(root).as_posix()
            except (TypeError, ValueError, OSError, RuntimeError):
                pass

        clusters[cluster] += 1
        row = {
            "endpoint": endpoint,
            "cluster": cluster,
            "rule": rule.rule,
            "methods": sorted(rule.methods or ()),
            "callback_source": source,
        }
        rules.append(row)
        endpoints[endpoint].append(rule.rule)

    rules.sort(
        key=lambda r: (r["cluster"], r["endpoint"], r["rule"], r["methods"])
    )

    def grant_path(path):
        return any(
            path == prefix or path.startswith(prefix + "/")
            for prefix in GRANT_PATH_PREFIXES
        )

    repeated_prefixes = set()
    for row in rules:
        parts = row["rule"].strip("/").split("/")
        if len(parts) > 1 and parts[0] == parts[1]:
            repeated_prefixes.add(row["rule"])

    return {
        "status": "observed",
        "scope": "locally_constructed_app_url_map",
        "total_rules": len(rules),
        "registered_blueprints": sorted(flask_app.blueprints),
        "cluster_rule_counts": dict(sorted(clusters.items())),
        "rules": rules,
        "multi_rule_endpoints": {
            endpoint: sorted(paths)
            for endpoint, paths in sorted(endpoints.items())
            if len(paths) > 1
        },
        "repeated_leading_segment_rules": sorted(repeated_prefixes),
        "rules_matching_grant_path_prefixes": sorted(
            {row["rule"] for row in rules if grant_path(row["rule"])}
        ),
    }


def routing_observation(root, factory=None):
    if factory is None:
        return {"status": "not_requested", "total_rules": None}
    try:
        flask_app = factory()
    except Exception as exc:
        # Exception text can include credentials or connection strings.
        return {
            "status": "app_creation_failed",
            "total_rules": None,
            "error_type": type(exc).__name__,
        }
    try:
        return observe_url_map(flask_app, root)
    except Exception as exc:
        return {
            "status": "introspection_failed",
            "total_rules": None,
            "error_type": type(exc).__name__,
        }


def local_app_factory(root):
    from importlib.util import find_spec

    sys.path.insert(0, str(root))
    try:
        spec = find_spec("app")
        expected = (root / "app" / "__init__.py").resolve()
        if (
            spec is None
            or not spec.origin
            or Path(spec.origin).resolve() != expected
        ):
            raise ImportError(
                "app package does not resolve inside the inspected root"
            )
        from app import create_app

        return create_app()
    finally:
        sys.path.pop(0)


def build_report(
    root: Path,
    templates_dir: Path,
    *,
    app_factory=None,
    check_routing_baseline: bool = False,
) -> dict[str, Any]:
    root, templates_dir = root.resolve(), templates_dir.resolve()
    if not root.is_dir() or not templates_dir.is_dir():
        raise ValueError("Project root and template directory must both exist")
    if not templates_dir.is_relative_to(root):
        raise ValueError("Template directory must be inside the project root")

    python_files = audit_files(root, {".py"})
    template_files = audit_files(templates_dir, TEMPLATE_EXTENSIONS)
    python_info = [inspect_python_file(path, root) for path in python_files]
    templates = static_templates(
        template_files, root, templates_dir, python_info
    )
    routing = routing_observation(root, app_factory)
    grants = grant_module_inventory(python_files, root)

    functions = [
        {"file": info.file, **asdict(fn)}
        for info in python_info
        for fn in info.functions
    ]
    classes = [
        {"file": info.file, **asdict(cls)}
        for info in python_info
        for cls in info.classes
    ]
    routes = [asdict(route) for info in python_info for route in info.routes]
    parse_errors = [
        {"file": info.file, "error": info.syntax_error}
        for info in python_info
        if info.syntax_error
    ]
    keys = sorted({key for info in python_info for key in info.config_keys})
    basename_groups = duplicate_template_basenames(template_files, root)

    candidate_dirs = (
        "app/blueprints/",
        "app/routes/",
        "app/views/",
        "app/webhooks/",
        "app/cockpit/",
        "app/api/",
        "app/debug/",
        "app/tiles/",
    )
    candidate_files = {
        info.file
        for info in python_info
        if info.file.startswith(candidate_dirs)
    }
    unmatched = matched = None
    if routing["status"] == "observed":
        matches = {row["callback_source"] for row in routing["rules"]} - {None}
        matched = sorted(matches)
        unmatched = sorted(candidate_files - matches)

    checks = []

    def record(name, passed, detail=None):
        checks.append(
            {
                "check": name,
                "status": (
                    "not_evaluated"
                    if passed is None
                    else ("pass" if passed else "fail")
                ),
                "passed": passed,
                "detail": detail,
            }
        )

    record("python_ast_parse_completed_without_errors", not parse_errors)
    record(
        "jinja_parse_completed_without_errors", not templates["parse_errors"]
    )
    record(
        "expected_grant_module_filenames_present",
        not grants["expected_module_filenames_missing"],
        grants["expected_module_filenames_missing"],
    )
    record(
        "local_url_map_observed",
        None if app_factory is None else routing["status"] == "observed",
        routing["status"],
    )

    if check_routing_baseline:
        observed = routing["status"] == "observed"
        record(
            "recorded_total_rule_count",
            (
                routing["total_rules"] == EXPECTED_TOTAL_URL_RULES
                if observed
                else None
            ),
        )
        record(
            "recorded_cluster_rule_counts",
            (
                routing["cluster_rule_counts"]
                == EXPECTED_BLUEPRINT_RULE_COUNTS
                if observed
                else None
            ),
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "project_root": str(root),
        "templates_directory": str(templates_dir),
        "scan_scope": (
            "disk_regular_files_including_untracked_"
            "excluding_cache_directories"
        ),
        "summary": {
            "python_files": len(python_files),
            "template_files": len(template_files),
            "functions": len(functions),
            "classes": len(classes),
            "static_route_decorator_matches": len(routes),
            "local_url_rules": routing["total_rules"],
            "same_template_basename_groups": len(basename_groups),
            "templates_without_detected_literal_references": len(
                templates["templates_without_detected_literal_references"]
            ),
        },
        "python_files": [asdict(info) for info in python_info],
        "functions": functions,
        "classes": classes,
        "routes": routes,
        "config_keys": keys,
        "python_parse_errors": parse_errors,
        "templates": templates,
        "duplicate_template_basenames": basename_groups,
        "local_flask": routing,
        "wiring_audit": {
            "registered_callback_source_files": matched,
            "candidate_files_not_matched_to_callback_sources": unmatched,
            "grant_modules": grants,
        },
        "verification_checks": checks,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Inspect project files and optionally a local Flask URL map."
        )
    )
    parser.add_argument("--root", default=".")
    parser.add_argument(
        "--templates", help="Template directory relative to --root"
    )
    parser.add_argument("--json", metavar="FILE")
    parser.add_argument(
        "--verify", action="store_true", help="Exit 1 on a failed check"
    )
    parser.add_argument(
        "--local-flask",
        action="store_true",
        help="Start the app only in an authorized, isolated environment",
    )
    parser.add_argument(
        "--check-routing-baseline",
        action="store_true",
        help="Compare local route counts to the recorded baseline",
    )
    args = parser.parse_args()
    if args.check_routing_baseline and not args.local_flask:
        parser.error("--check-routing-baseline requires --local-flask")

    root = Path(args.root).resolve()
    templates = root / (
        args.templates
        or (
            "app/templates"
            if (root / "app/templates").is_dir()
            else "templates"
        )
    )
    try:
        report = build_report(
            root,
            templates,
            app_factory=(
                (lambda: local_app_factory(root)) if args.local_flask else None
            ),
            check_routing_baseline=args.check_routing_baseline,
        )
        if args.json:
            Path(args.json).write_text(
                json.dumps(report, indent=2) + "\n", encoding="utf-8"
            )
    except (ValueError, OSError, ImportError) as exc:
        print(
            f"Inspection could not complete: {type(exc).__name__}",
            file=sys.stderr,
        )
        return 2

    print("PROJECT INSPECTION — SCHEMA 2")
    print(f"Local Flask: {report['local_flask']['status']}")
    if not args.verify:
        for key, value in report["summary"].items():
            print(f"{key}: {'not evaluated' if value is None else value}")
    for check in report["verification_checks"]:
        print(
            f"[{check['status'].upper()}] {check['check']}: {check['detail']}"
        )
    return int(
        args.verify
        and any(c["status"] == "fail" for c in report["verification_checks"])
    )


if __name__ == "__main__":
    raise SystemExit(main())
