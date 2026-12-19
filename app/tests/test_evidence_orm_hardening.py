# =============================================================================
# FILE: app/tests/test_evidence_orm_hardening.py
# DESCRIPTION: Regression tests for FinBrain evidence integrity and retention.
# =============================================================================

import pytest

from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.evidence import (
    EvidenceArtifact,
    EvidenceBundle,
    EvidenceClaim,
    compute_sha256,
)


def make_artifact(payload="verified financial evidence"):
    return EvidenceArtifact(
        trace_id="trace-test-001",
        source_type="test_document",
        source_uri="test://evidence/001",
        raw_payload=payload,
        content_sha256=compute_sha256(payload),
    )


def make_bundle():
    return EvidenceBundle(
        trace_id="bundle-test-001",
        agent_name="BureauRadar",
        intent_action="analyze_evidence",
        status="DRAFT",
    )


def make_claim(artifact):
    return EvidenceClaim(
        artifact=artifact,
        subject="account",
        predicate="balance",
        value_text="100.00",
        locator="page:1",
        confidence=1.0,
    )


# ---------------------------------------------------------------------------
# SHA-256 integrity
# ---------------------------------------------------------------------------


def test_valid_artifact_integrity():
    artifact = make_artifact()

    assert artifact.verify_integrity() is True


def test_modified_payload_fails_integrity():
    artifact = make_artifact()

    artifact.raw_payload = "modified financial evidence"

    assert artifact.verify_integrity() is False


def test_missing_payload_fails_integrity():
    artifact = make_artifact()

    artifact.raw_payload = None

    assert artifact.verify_integrity() is False


def test_missing_digest_fails_integrity():
    artifact = make_artifact()

    artifact.content_sha256 = None

    assert artifact.verify_integrity() is False


@pytest.mark.parametrize(
    "invalid_hash",
    [
        "",
        "invalid",
        "12345",
        "x" * 64,
    ],
)
def test_invalid_digest_fails_integrity(invalid_hash):
    artifact = make_artifact()

    artifact.content_sha256 = invalid_hash

    assert artifact.verify_integrity() is False


def test_empty_payload_with_valid_hash():
    artifact = make_artifact(payload="")

    assert artifact.verify_integrity() is True


# ---------------------------------------------------------------------------
# Relationship configuration
# ---------------------------------------------------------------------------


def test_artifact_claims_disable_delete_cascade():
    relationship = inspect(EvidenceArtifact).relationships["claims"]

    assert "delete" not in relationship.cascade
    assert "delete-orphan" not in relationship.cascade
    assert relationship.passive_deletes == "all"


def test_artifact_foreign_key_restrict():
    fk = next(
        fk
        for fk in EvidenceClaim.__table__.c.artifact_id.foreign_keys
    )

    assert fk.ondelete == "RESTRICT"
    assert fk.column.table.name == "evidence_artifacts"


# ---------------------------------------------------------------------------
# Database-level deletion protection
# ---------------------------------------------------------------------------


def test_artifact_deletion_blocked_when_claim_exists():
    engine = create_engine("sqlite+pysqlite:///:memory:")

    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")

            connection.exec_driver_sql(
                "CREATE TABLE users (id VARCHAR(36) PRIMARY KEY)"
            )

            EvidenceArtifact.__table__.create(connection)
            EvidenceBundle.__table__.create(connection)
            EvidenceClaim.__table__.create(connection)

        with Session(engine) as session:
            artifact = make_artifact()
            bundle = make_bundle()
            claim = make_claim(artifact)

            bundle.claims.append(claim)

            session.add_all([artifact, bundle])
            session.commit()

            artifact_id = artifact.id
            claim_id = claim.id

            session.delete(artifact)

            with pytest.raises(IntegrityError):
                session.commit()

            session.rollback()

            assert session.get(EvidenceArtifact, artifact_id) is not None
            assert session.get(EvidenceClaim, claim_id) is not None

    finally:
        engine.dispose()
