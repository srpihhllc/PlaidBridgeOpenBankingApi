from types import SimpleNamespace

import inspect_project as inspector


def write(root, name, text=""):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def project(tmp_path):
    templates = tmp_path / "app/templates"
    templates.mkdir(parents=True)
    return templates


def test_default_is_static_and_skips_bytecode(tmp_path, monkeypatch):
    templates = project(tmp_path)
    write(tmp_path, "app/routes/example.py", "VALUE = 1\n")
    write(tmp_path, "app/__pycache__/example.cpython-312.pyc", "not source")

    def forbidden(*args):
        raise AssertionError("static inspection attempted to start Flask")

    monkeypatch.setattr(inspector, "local_app_factory", forbidden)
    report = inspector.build_report(tmp_path, templates)
    assert report["summary"]["python_files"] == 1
    assert report["local_flask"]["status"] == "not_requested"
    assert report["summary"]["local_url_rules"] is None
    assert (
        report["wiring_audit"][
            "candidate_files_not_matched_to_callback_sources"
        ]
        is None
    )


def test_failed_factory_does_not_assert_negative_wiring(tmp_path):
    templates = project(tmp_path)
    write(tmp_path, "app/routes/example.py")

    def fail():
        raise RuntimeError("sensitive exception detail")

    report = inspector.build_report(
        tmp_path, templates, app_factory=fail, check_routing_baseline=True
    )
    assert report["local_flask"] == {
        "status": "app_creation_failed",
        "total_rules": None,
        "error_type": "RuntimeError",
    }
    assert report["wiring_audit"]["registered_callback_source_files"] is None
    assert (
        report["wiring_audit"][
            "candidate_files_not_matched_to_callback_sources"
        ]
        is None
    )
    checks = {
        check["check"]: check["status"]
        for check in report["verification_checks"]
    }
    assert checks["local_url_map_observed"] == "fail"
    assert checks["recorded_total_rule_count"] == "not_evaluated"
    assert "sensitive exception detail" not in repr(report)


def test_observed_callback_source_and_grant_path_boundaries(
    tmp_path, monkeypatch
):
    import inspect

    templates = project(tmp_path)
    callback_source = write(tmp_path, "app/routes/grants/__init__.py")
    write(tmp_path, "app/routes/registration.py")

    def callback():
        pass

    monkeypatch.setattr(
        inspect, "getsourcefile", lambda fn: str(callback_source)
    )
    rules = [
        SimpleNamespace(endpoint="grants.view", rule=path, methods={"GET"})
        for path in (
            "/grants",
            "/grants/apply",
            "/grants_backup",
            "/admin/granted",
        )
    ]
    fake = SimpleNamespace(
        url_map=SimpleNamespace(iter_rules=lambda: iter(rules)),
        view_functions={"grants.view": callback},
        blueprints={"grants": object()},
    )
    report = inspector.build_report(
        tmp_path, templates, app_factory=lambda: fake
    )

    assert report["local_flask"]["total_rules"] == 4
    assert report["local_flask"]["rules_matching_grant_path_prefixes"] == [
        "/grants",
        "/grants/apply",
    ]
    wiring = report["wiring_audit"]
    assert wiring["registered_callback_source_files"] == [
        "app/routes/grants/__init__.py"
    ]
    assert wiring["candidate_files_not_matched_to_callback_sources"] == [
        "app/routes/registration.py",
    ]


def test_helper_does_not_inflate_expected_grant_module_count(tmp_path):
    templates = project(tmp_path)
    expected = inspector.EXPECTED_GRANT_MODULE_FILENAMES
    assert "inspect_grants.py" not in expected
    for name in expected:
        write(tmp_path, f"app/services/grants/{name}")
    write(tmp_path, "app/services/grants/inspect_grants.py")

    grants = inspector.build_report(tmp_path, templates)["wiring_audit"][
        "grant_modules"
    ]
    assert set(grants["expected_module_filenames_present"]) == expected
    assert grants["expected_module_filenames_missing"] == []
    assert grants["extra_python_module_filenames"] == ["inspect_grants.py"]


def test_literal_dynamic_and_same_basename_are_different_findings(tmp_path):
    templates = project(tmp_path)
    write(
        tmp_path,
        "app/templates/macros.html",
        "{% macro button() %}OK{% endmacro %}",
    )
    write(tmp_path, "app/templates/cockpit/tile.html", "Cockpit")
    write(tmp_path, "app/templates/admin/cockpit/tile.html", "Admin cockpit")
    write(
        tmp_path,
        "app/templates/page.html",
        '{% from "macros.html" import button %}{% include chosen_template %}',
    )

    report = inspector.build_report(tmp_path, templates)
    assert report["templates"]["jinja_literal_references"] == ["macros.html"]
    assert report["templates"]["templates_with_dynamic_jinja_references"] == [
        "page.html"
    ]
    assert (
        "macros.html"
        not in report["templates"][
            "templates_without_detected_literal_references"
        ]
    )
    assert report["duplicate_template_basenames"]["tile.html"] == [
        "app/templates/admin/cockpit/tile.html",
        "app/templates/cockpit/tile.html",
    ]


def test_svg_template_inventory_and_reference(tmp_path):

    import inspect

    import inspect_project

    (tmp_path / "app" / "blueprints").mkdir(parents=True)

    (tmp_path / "app" / "templates" / "admin").mkdir(parents=True)

    (
        tmp_path / "app" / "templates" / "admin" / "cortex_overlay.svg"
    ).write_text("<svg>{{ hits }}</svg>")

    (tmp_path / "app" / "blueprints" / "introspection.py").write_text(
        "from flask import render_template\n"
        "def v():\n"
        "    return render_template('admin/cortex_overlay.svg')\n"
    )

    fn = inspect_project.build_report

    rep = (
        fn(tmp_path, tmp_path / "app" / "templates")
        if len(inspect.signature(fn).parameters) >= 2
        else fn(tmp_path)
    )

    tpl = rep["templates"]

    assert (
        "admin/cortex_overlay.svg"
        not in tpl["literal_names_not_in_template_inventory"]
    )

    assert (
        "admin/cortex_overlay.svg"
        not in tpl["templates_without_detected_literal_references"]
    )
