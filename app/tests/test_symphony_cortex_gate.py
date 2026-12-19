from decimal import Decimal
from unittest.mock import MagicMock

from app.models.evidence import (
    EvidenceArtifact,
    EvidenceBundle,
    EvidenceClaim,
    compute_sha256,
)
from app.services.symphony_ai import SymphonyAI


def _make_sealed_bundle(
    agent_name: str = "CreditSherpa",
    intent_action: str = "pull_transunion",
    numeric_val: Decimal | None = None,
) -> tuple[EvidenceBundle, EvidenceClaim]:
    raw = "{\"tradeline_balance\": \"1250.00\"}"
    artifact = EvidenceArtifact(
        id="art-gate-1",
        trace_id="trace-gate-1",
        source_type="plaid_report",
        source_uri="plaid://credit/report/1",
        content_sha256=compute_sha256(raw),
        raw_payload=raw,
    )
    bundle = EvidenceBundle(
        id="bnd-gate-1",
        trace_id="trace-gate-1",
        agent_name=agent_name,
        intent_action=intent_action,
    )
    val = numeric_val if numeric_val is not None else Decimal("1250.00")
    claim = EvidenceClaim(
        id="clm-gate-1",
        bundle_id=bundle.id,
        artifact_id=artifact.id,
        subject="tradeline:001",
        predicate="total_balance",
        value_text="1250.00",
        numeric_value=val,
        locator="$.tradeline_balance",
        confidence=0.99,
    )
    claim.artifact = artifact
    bundle.claims = [claim]
    bundle.seal()
    return bundle, claim


def test_governed_dispatch_approves_sealed_bundle(app):
    with app.app_context():
        brain = SymphonyAI()
        brain.simulator = MagicMock()
        brain.simulator.apply.return_value = {"status": "OK"}
        brain.redis = None
        bundle, claim = _make_sealed_bundle()
        res = brain.dispatch_governed_agent_task(
            agent_name="CreditSherpa",
            task_name="pull_transunion",
            payload={"bureau": "transunion"},
            evidence_bundle=bundle,
            subscriber_id="user-123",
            required_claim_ids=[claim.id],
            expected_totals={"total_balance": Decimal("1250.00")},
        )
        assert res["status"] == "GOVERNED_EXECUTION_COMPLETE"
        assert res["verified_claim_ids"] == ["clm-gate-1"]
        brain.simulator.apply.assert_called_once()


def test_governed_dispatch_blocks_mismatched_bundle(app):
    with app.app_context():
        brain = SymphonyAI()
        brain.simulator = MagicMock()
        brain.redis = None
        bundle, _ = _make_sealed_bundle(numeric_val=Decimal("900.00"))
        res = brain.dispatch_governed_agent_task(
            agent_name="CreditSherpa",
            task_name="pull_transunion",
            payload={"bureau": "transunion"},
            evidence_bundle=bundle,
            subscriber_id="user-123",
            expected_totals={"total_balance": Decimal("1250.00")},
        )
        assert res["status"] == "BLOCKED_BY_OPERATOR_CORTEX"
        assert any("Math mismatch" in r for r in res["reasons"])
        brain.simulator.apply.assert_not_called()


def test_run_compatibility_when_unconfigured(app):
    with app.app_context():
        brain = SymphonyAI()
        brain.client = None
        res = brain.run(instruction="Evaluate lender", user_id="user-1")
        assert res["status"] == "LLM_UNCONFIGURED"
