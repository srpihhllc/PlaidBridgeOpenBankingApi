# =============================================================================
# FILE: app/models/evidence.py
# DESCRIPTION: Platform-wide Financial Cortex Evidence Plane primitives:
#              EvidenceArtifact, EvidenceClaim, and EvidenceBundle.
# =============================================================================

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

from app.extensions import db

Model: Any = db.Model


def _uuid_str() -> str:
    return str(uuid.uuid4())


def compute_sha256(payload: Any) -> str:
    """Compute canonical SHA-256 hex digest for bytes, str, or JSON."""
    if isinstance(payload, bytes):
        raw = payload
    elif isinstance(payload, str):
        raw = payload.encode("utf-8")
    else:
        raw = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class EvidenceArtifact(Model):
    """Immutable, content-addressed source record ingested into Cortex."""

    __tablename__ = "evidence_artifacts"

    id: str = db.Column(db.String(36), primary_key=True, default=_uuid_str)
    trace_id: str = db.Column(db.String(128), nullable=False, index=True)
    user_id: Optional[str] = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    source_type: str = db.Column(db.String(64), nullable=False)
    source_uri: str = db.Column(db.String(512), nullable=False)
    content_sha256: str = db.Column(
        db.String(64), nullable=False, unique=True, index=True
    )
    raw_payload: Optional[str] = db.Column(db.Text, nullable=True)
    meta_json: Optional[str] = db.Column(db.Text, nullable=True)
    created_at: datetime = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )

    claims = db.relationship(
        "EvidenceClaim",
        back_populates="artifact",
        cascade="all, delete-orphan",
    )

    def verify_integrity(self) -> bool:
        if self.raw_payload is None:
            return bool(self.content_sha256)
        return compute_sha256(self.raw_payload) == self.content_sha256

    def __repr__(self) -> str:
        return (
            f"<EvidenceArtifact id={self.id} type={self.source_type} "
            f"sha256={self.content_sha256[:12]}>"
        )


class EvidenceBundle(Model):
    """Cryptographically sealed collection of claims bound to trace_id."""

    __tablename__ = "evidence_bundles"

    id: str = db.Column(db.String(36), primary_key=True, default=_uuid_str)
    trace_id: str = db.Column(
        db.String(128), nullable=False, unique=True, index=True
    )
    agent_name: str = db.Column(db.String(64), nullable=False, index=True)
    intent_action: str = db.Column(db.String(128), nullable=False)
    status: str = db.Column(
        db.String(32), nullable=False, default="DRAFT", index=True
    )
    bundle_sha256: Optional[str] = db.Column(db.String(64), nullable=True)
    sealed_at: Optional[datetime] = db.Column(db.DateTime, nullable=True)
    created_at: datetime = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )

    claims = db.relationship(
        "EvidenceClaim",
        back_populates="bundle",
        cascade="all, delete-orphan",
        order_by="EvidenceClaim.created_at",
    )

    def compute_seal_digest(self) -> str:
        claim_records: List[Dict[str, Any]] = []
        for c in sorted(self.claims, key=lambda x: str(x.id)):
            claim_records.append(
                {
                    "id": c.id,
                    "artifact_id": c.artifact_id,
                    "subject": c.subject,
                    "predicate": c.predicate,
                    "value_text": c.value_text,
                    "numeric_value": (
                        str(
                            Decimal(str(c.numeric_value)).quantize(
                                Decimal("0.0001")
                            )
                        )
                        if c.numeric_value is not None
                        else None
                    ),
                    "locator": c.locator,
                }
            )
        canonical = {
            "bundle_id": self.id,
            "trace_id": self.trace_id,
            "agent_name": self.agent_name,
            "intent_action": self.intent_action,
            "claims": claim_records,
        }
        return compute_sha256(canonical)

    def seal(self) -> str:
        if not self.claims:
            raise ValueError("Cannot seal an EvidenceBundle with zero claims.")
        self.bundle_sha256 = self.compute_seal_digest()
        self.sealed_at = datetime.now(timezone.utc)
        self.status = "SEALED"
        return self.bundle_sha256

    def verify_seal(self) -> bool:
        if self.status != "SEALED" or not self.bundle_sha256:
            return False
        return self.compute_seal_digest() == self.bundle_sha256

    def __repr__(self) -> str:
        return (
            f"<EvidenceBundle id={self.id} trace_id={self.trace_id} "
            f"status={self.status}>"
        )


class EvidenceClaim(Model):
    """Atomic factual assertion grounded in an EvidenceArtifact."""

    __tablename__ = "evidence_claims"

    id: str = db.Column(db.String(36), primary_key=True, default=_uuid_str)
    bundle_id: str = db.Column(
        db.String(36),
        db.ForeignKey("evidence_bundles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    artifact_id: str = db.Column(
        db.String(36),
        db.ForeignKey("evidence_artifacts.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    subject: str = db.Column(db.String(128), nullable=False)
    predicate: str = db.Column(db.String(128), nullable=False)
    value_text: str = db.Column(db.Text, nullable=False)
    numeric_value: Optional[Decimal] = db.Column(
        db.Numeric(18, 4), nullable=True
    )
    locator: str = db.Column(db.String(256), nullable=False)
    confidence: float = db.Column(db.Float, nullable=False, default=1.0)
    created_at: datetime = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )

    bundle = db.relationship("EvidenceBundle", back_populates="claims")
    artifact = db.relationship("EvidenceArtifact", back_populates="claims")

    def __repr__(self) -> str:
        return (
            f"<EvidenceClaim id={self.id} {self.subject}."
            f"{self.predicate}={self.value_text[:24]}>"
        )
