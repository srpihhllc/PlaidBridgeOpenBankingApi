# =============================================================================
# FILE: app/cockpit/tiles/evidence_bundle_tile.py
# DESCRIPTION: Cockpit tile for EvidenceBundle seal status and digests.
# =============================================================================

from __future__ import annotations

from typing import Any, Dict, List

from app.models.evidence import EvidenceBundle

from flask import Blueprint, jsonify
from flask_jwt_extended import jwt_required

from sqlalchemy import desc

evidence_bundle_tile_bp = Blueprint(
    "evidence_bundle_tile_bp",
    __name__,
    url_prefix="/cockpit/tiles/evidence_bundles",
)


def get_evidence_bundle_tile(limit: int = 25) -> Dict[str, Any]:
    """Return summary metrics and recent sealed/draft EvidenceBundles."""
    bundles = (
        EvidenceBundle.query.order_by(desc(EvidenceBundle.created_at))
        .limit(limit)
        .all()
    )
    items: List[Dict[str, Any]] = []
    sealed_count = 0
    valid_seals = 0

    for b in bundles:
        is_sealed = b.status == "SEALED"
        seal_valid = b.verify_seal() if is_sealed else False
        if is_sealed:
            sealed_count += 1
        if seal_valid:
            valid_seals += 1
        items.append(
            {
                "id": b.id,
                "trace_id": b.trace_id,
                "agent_name": b.agent_name,
                "intent_action": b.intent_action,
                "status": b.status,
                "claim_count": len(b.claims),
                "bundle_sha256": b.bundle_sha256,
                "seal_valid": seal_valid,
                "sealed_at": (
                    b.sealed_at.isoformat() if b.sealed_at else None
                ),
            }
        )

    return {
        "tile": "evidence_bundle_tile",
        "total_bundles": EvidenceBundle.query.count(),
        "sealed_in_window": sealed_count,
        "valid_seals_in_window": valid_seals,
        "bundles": items,
    }


@evidence_bundle_tile_bp.route("/", methods=["GET"])
@jwt_required()
def evidence_bundle_tile() -> Any:
    """HTTP endpoint exposing EvidenceBundle seal telemetry to Cockpit."""
    return jsonify(get_evidence_bundle_tile())
