# =============================================================================
# FILE: app/cockpit/tiles/claim_audit_tile.py
# DESCRIPTION: Cockpit tile auditing EvidenceClaim citations and confidence.
# =============================================================================

from __future__ import annotations

from typing import Any, Dict, List

from app.models.evidence import EvidenceClaim

from flask import Blueprint, jsonify
from flask_jwt_extended import jwt_required

from sqlalchemy import desc

claim_audit_tile_bp = Blueprint(
    "claim_audit_tile_bp",
    __name__,
    url_prefix="/cockpit/tiles/claim_audit",
)


def get_claim_audit_tile(limit: int = 50) -> Dict[str, Any]:
    """Return grounded EvidenceClaims with artifact provenance metadata."""
    claims = (
        EvidenceClaim.query.order_by(desc(EvidenceClaim.created_at))
        .limit(limit)
        .all()
    )
    items: List[Dict[str, Any]] = []
    low_confidence = 0

    for c in claims:
        if c.confidence < 0.8:
            low_confidence += 1
        items.append(
            {
                "id": c.id,
                "bundle_id": c.bundle_id,
                "artifact_id": c.artifact_id,
                "subject": c.subject,
                "predicate": c.predicate,
                "value_text": c.value_text,
                "numeric_value": (
                    str(c.numeric_value)
                    if c.numeric_value is not None
                    else None
                ),
                "locator": c.locator,
                "confidence": c.confidence,
            }
        )

    return {
        "tile": "claim_audit_tile",
        "total_claims": EvidenceClaim.query.count(),
        "low_confidence_in_window": low_confidence,
        "claims": items,
    }


@claim_audit_tile_bp.route("/", methods=["GET"])
@jwt_required()
def claim_audit_tile() -> Any:
    """HTTP endpoint exposing EvidenceClaim audit metrics to Cockpit."""
    return jsonify(get_claim_audit_tile())
