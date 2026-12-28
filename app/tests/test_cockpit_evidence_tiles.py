from decimal import Decimal

from app.extensions import db
from app.models.evidence import (
    EvidenceArtifact,
    EvidenceBundle,
    EvidenceClaim,
    compute_sha256,
)


def test_cockpit_evidence_tiles_endpoints_and_registration(app, client, auth_headers):
    expected_bps = {
        "evidence_bundle_tile_bp",
        "claim_audit_tile_bp",
        "artifact_explorer_tile_bp",
    }
    assert expected_bps.issubset(set(app.blueprints.keys()))

    with app.app_context():
        raw_ok = "{\"available\": \"1250.00\"}"
        art_ok = EvidenceArtifact(
            id="tile-art-1",
            trace_id="tile-trace-1",
            source_type="plaid_balance",
            source_uri="plaid://accounts/1",
            content_sha256=compute_sha256(raw_ok),
            raw_payload=raw_ok,
        )
        art_orphan = EvidenceArtifact(
            id="tile-art-orphan",
            trace_id="tile-trace-orphan",
            source_type="webhook",
            source_uri="webhook://polsia/77",
            content_sha256=compute_sha256("orphan-tile"),
            raw_payload="orphan-tile",
        )
        bnd = EvidenceBundle(
            id="tile-bnd-1",
            trace_id="tile-trace-1",
            agent_name="CreditSherpa",
            intent_action="evaluate_readiness",
        )
        clm = EvidenceClaim(
            id="tile-clm-1",
            bundle_id=bnd.id,
            artifact_id=art_ok.id,
            subject="acct:1",
            predicate="available_balance",
            value_text="1250.00",
            numeric_value=Decimal("1250.00"),
            locator="$.available",
            confidence=0.95,
        )
        db.session.add_all([art_ok, art_orphan, bnd, clm])
        db.session.flush()
        bnd.seal()
        db.session.commit()

    res_bnd = client.get("/cockpit/tiles/evidence_bundles/", headers=auth_headers)
    assert res_bnd.status_code == 200
    data_bnd = res_bnd.get_json()
    assert data_bnd["sealed_in_window"] == 1
    assert data_bnd["valid_seals_in_window"] == 1

    res_clm = client.get("/cockpit/tiles/claim_audit/", headers=auth_headers)
    assert res_clm.status_code == 200
    data_clm = res_clm.get_json()
    assert data_clm["total_claims"] == 1
    assert data_clm["claims"][0]["locator"] == "$.available"

    res_art = client.get("/cockpit/tiles/artifact_explorer/", headers=auth_headers)
    assert res_art.status_code == 200
    data_art = res_art.get_json()
    assert data_art["total_artifacts"] == 2
    assert data_art["orphan_artifacts"] == 1
    assert data_art["invalid_in_window"] == 0
