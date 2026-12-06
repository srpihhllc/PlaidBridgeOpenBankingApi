# =============================================================================
# FILE: app/tests/test_cortex_evidence_layer.py
# DESCRIPTION: Unit and governance verification tests for Financial Cortex
#              Evidence Plane and CitationAndMathVerifier.
# =============================================================================

# ruff: inorder-imports=False
import json
from decimal import Decimal
from typing import Optional

from app.models.evidence import (
    EvidenceArtifact,
    EvidenceBundle,
    EvidenceClaim,
    compute_sha256,
)
from app.operator_cortex import CitationAndMathVerifier, OperatorCortex

import pytest


def _build_sealed_bundle(
    agent_name: str = "DisputeForge",
    intent_action: str = "generate_cfpb_complaint",
    amount: Optional[Decimal] = None,
) -> tuple[EvidenceArtifact, EvidenceClaim, EvidenceBundle]:
    resolved_amount = amount if amount is not None else Decimal("1250.50")
    raw = json.dumps({"tradeline_id": "tl_99", "balance": "1250.50"})
    artifact = EvidenceArtifact(
        id="art-001",
        trace_id="trace-abc-123",
        source_type="plaid_liabilities",
        source_uri="plaid://liabilities/item_01",
        content_sha256=compute_sha256(raw),
        raw_payload=raw,
    )
    bundle = EvidenceBundle(
        id="bnd-001",
        trace_id="trace-abc-123",
        agent_name=agent_name,
        intent_action=intent_action,
    )
    claim = EvidenceClaim(
        id="clm-001",
        bundle_id=bundle.id,
        artifact_id=artifact.id,
        subject="tradeline:tl_99",
        predicate="disputed_balance",
        value_text="1250.50",
        numeric_value=resolved_amount,
        locator="$.balance",
        confidence=0.99,
    )
    claim.artifact = artifact
    bundle.claims = [claim]
    bundle.seal()
    return artifact, claim, bundle


def test_evidence_bundle_sealing_and_tamper_detection():
    _, claim, bundle = _build_sealed_bundle()
    assert bundle.status == "SEALED"
    assert bundle.verify_seal() is True

    claim.value_text = "9999.00"
    assert bundle.verify_seal() is False


def test_cannot_seal_empty_bundle():
    bundle = EvidenceBundle(
        id="bnd-empty",
        trace_id="trace-empty",
        agent_name="CreditSherpa",
        intent_action="pull_transunion",
    )
    bundle.claims = []
    with pytest.raises(ValueError, match="zero claims"):
        bundle.seal()


def test_verifier_approves_valid_cited_and_reconciled_bundle():
    _, claim, bundle = _build_sealed_bundle()
    verifier = CitationAndMathVerifier()

    result = verifier.verify_bundle(
        bundle=bundle,
        required_claim_ids=[claim.id],
        expected_totals={"disputed_balance": Decimal("1250.50")},
    )
    assert result.approved is True
    assert result.reasons == []
    assert result.verified_claim_ids == ["clm-001"]


def test_verifier_rejects_unsealed_missing_citation_and_math_mismatch():
    _, claim, bundle = _build_sealed_bundle(amount=Decimal("1250.50"))
    bundle.status = "DRAFT"
    claim.locator = ""

    verifier = CitationAndMathVerifier()
    result = verifier.verify_bundle(
        bundle=bundle,
        required_claim_ids=["clm-001", "clm-missing"],
        expected_totals={"disputed_balance": Decimal("500.00")},
    )

    assert result.approved is False
    joined = " | ".join(result.reasons)
    assert "SEALED" in joined
    assert "lacks locator" in joined
    assert "clm-missing" in joined
    assert "Math mismatch" in joined


def test_operator_cortex_authorizes_registered_agent_and_blocks_rogue_task():
    _, claim, bundle = _build_sealed_bundle(
        agent_name="DisputeForge",
        intent_action="generate_cfpb_complaint",
    )
    cortex = OperatorCortex()

    ok = cortex.authorize_agent_action(
        agent_name="DisputeForge",
        task_name="generate_cfpb_complaint",
        bundle=bundle,
        required_claim_ids=[claim.id],
        expected_totals={"disputed_balance": Decimal("1250.50")},
    )
    assert ok.approved is True

    rogue_task = cortex.authorize_agent_action(
        agent_name="DisputeForge",
        task_name="execute_deposit",
        bundle=bundle,
    )
    assert rogue_task.approved is False
    assert "not assigned" in rogue_task.reasons[0]
