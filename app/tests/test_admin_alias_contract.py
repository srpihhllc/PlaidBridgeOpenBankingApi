# /home/srpihhllc/PlaidBridgeOpenBankingApi/app/tests/test_admin_alias_contract.py

import pytest
from flask import url_for

from app import create_app


@pytest.fixture(scope="module")
def app():
    app = create_app()
    app.config.update(TESTING=True)
    yield app


def _rules(app, prefix):
    return [r for r in app.url_map.iter_rules() if r.endpoint.startswith(prefix)]


def test_admin_ui_aliases_are_build_only(app):
    """admin_ui.* rules exist only for url_for() and must never dispatch requests."""
    live = [(r.rule, r.endpoint) for r in _rules(app, "admin_ui.") if not r.build_only]
    assert not live, f"admin_ui rules must be build_only, found live: {live}"


def test_every_admin_ui_alias_maps_to_a_canonical_admin_endpoint(app):
    """Each alias must mirror a real admin.* endpoint, so no alias is orphaned."""
    admin_endpoints = {r.endpoint for r in _rules(app, "admin.")}
    orphans = [
        r.endpoint
        for r in _rules(app, "admin_ui.")
        if "admin." + r.endpoint[len("admin_ui."):] not in admin_endpoints
    ]
    assert not orphans, f"admin_ui aliases without an admin.* endpoint: {orphans}"


def test_admin_ui_aliases_build_the_same_urls(app):
    """url_for() through an alias must produce the same path as the canonical endpoint."""
    with app.test_request_context():
        for r in _rules(app, "admin_ui."):
            if r.arguments:  # parameterized rules need values to build
                continue
            canonical = "admin." + r.endpoint[len("admin_ui."):]
            assert url_for(r.endpoint) == url_for(canonical), r.endpoint


def test_no_live_path_is_registered_twice(app):
    """Dispatchable rules must be unique by path and method. Aliases are excluded."""
    seen: dict[tuple, list[str]] = {}
    for r in app.url_map.iter_rules():
        if r.build_only:
            continue
        key = (r.rule, tuple(sorted(r.methods or ())))
        seen.setdefault(key, []).append(r.endpoint)
    duplicates = {k: v for k, v in seen.items() if len(v) > 1}
    assert not duplicates, f"Live duplicate routes: {duplicates}"