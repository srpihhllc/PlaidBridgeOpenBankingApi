from decimal import Decimal

from app.extensions import db
from app.models.evidence import (
    EvidenceArtifact,
    EvidenceBundle,
    EvidenceClaim,
    compute_sha256,
)


def test_evidence_cli_commands_audit_orphans_and_integrity(app):
    runner = app.test_cli_runner()
    with app.app_context():
        raw_ok = "{\"balance\": \"500.00\"}"
        art_ok = EvidenceArtifact(
            id="cli-art-1",
            trace_id="cli-trace-1",
            source_type="plaid_tx",
            source_uri="plaid://tx/1",
            content_sha256=compute_sha256(raw_ok),
            raw_payload=raw_ok,
        )
        art_orphan = EvidenceArtifact(
            id="cli-art-orphan",
            trace_id="cli-trace-orphan",
            source_type="webhook",
            source_uri="webhook://polsia/99",
            content_sha256=compute_sha256("orphan"),
            raw_payload="orphan",
        )
        bnd = EvidenceBundle(
            id="cli-bnd-1",
            trace_id="cli-trace-1",
            agent_name="CreditSherpa",
            intent_action="pull_transunion",
        )
        clm = EvidenceClaim(
            id="cli-clm-1",
            bundle_id=bnd.id,
            artifact_id=art_ok.id,
            subject="acct:1",
            predicate="balance",
            value_text="500.00",
            numeric_value=Decimal("500.00"),
            locator="$.balance",
            confidence=1.0,
        )
        db.session.add_all([art_ok, art_orphan, bnd, clm])
        db.session.flush()
        bnd.seal()
        db.session.commit()

    audit_res = runner.invoke(args=["evidence-audit"])
    assert audit_res.exit_code == 0
    assert "sealed=1" in audit_res.output
    assert "valid_seals=1" in audit_res.output

    orphan_res = runner.invoke(args=["evidence-orphans"])
    assert orphan_res.exit_code == 0
    assert "unreferenced_artifacts=1" in orphan_res.output
    assert "cli-art-orphan" in orphan_res.output

    integrity_res = runner.invoke(args=["evidence-integrity"])
    assert integrity_res.exit_code == 0
    assert "OK" in integrity_res.output

    with app.app_context():
        tampered = db.session.get(EvidenceArtifact, "cli-art-1")
        assert tampered is not None
        tampered.raw_payload = "{\"balance\": \"999999.00\"}"
        db.session.commit()

    fail_res = runner.invoke(args=["evidence-integrity"])
    assert fail_res.exit_code != 0
    assert "cli-art-1" in fail_res.output
