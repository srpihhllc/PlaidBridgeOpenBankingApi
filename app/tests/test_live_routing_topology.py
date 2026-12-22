"""Live Flask routing surface topology and drift regression tests."""

from __future__ import annotations


import os
from collections import defaultdict


import pytest

EXPECTED_TOTAL_URL_RULES = 330


EXPECTED_BLUEPRINT_RULE_COUNTS = {
    "admin": 51,
    "admin_api": 8,
    "admin_ui": 51,
    "api": 20,
    "api_v1": 16,
    "artifact_explorer_tile_bp": 1,
    "artifact_explorer_tile_bp": 1,
    "auth": 22,
    "banking": 19,
    "cfpb": 2,
    "claim_audit_tile_bp": 1,
    "claim_audit_tile_bp": 1,
    "cockpit_bp": 1,
    "compat": 4,
    "debug": 5,
    "diagnostics": 6,
    "drilldown": 1,
    "email": 2,
    "evidence_bundle_tile_bp": 1,
    "evidence_bundle_tile_bp": 1,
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


@pytest.fixture(scope="module")
def flask_app():

    os.environ.setdefault("FLASK_ENV", "testing")

    os.environ.setdefault("TESTING", "1")

    from app import create_app

    return create_app()


class TestLiveRoutingSurfaceTopology:
    """Verify registered blueprints, rule counts, aliases, and URL drift."""

    def test_36_registered_blueprints_and_38_clusters(self, flask_app) -> None:

        expected = {
            bp
            for bp in EXPECTED_BLUEPRINT_RULE_COUNTS
            if bp not in {"root", "admin_ui"}
        }

        actual = set(flask_app.blueprints.keys())

        assert (
            actual == expected
        ), f"Missing={expected - actual}, Extra={actual - expected}"

    def test_exact_per_cluster_rule_counts_and_total_rules(
        self, flask_app
    ) -> None:

        counts: defaultdict[str, int] = defaultdict(int)

        total = 0

        for rule in flask_app.url_map.iter_rules():

            total += 1

            ep = rule.endpoint

            cluster = ep.split(".", 1)[0] if "." in ep else "root"

            counts[cluster] += 1

        assert total == EXPECTED_TOTAL_URL_RULES

        assert dict(counts) == EXPECTED_BLUEPRINT_RULE_COUNTS

    def test_multi_rule_endpoint_aliases(self, flask_app) -> None:

        ep_rules: defaultdict[str, set[str]] = defaultdict(set)

        for rule in flask_app.url_map.iter_rules():

            ep_rules[rule.endpoint].add(rule.rule)

        assert ep_rules["api.api_health"] == {"/api/health", "/api/status"}

        assert ep_rules["api.ping"] == {"/api/", "/api/ping"}

        assert ep_rules["api.set_dark_mode"] == {
            "/api/dashboard_settings/dark_mode",
            "/api/settings/theme",
        }

        assert ep_rules["subscriber.subscriber_token_pulse"] == {
            "/subscriber/api/subscriber/token-pulse",
            "/subscriber/token-pulse",
        }

        assert ep_rules["subscriber.subscriber_vault_activity"] == {
            "/subscriber/api/subscriber/vault-activity",
            "/subscriber/vault-activity",
        }

    def test_known_url_drift_and_overlapping_prefixes(self, flask_app) -> None:

        rules = {rule.rule for rule in flask_app.url_map.iter_rules()}

        assert "/auth/auth/health" in rules

        assert "/admin/cockpit/lender_risk_overview" in rules

        assert "/cockpit/tiles/lender_risk/overview" in rules

        assert "/admin/tiles/blueprint_drift_overlay/pulse" in rules

        assert "/pulse/tiles/blueprint_drift_overlay/pulse" in rules
