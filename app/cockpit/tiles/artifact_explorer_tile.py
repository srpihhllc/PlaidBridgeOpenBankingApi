# =============================================================================
# FILE: app/cockpit/tiles/artifact_explorer_tile.py
# DESCRIPTION: Cockpit tile inspecting EvidenceArtifacts and SHA-256 digests.
# =============================================================================

from __future__ import annotations

from typing import Any, Dict, List

from app.models.evidence import EvidenceArtifact

from flask import Blueprint, jsonify
from flask_jwt_extended import jwt_required

from sqlalchemy import desc

artifact_explorer_tile_bp = Blueprint(
    "artifact_explorer_tile_bp",
    __name__,
    url_prefix="/cockpit/tiles/artifact_explorer",
)


def get_artifact_explorer_tile(limit: int = 50) -> Dict[str, Any]:
    """Return ingested EvidenceArtifacts, integrity status, and orphans."""
    artifacts = (
        EvidenceArtifact.query.order_by(desc(EvidenceArtifact.created_at))
        .limit(limit)
        .all()
    )
    orphan_count = EvidenceArtifact.query.filter(
        ~EvidenceArtifact.claims.any()
    ).count()
    items: List[Dict[str, Any]] = []
    invalid_count = 0

    for a in artifacts:
        integrity_ok = a.verify_integrity()
        if not integrity_ok:
            invalid_count += 1
        items.append(
            {
                "id": a.id,
                "trace_id": a.trace_id,
                "source_type": a.source_type,
                "source_uri": a.source_uri,
                "content_sha256": a.content_sha256,
                "claim_count": len(a.claims),
                "integrity_ok": integrity_ok,
                "created_at": (
                    a.created_at.isoformat() if a.created_at else None
                ),
            }
        )

    return {
        "tile": "artifact_explorer_tile",
        "total_artifacts": EvidenceArtifact.query.count(),
        "orphan_artifacts": orphan_count,
        "invalid_in_window": invalid_count,
        "artifacts": items,
    }


@artifact_explorer_tile_bp.route("/", methods=["GET"])
@jwt_required()
def artifact_explorer_tile() -> Any:
    """HTTP endpoint exposing EvidenceArtifact integrity telemetry."""
    return jsonify(get_artifact_explorer_tile())
