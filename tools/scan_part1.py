#tools/scan_part1.py

#!/usr/bin/env python3
"""tools/scan_part1.py - entry point. Usage:
  python tools/scan_part1.py [--verbose] [--probe] [--allow-remote] [--env K=V ...] [--preload module]
Exit: 0 ok/low, 1 HIGH, 2 CRITICAL, 3 refused (production or remote resources)."""
from __future__ import annotations

import argparse, contextlib, importlib, io, json, os, re, sys, time
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "app"
REPORTS = ROOT / "reports"
SAFE_ENV = {"ENV_NAME": "testing", "FLASK_ENV": "testing",
            "FLASK_CONFIG": "testing", "ALEMBIC_RUNNING": "1"}
LOCAL = {None, "", "localhost", "127.0.0.1", "::1"}
SKIP = {"__pycache__", ".pytest_cache", "node_modules"}
FINDINGS: list[dict] = []
CTX: dict = {}
BOOTLOG = io.StringIO()


def add(sev, section, msg, **kw):
    FINDINGS.append({"severity": sev, "section": section, "message": msg, **kw})

def h(t):
    print(f"\n{'=' * 78}\n {t}\n{'=' * 78}")

def sub(t):
    print(f"\n--- {t} ---")

def show(items, verbose, limit=40):
    items = list(items)
    for i in (items if verbose else items[:limit]):
        print(f"  {i}")
    if not verbose and len(items) > limit:
        print(f"  ... {len(items) - limit} more (--verbose or see reports/)")

def rel(p):
    try:
        return str(Path(p).resolve().relative_to(ROOT))
    except Exception:
        return str(p)

def modname(p):
    parts = list(Path(p).resolve().relative_to(ROOT).with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)

def py_files(include_tests=False):
    for p in sorted(APP_DIR.rglob("*.py")):
        parts = p.relative_to(APP_DIR).parts
        if any(x in SKIP for x in parts):
            continue
        if not include_tests and "tests" in parts:
            continue
        yield p

def read(p):
    try:
        return Path(p).read_text(errors="ignore")
    except Exception:
        return ""

def host_of(uri):
    try:
        return urlsplit(str(uri)).hostname if uri else None
    except Exception:
        return "unparseable"


# ---------------------------------------------------------------- 0. preflight
def preflight(args):
    h("0. PRE-FLIGHT SAFETY")
    os.environ.update(SAFE_ENV)
    for kv in args.env:
        k, _, v = kv.partition("=")
        os.environ[k] = v
        print(f"  override: {k}=***" if re.search(r"URL|URI|PASS|SECRET|KEY|TOKEN", k) else f"  override: {k}={v}")
    for k in SAFE_ENV:
        print(f"  {k:16}= {os.environ[k]}")

    for p in py_files():
        for i, line in enumerate(read(p).splitlines(), 1):
            if "load_dotenv(" in line and "override=True" in line.replace(" ", ""):
                print(f"  WARNING: load_dotenv(override=True) at {rel(p)}:{i}")
                add("HIGH", "preflight", ".env can overwrite shell variables", where=f"{rel(p)}:{i}")

    sys.path.insert(0, str(ROOT))
    for mod in args.preload:
        with contextlib.redirect_stdout(BOOTLOG), contextlib.redirect_stderr(BOOTLOG):
            importlib.import_module(mod)
        print(f"  preloaded: {mod}")

    with contextlib.redirect_stdout(BOOTLOG), contextlib.redirect_stderr(BOOTLOG):
        cfg = importlib.import_module("app.config")
    try:
        chosen = cfg.get_config_class()
    except Exception as e:
        print(f"  selector raised: {e!r}")
        sys.exit(3)
    name = chosen.__name__
    CTX["selected"] = name
    print(f"  get_config_class() -> {name}")
    if "Production" in name:
        print("\n  REFUSED: selector returns ProductionConfig even with ENV_NAME/FLASK_ENV=testing.")
        print("  Apply the get_config_class() fix from the report, then re-run.")
        add("CRITICAL", "preflight", "Selector cannot be forced to testing via environment")
        sys.exit(3)

    # Remote-resource check BEFORE create_app()
    bad = []
    for attr in ("SQLALCHEMY_DATABASE_URI", "REDIS_URL", "CELERY_BROKER_URL", "RATELIMIT_STORAGE_URI"):
        val = getattr(chosen, attr, None) or os.environ.get(attr)
        hst = host_of(val)
        shown = hst or ("sqlite/local" if val else "unset")
        print(f"  {attr:26} host: {shown}")
        if hst and hst not in LOCAL:
            bad.append(f"{attr} -> {hst}")
    if bad and not args.allow_remote:
        print("\n  REFUSED: testing config points at remote hosts:")
        for b in bad:
            print(f"    {b}")
        print("  Use --env REDIS_URL=redis://localhost:6379/15 (and a local DB URI), or --allow-remote.")
        add("HIGH", "preflight", "Testing config targets remote resources", hosts=bad)
        sys.exit(3)
    CTX["remote_hosts"] = bad


# ---------------------------------------------------------------- 1. boot
def boot(args):
    h("1. APPLICATION BOOT")
    t0 = time.perf_counter()
    try:
        with contextlib.redirect_stdout(BOOTLOG), contextlib.redirect_stderr(BOOTLOG):
            from app import create_app
            app = create_app()
    except Exception as e:
        print(BOOTLOG.getvalue()[-2500:])
        print(f"  BOOT FAILED: {e!r}")
        add("CRITICAL", "boot", f"create_app() failed: {e!r}")
        return None
    dt = time.perf_counter() - t0
    log = BOOTLOG.getvalue()
    m = re.search(r"Loaded configuration class:\s*(\w+)", log)
    cls = m.group(1) if m else "unknown"
    print(f"  config class : {cls}")
    print(f"  boot time    : {dt:.2f}s")
    print(f"  blueprints   : {len(app.blueprints)}   rules: {len(list(app.url_map.iter_rules()))}")
    if "Production" in cls:
        print("  ABORT: booted ProductionConfig.")
        sys.exit(3)
    bad = [l for l in log.splitlines() if re.search(r"\b(WARNING|ERROR|CRITICAL)\b|Traceback", l)]
    if bad:
        sub(f"Boot warnings/errors ({len(bad)})")
        show(bad, args.verbose)
        for l in bad:
            if re.search(r"ERROR|CRITICAL|Traceback", l):
                add("MEDIUM", "boot", l.strip()[:200])
    return app


# ---------------------------------------------------------------- 2. config
def config_security(app):
    h("2. CONFIG SECURITY (testing config; confirm production separately)")
    c = app.config
    sk = c.get("SECRET_KEY")
    print(f"  SECRET_KEY length: {len(str(sk)) if sk else 'MISSING'}")
    if not sk:
        add("CRITICAL", "config", "SECRET_KEY missing")
    elif len(str(sk)) < 32:
        add("HIGH", "config", "SECRET_KEY shorter than 32 characters")
    for key in ("SESSION_COOKIE_SECURE", "SESSION_COOKIE_HTTPONLY", "SESSION_COOKIE_SAMESITE",
                "WTF_CSRF_ENABLED", "JWT_COOKIE_SECURE", "JWT_COOKIE_CSRF_PROTECT",
                "PERMANENT_SESSION_LIFETIME", "JWT_ACCESS_TOKEN_EXPIRES", "SYSTEM_OPERATOR_ENABLED",
                "SANDBOX_ENABLED", "DEBUG_UI", "SQLALCHEMY_ECHO", "PROPAGATE_EXCEPTIONS"):
        print(f"  {key:30}: {c.get(key, '<unset>')}")
    print("  NOTE: also print these from ProductionConfig directly:")
    print("    python -c \"from app.config import ProductionConfig as P; "
          "print({k: getattr(P, k, None) for k in ['SESSION_COOKIE_SECURE','SESSION_COOKIE_HTTPONLY',"
          "'SESSION_COOKIE_SAMESITE','WTF_CSRF_ENABLED','DEBUG','TESTING']})\"")
    if str(c.get("SYSTEM_OPERATOR_ENABLED")).lower() in ("true", "1"):
        add("MEDIUM", "config", "SYSTEM_OPERATOR_ENABLED defaults to True; review operator access")
    life = c.get("PERMANENT_SESSION_LIFETIME")
    if hasattr(life, "total_seconds") and life.total_seconds() > 86400:
        add("MEDIUM", "config", f"Session lifetime {life} exceeds 1 day for a financial app")


# ---------------------------------------------------------------- 3. blueprints
def blueprints(app, args):
    h("3. BLUEPRINTS")
    rules = defaultdict(list)
    for r in app.url_map.iter_rules():
        rules[r.endpoint.rsplit(".", 1)[0] if "." in r.endpoint else "<app>"].append(r.rule)
    rows = []
    for name, bp in sorted(app.blueprints.items()):
        rr = rules.get(name, [])
        guard = "yes" if name in app.before_request_funcs else "-"
        rows.append(f"{name:26} {len(rr):4} rules  guard={guard:3} {bp.import_name}")
        if not rr:
            add("LOW", "blueprints", f"Blueprint '{name}' has zero rules")
    show(rows, True)
    root = sorted(n for n, b in app.blueprints.items()
                  if any(r.startswith("/") and r.count("/") == 1 for r in rules.get(n, [])))
    print(f"\n  Blueprints contributing top-level (/x) routes: {len(root)}")


# ---------------------------------------------------------------- 4. routes
SENSITIVE = re.compile(r"/(debug|diagnostics|introspection|repair|admin|god|founder|operator|"
                       r"internal|trace|tracer|probe|dump|seed|reset|sandbox|swagger|apidocs|flasgger)\b", re.I)
AUTH_NAMES = re.compile(r"(login_required|jwt_required|auth|admin_required|require|role|permission|"
                        r"operator|api_key|mfa|csrf|verify_jwt|access|guard|protect)", re.I)

def route_table(app, args):
    h("4. ROUTE TABLE & AUTH SIGNALS")
    rows = []
    for r in sorted(app.url_map.iter_rules(), key=lambda x: x.rule):
        if r.endpoint == "static":
            continue
        fn = app.view_functions.get(r.endpoint)
        methods = ",".join(sorted((r.methods or set()) - {"HEAD", "OPTIONS"}))
        chain, f, seen = [], fn, 0
        while f is not None and seen < 8:
            chain.append(getattr(f, "__name__", "?"))
            f = getattr(f, "__wrapped__", None)
            seen += 1
        try:
            import inspect
            src_file = rel(inspect.getsourcefile(inspect.unwrap(fn)) or "")
            line = inspect.getsourcelines(inspect.unwrap(fn))[1]
        except Exception:
            src_file, line = "?", 0
        bp = r.endpoint.split(".")[0] if "." in r.endpoint else "<app>"
        auth = bool(len(chain) > 1 or bp in app.before_request_funcs or
                    any(AUTH_NAMES.search(c) for c in chain))
        rows.append({"rule": r.rule, "methods": methods, "endpoint": r.endpoint, "file": src_file,
                     "line": line, "wrapped": len(chain) > 1, "auth_signal": auth,
                     "sensitive": bool(SENSITIVE.search(r.rule))})
    CTX["routes"] = rows
    print(f"  total routes: {len(rows)}   with auth signal: {sum(r['auth_signal'] for r in rows)}"
          f"   no auth signal: {sum(not r['auth_signal'] for r in rows)}")
    state_changing = [r for r in rows if re.search(r"POST|PUT|PATCH|DELETE", r["methods"]) and not r["auth_signal"]]
    sub(f"State-changing routes with NO visible auth ({len(state_changing)}); webhooks/login can be legitimate")
    show([f"{r['methods']:14} {r['rule']:48} {r['file']}:{r['line']}" for r in state_changing], args.verbose)
    for r in state_changing:
        sev = "HIGH" if r["sensitive"] else "MEDIUM"
        add(sev, "routes", f"{r['methods']} {r['rule']} has no visible auth decorator", where=f"{r['file']}:{r['line']}")
    sens = [r for r in rows if r["sensitive"]]
    sub(f"Sensitive-path routes ({len(sens)})")
    show([f"{r['methods']:14} {r['rule']:48} auth={'yes' if r['auth_signal'] else 'NO '} {r['file']}" for r in sens], args.verbose)
    for r in sens:
        if not r["auth_signal"]:
            add("HIGH", "routes", f"Sensitive route {r['rule']} shows no auth signal", where=f"{r['file']}:{r['line']}")
    print("\n  NOTE: auth_signal is a heuristic (decorator chain / blueprint before_request / name match).")
    print("  Confirm anything flagged by requesting it with no credentials (expect 401/403).")


# ---------------------------------------------------------------- 5. collisions
def collisions(app, args):
    h("5. ROUTE COLLISIONS")
    seen = defaultdict(list)
    for r in app.url_map.iter_rules():
        norm = re.sub(r"<[^>]+>", "<>", r.rule).rstrip("/") or "/"
        for m in (r.methods or set()) - {"HEAD", "OPTIONS"}:
            seen[(norm, m)].append(r.endpoint)
    dups = {k: v for k, v in seen.items() if len(v) > 1}
    print(f"  duplicate (path+method) pairs: {len(dups)}")
    for (rule, m), eps in sorted(dups.items()):
        print(f"  {m:6} {rule:44} -> {eps}")
        add("HIGH", "collisions", f"{m} {rule} served by {len(eps)} endpoints: {eps}")
    catch = [r.rule for r in app.url_map.iter_rules() if "path:" in r.rule]
    if catch:
        sub("Catch-all rules (can shadow others)")
        show(catch, True)
        for c in catch:
            add("LOW", "collisions", f"Catch-all route {c}")


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--allow-remote", action="store_true")
    ap.add_argument("--env", action="append", default=[])
    ap.add_argument("--preload", action="append", default=[])
    args = ap.parse_args()
    os.chdir(ROOT)

    preflight(args)
    app = boot(args)
    CTX["args"] = args
    if app is not None:
        config_security(app)
        blueprints(app, args)
        route_table(app, args)
        collisions(app, args)

    sys.path.insert(0, str(Path(__file__).parent))
    import scan_part2
    scan_part2.run(sys.modules[__name__], app, args)

    h("13. SUMMARY")
    order = ["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    counts = {s: sum(1 for f in FINDINGS if f["severity"] == s) for s in order}
    for s in order:
        print(f"  {s:9}: {counts[s]}")
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "findings.json").write_text(json.dumps(FINDINGS, indent=2, default=str))
    (REPORTS / "boot.log").write_text(BOOTLOG.getvalue())
    import csv
    with open(REPORTS / "routes.csv", "w", newline="") as fh:
        rows = CTX.get("routes", [])
        if rows:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    print(f"\n  wrote reports/findings.json, reports/routes.csv, reports/boot.log")
    sys.exit(2 if counts["CRITICAL"] else 1 if counts["HIGH"] else 0)


if __name__ == "__main__":
    main()

