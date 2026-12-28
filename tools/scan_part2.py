#tools/scan_part2.py

"""tools/scan_part2.py - imported by scan_part1. Static analysis; never imports app modules."""
from __future__ import annotations

import ast, re, subprocess, sys
from collections import Counter, defaultdict
from pathlib import Path

try:
    import yaml
except Exception:  # PyYAML optional
    yaml = None

STDLIB = set(getattr(sys, "stdlib_module_names", set())) | {"csv", "logging", "json", "email", "types", "queue"}


def run(p1, app, args):
    trees = parse_all(p1)
    unregistered(p1, app, trees, args)
    hygiene(p1, app, trees, args)
    tiles(p1, app, args)
    templates(p1, app, trees, args)
    cli(p1, app, trees, args)
    security(p1, trees, args)
    if args.probe and app is not None:
        probe(p1, app, args)


def parse_all(p1):
    h = p1.h
    h("6/7. PARSING ALL PYTHON FILES (AST)")
    trees, bad = {}, []
    for f in p1.py_files(include_tests=True):
        try:
            trees[f] = ast.parse(p1.read(f), filename=str(f))
        except SyntaxError as e:
            bad.append(f"{p1.rel(f)}:{e.lineno} {e.msg}")
    print(f"  parsed {len(trees)} files, {len(bad)} syntax errors")
    for b in bad:
        print(f"  SYNTAX ERROR {b}")
        p1.add("HIGH", "parse", f"Syntax error {b}")
    return trees


def _bp_defs(tree):
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call):
            fn = n.value.func
            nm = getattr(fn, "id", getattr(fn, "attr", ""))
            if nm == "Blueprint" and n.value.args:
                a0 = n.value.args[0]
                bpname = a0.value if isinstance(a0, ast.Constant) else None
                var = n.targets[0].id if isinstance(n.targets[0], ast.Name) else None
                out.append((var, bpname))
    return out


def _route_count(tree):
    c = 0
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for d in n.decorator_list:
                call = d if isinstance(d, ast.Call) else None
                f = call.func if call else d
                if isinstance(f, ast.Attribute) and f.attr in {"route", "get", "post", "put", "patch", "delete"}:
                    c += 1
        if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "add_url_rule":
            c += 1
    return c


def unregistered(p1, app, trees, args):
    p1.h("6. ROUTE CODE THAT IS NOT REGISTERED")
    if app is None:
        print("  app did not boot; skipped")
        return
    view_mods = {getattr(v, "__module__", "") for v in app.view_functions.values()}
    bp_imports = {bp.import_name for bp in app.blueprints.values()}
    names = Counter()
    out = []
    for f, tree in trees.items():
        if "tests" in f.parts:
            continue
        mod = p1.modname(f)
        for var, bpname in _bp_defs(tree):
            if bpname:
                names[bpname] += 1
        rc = _route_count(tree)
        defs = _bp_defs(tree)
        if (rc or defs) and mod not in view_mods and mod not in bp_imports:
            out.append(f"{mod:58} routes={rc} blueprints_defined={[d[0] for d in defs]}")
            p1.add("HIGH" if rc else "MEDIUM", "unregistered", f"{mod} defines {rc} route(s) but is not registered")
    print(f"  modules with route code and no registered view: {len(out)}")
    p1.show(out, True)
    dup = {n: c for n, c in names.items() if c > 1}
    if dup:
        sub = "Blueprint NAME defined more than once (Flask raises or overwrites)"
        print(f"\n--- {sub} ---")
        for n, c in dup.items():
            print(f"  '{n}' x{c}")
            p1.add("HIGH", "unregistered", f"Blueprint name '{n}' defined {c} times")
    Path(p1.REPORTS).mkdir(exist_ok=True)
    (p1.REPORTS / "unregistered_routes.txt").write_text("\n".join(out))


def hygiene(p1, app, trees, args):
    p1.h("7. PACKAGE HYGIENE")
    root = p1.APP_DIR
    sub = lambda t: print(f"\n--- {t} ---")

    sub("Names Python cannot import (dots/hyphens)")
    for p in root.rglob("*"):
        if any(x in p1.SKIP for x in p.parts) or "static" in p.parts or "templates" in p.parts:
            continue
        stem = p.stem if p.is_file() and p.suffix == ".py" else (p.name if p.is_dir() else None)
        if stem and re.search(r"[.\-]", stem):
            print(f"  {p1.rel(p)}")
            p1.add("MEDIUM", "hygiene", f"Unimportable name: {p1.rel(p)}")

    sub("Module/package name clashes (same name as a sibling folder)")
    for d in root.rglob("*"):
        if d.is_dir() and (d.parent / f"{d.name}.py").exists() and not any(x in p1.SKIP for x in d.parts):
            print(f"  {p1.rel(d.parent / (d.name + '.py'))}  vs  {p1.rel(d)}/")
            p1.add("MEDIUM", "hygiene", f"{d.name}.py is shadowed by package {d.name}/", where=p1.rel(d))

    sub("Names that shadow the standard library")
    for p in root.rglob("*"):
        if any(x in p1.SKIP for x in p.parts) or "static" in p.parts or "templates" in p.parts or "tests" in p.parts:
            continue
        nm = p.stem if p.suffix == ".py" else (p.name if p.is_dir() else "")
        if nm in STDLIB and nm != "__init__":
            print(f"  {p1.rel(p)}")
            p1.add("LOW", "hygiene", f"Shadows stdlib '{nm}': {p1.rel(p)}")

    sub("Folders with .py files but no __init__.py")
    for d in sorted({f.parent for f in trees}):
        if not (d / "__init__.py").exists() and d != root:
            print(f"  {p1.rel(d)}")
    sub("Empty folders")
    for d in root.rglob("*"):
        if d.is_dir() and not any(x in p1.SKIP for x in d.parts) and not any(d.iterdir()):
            print(f"  {p1.rel(d)}")

    sub("Python filenames that appear in more than one folder")
    by = defaultdict(list)
    for f in trees:
        if f.name != "__init__.py" and "tests" not in f.parts:
            by[f.name].append(p1.rel(f))
    for n, ps in sorted(by.items()):
        if len(ps) > 1:
            print(f"  {n}: {ps}")

    sub("Modules never imported anywhere (excluding tests, __init__, CLI/scripts)")
    imported = set()
    for tree in trees.values():
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom):
                base = n.module or ""
                imported.add(base)
                for a in n.names:
                    imported.add(f"{base}.{a.name}" if base else a.name)
            elif isinstance(n, ast.Import):
                imported.update(a.name for a in n.names)
    dynamic = any("import_module" in p1.read(f) or "pkgutil" in p1.read(f) for f in trees)
    never = []
    for f in trees:
        if "tests" in f.parts or f.name == "__init__.py" or {"scripts", "cli", "cli_commands"} & set(f.parts):
            continue
        m = p1.modname(f)
        if m not in imported and not any(i.endswith(m.split(".")[-1]) and i.startswith("app") for i in imported):
            never.append(m)
    print(f"  {len(never)} candidates (dynamic imports exist: {dynamic}, so verify before deleting)")
    p1.show(never, args.verbose)
    (p1.REPORTS).mkdir(exist_ok=True)
    (p1.REPORTS / "never_imported.txt").write_text("\n".join(never))


def tiles(p1, app, args):
    p1.h("8. TILES AND MANIFEST")
    mans = list(p1.APP_DIR.rglob("tiles_manifest.yaml"))
    for m in mans:
        print(f"  manifest: {p1.rel(m)}")
        text = p1.read(m)
        if yaml:
            try:
                data = yaml.safe_load(text)
                entries = data.get("tiles", data) if isinstance(data, dict) else data
                n = len(entries) if hasattr(entries, "__len__") else 0
                print(f"  entries: {n}")
                strings = set(re.findall(r"[\w\.]+", text))
                for d in (p1.APP_DIR / "tiles", p1.APP_DIR / "cockpit" / "tiles"):
                    for f in sorted(d.glob("*.py")):
                        if f.name == "__init__.py":
                            continue
                        listed = f.stem in strings or p1.modname(f) in strings
                        print(f"  {'listed ' if listed else 'MISSING'}  {p1.rel(f)}")
                        if not listed:
                            p1.add("LOW", "tiles", f"{p1.rel(f)} not referenced in tiles_manifest.yaml")
            except Exception as e:
                print(f"  could not parse manifest: {e!r}")
        else:
            print("  PyYAML not installed; first 40 lines:")
            p1.show(text.splitlines(), False)
    if not mans:
        print("  no tiles_manifest.yaml found")
    out = subprocess.run(["grep", "-rn", "--include=*.py", "tiles_manifest", str(p1.APP_DIR)],
                         capture_output=True, text=True).stdout.strip().splitlines()
    print(f"\n  code referencing tiles_manifest ({len(out)}):")
    p1.show([p1.rel(l.split(':')[0]) + ":" + l.split(':')[1] for l in out], True)


def templates(p1, app, trees, args):
    p1.h("9. TEMPLATES")
    tdir = p1.APP_DIR / "templates"
    if not tdir.exists():
        print("  no templates dir")
        return
    existing = {str(p.relative_to(tdir)).replace("\\", "/") for p in tdir.rglob("*") if p.is_file()}
    referenced = set()
    for f, tree in trees.items():
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) in {"render_template", "render_template_string"}:
                if n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
                    referenced.add(n.args[0].value)
    jinja_refs = set()
    for t in tdir.rglob("*.html"):
        s = p1.read(t)
        jinja_refs.update(re.findall(r"\{%-?\s*(?:extends|include|import|from)\s+['\"]([^'\"]+)['\"]", s))
    all_refs = referenced | jinja_refs
    missing = sorted(r for r in all_refs if r not in existing and not r.startswith("{"))
    print(f"  templates on disk: {len(existing)}   referenced: {len(all_refs)}")
    print(f"\n--- Referenced but MISSING ({len(missing)}) - runtime TemplateNotFound ---")
    p1.show(missing, True)
    for m in missing:
        p1.add("HIGH", "templates", f"Template referenced but missing: {m}")
    unref = sorted(e for e in existing if e.endswith((".html", ".txt", ".md")) and e not in all_refs)
    print(f"\n--- On disk, never referenced by literal name ({len(unref)}) - dynamic rendering possible ---")
    p1.show(unref, args.verbose)
    (p1.REPORTS / "unreferenced_templates.txt").write_text("\n".join(unref))

    by = defaultdict(list)
    for e in existing:
        by[Path(e).name].append(e)
    dup = {k: v for k, v in by.items() if len(v) > 1}
    print(f"\n--- Same filename in several folders ({len(dup)}) ---")
    p1.show([f"{k}: {v}" for k, v in sorted(dup.items())], args.verbose)

    if app is not None:
        eps = set(app.view_functions)
        bad = []
        for t in tdir.rglob("*.html"):
            for ep in re.findall(r"url_for\(\s*['\"]([\w\.]+)['\"]", p1.read(t)):
                if ep != "static" and ep not in eps:
                    bad.append(f"{p1.rel(t)} -> url_for('{ep}')")
        print(f"\n--- url_for() endpoints that do not exist ({len(bad)}) - BuildError at render time ---")
        p1.show(bad, True)
        for b in bad:
            p1.add("HIGH", "templates", f"Nonexistent endpoint: {b}")


def cli(p1, app, trees, args):
    p1.h("10. CLI COMMANDS")
    if app is None:
        return
    cmds = sorted(app.cli.commands)
    print(f"  registered flask commands: {len(cmds)}")
    p1.show(cmds, True)
    destructive = re.compile(r"(reset|drop|wipe|purge|truncate|delete|reseed|seed_all|seed_everything|create_all)", re.I)
    guard = re.compile(r"(production|ProductionConfig|is_prod|ENV_NAME|FLASK_ENV|current_app\.config\[.?ENV)", re.I)
    sub = "Destructive-looking command files with NO production guard"
    print(f"\n--- {sub} ---")
    for f in trees:
        if {"cli", "cli_commands", "scripts"} & set(f.parts):
            s = p1.read(f)
            if destructive.search(f.name) or re.search(r"drop_all|\.delete\(|TRUNCATE|DROP TABLE", s):
                if not guard.search(s):
                    print(f"  {p1.rel(f)}")
                    p1.add("HIGH", "cli", f"{p1.rel(f)} can modify data but has no production guard")
    print("\n--- Seed files with fallback credentials in os.environ.get(...) ---")
    for f in trees:
        for i, line in enumerate(p1.read(f).splitlines(), 1):
            if re.search(r"environ\.get\(\s*['\"][A-Z_]*(PASSWORD|SECRET|TOKEN|KEY)[A-Z_]*['\"]\s*,\s*['\"][^'\"]+['\"]", line):
                print(f"  {p1.rel(f)}:{i}")
                p1.add("HIGH", "cli", f"Hardcoded fallback secret/password default", where=f"{p1.rel(f)}:{i}")


PATTERNS = [
    ("CRITICAL", "Private key in source", r"-----BEGIN (RSA |EC |OPENSSH |)PRIVATE KEY-----"),
    ("CRITICAL", "AWS access key", r"AKIA[0-9A-Z]{16}"),
    ("HIGH", "Hardcoded credential assignment", r"(?i)\b(password|passwd|secret|api_?key|token)\s*=\s*['\"][^'\"\s]{8,}['\"]"),
    ("HIGH", "eval/exec", r"\b(eval|exec)\s*\("),
    ("HIGH", "shell=True", r"shell\s*=\s*True"),
    ("HIGH", "TLS verification disabled", r"verify\s*=\s*False"),
    ("HIGH", "SQL built with f-string/format", r"(?i)execute\(\s*f['\"].*(select|insert|update|delete)|execute\(.*%s.*%\s*\w"),
    ("MEDIUM", "Unsafe YAML load", r"yaml\.load\((?!.*Loader)"),
    ("MEDIUM", "CSRF exemption", r"csrf\.exempt|@exempt|WTF_CSRF_ENABLED\s*=\s*False"),
    ("MEDIUM", "Wildcard CORS", r"origins\s*=\s*['\"]\*['\"]|CORS\(\s*\w+\s*\)"),
    ("MEDIUM", "Weak hash", r"hashlib\.(md5|sha1)\("),
    ("MEDIUM", "pickle load", r"pickle\.loads?\("),
    ("LOW", "debug=True", r"debug\s*=\s*True"),
    ("LOW", "print of possible secret", r"print\(.*(password|secret|token)"),
]


def security(p1, trees, args):
    p1.h("11. STATIC SECURITY SCAN (values are redacted in output)")
    hits = defaultdict(list)
    for f in trees:
        if "tests" in f.parts:
            continue
        for i, line in enumerate(p1.read(f).splitlines(), 1):
            for sev, label, pat in PATTERNS:
                if re.search(pat, line):
                    red = re.sub(r"""(['"])[^'"\n]{3,}\1""", r"\1***\1", line.strip())[:110]
                    hits[(sev, label)].append(f"{p1.rel(f)}:{i}  {red}")
    for (sev, label), items in sorted(hits.items(), key=lambda x: ["CRITICAL", "HIGH", "MEDIUM", "LOW"].index(x[0][0])):
        print(f"\n--- [{sev}] {label} ({len(items)}) ---")
        p1.show(items, args.verbose, limit=15)
        for it in items:
            p1.add(sev, "security", label, where=it.split("  ")[0])

    print("\n--- Sensitive files in repo ---")
    tracked = subprocess.run(["git", "ls-files"], capture_output=True, text=True, cwd=p1.ROOT).stdout.splitlines()
    for t in tracked:
        if re.search(r"(^|/)\.env($|\.)|\.pem$|\.key$|id_rsa|credentials|secrets?\.(json|ya?ml)$", t) and "example" not in t:
            print(f"  TRACKED BY GIT: {t}")
            p1.add("CRITICAL", "security", f"Sensitive file tracked by git: {t}")
    hist = subprocess.run(["git", "log", "--all", "--oneline", "--diff-filter=D", "--name-only", "--format=",
                           "--", "*.env", "*.pem", "*secret*", "*credential*"],
                          capture_output=True, text=True, cwd=p1.ROOT).stdout.split()
    if hist:
        print("  Deleted-but-still-in-history sensitive-looking files (rotate anything they contained):")
        p1.show(sorted(set(hist)), True)
        for hf in set(hist):
            p1.add("HIGH", "security", f"Sensitive-looking file exists in git history: {hf}")

    sw = p1.APP_DIR / "static" / "sw.js"
    if sw.exists():
        s = p1.read(sw)
        print(f"\n--- Service worker ({p1.rel(sw)}) ---")
        for kw in ("/api", "/auth", "/admin", "/dashboard", "caches.put", "cache.addAll"):
            print(f"  mentions {kw}: {kw in s}")
        if re.search(r"caches\.put|cache\.put", s) and not re.search(r"/api|/auth|/admin", s):
            p1.add("MEDIUM", "security", "sw.js caches responses with no visible exclusion for /api, /auth, /admin")


def probe(p1, app, args):
    p1.h("12. UNAUTHENTICATED GET PROBE (local test client, no network)")
    skip = re.compile(r"(delete|reset|repair|seed|purge|logout|drop|wipe|revoke|webhook|refund|transfer|payment|ach|rtp|fednow)", re.I)
    client = app.test_client()
    rows, flagged = [], []
    for r in sorted(app.url_map.iter_rules(), key=lambda x: x.rule):
        if "GET" not in (r.methods or set()) or r.arguments or r.endpoint == "static" or skip.search(r.rule):
            continue
        try:
            code = client.get(r.rule).status_code
        except Exception as e:
            code = f"EXC {type(e).__name__}"
        rows.append(f"{str(code):10} {r.rule}")
        if code == 200 and re.search(p1.SENSITIVE, r.rule):
            flagged.append(r.rule)
        if isinstance(code, int) and code >= 500:
            p1.add("MEDIUM", "probe", f"GET {r.rule} returned {code}")
    p1.show(rows, args.verbose, limit=80)
    print(f"\n  Sensitive paths returning 200 without credentials: {len(flagged)}")
    for f in flagged:
        print(f"  OPEN  {f}")
        p1.add("CRITICAL", "probe", f"Sensitive path {f} returns 200 with no credentials")
