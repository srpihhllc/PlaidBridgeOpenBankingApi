# =============================================================================
# FILE: app/models/evidence.py
# DESCRIPTION: Platform-wide Financial Cortex Evidence Plane primitives:
#              EvidenceArtifact, EvidenceClaim, and EvidenceBundle.
#
# HARDENING:
#   - Prevent automatic deletion of claims when an artifact is deleted.
#   - Delegate artifact deletion restrictions to the database.
#   - Fail closed when evidence integrity cannot be verified.
#   - Preserve existing database schema and bundle seal compatibility.
# =============================================================================

from __future__ import annotations

import hashlib
import json
import re
import uuid

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

from app.extensions import db


Model: Any = db.Model


# =============================================================================
# SHARED HELPERS
# =============================================================================


def _uuid_str() -> str:
    """Generate a UUID string compatible with VARCHAR(36)."""
    return str(uuid.uuid4())


def compute_sha256(payload: Any) -> str:
    """
    Compute canonical SHA-256 hex digest for bytes, strings, or JSON.

    Existing serialization behavior is preserved for compatibility
    with previously generated artifact hashes and bundle seals.
    """
    if isinstance(payload, bytes):
        raw = payload

    elif isinstance(payload, str):
        raw = payload.encode("utf-8")

    else:
        raw = json.dumps(
            payload,
            sort_keys=True,
            default=str,
        ).encode("utf-8")

    return hashlib.sha256(raw).hexdigest()


# =============================================================================
# EVIDENCE ARTIFACT
# =============================================================================


class EvidenceArtifact(Model):
    """
    Content-addressed source record ingested into Financial Cortex.

    Each artifact stores a SHA-256 digest used to verify that its
    stored payload has not changed.

    Evidence claims referencing an artifact must not be
    automatically deleted when the artifact is removed.
    """

    __tablename__ = "evidence_artifacts"

    id: str = db.Column(
        db.String(36),
        primary_key=True,
        default=_uuid_str,
    )

    trace_id: str = db.Column(
        db.String(128),
        nullable=False,
        index=True,
    )

    user_id: Optional[str] = db.Column(
        db.String(36),
        db.ForeignKey(
            "users.id",
            ondelete="SET NULL",
        ),
        nullable=True,
        index=True,
    )

    source_type: str = db.Column(
        db.String(64),
        nullable=False,
    )

    source_uri: str = db.Column(
        db.String(512),
        nullable=False,
    )

    content_sha256: str = db.Column(
        db.String(64),
        nullable=False,
        unique=True,
        index=True,
    )

    raw_payload: Optional[str] = db.Column(
        db.Text,
        nullable=True,
    )

    meta_json: Optional[str] = db.Column(
        db.Text,
        nullable=True,
    )

    created_at: datetime = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # -------------------------------------------------------------------------
    # Evidence retention relationship
    # -------------------------------------------------------------------------

    claims = db.relationship(
        "EvidenceClaim",
        back_populates="artifact",
        cascade="save-update, merge",
        passive_deletes="all",
    )

    # -------------------------------------------------------------------------
    # Evidence integrity verification
    # -------------------------------------------------------------------------

    def verify_integrity(self) -> bool:
        """
        Verify that the stored evidence payload matches its SHA-256 digest.

        Fail closed when:
            - The raw payload is missing.
            - The recorded hash is missing.
            - The recorded hash is not a string.
            - The recorded hash is not exactly 64 ASCII hex characters.
            - The computed digest does not match the recorded digest.

        An empty string is acceptable evidence content when its
        SHA-256 digest matches.

        External artifacts without a locally stored raw payload
        require a separate trusted storage-verification mechanism.
        """

        if self.raw_payload is None:
            return False

        recorded_hash = self.content_sha256

        if not isinstance(recorded_hash, str):
            return False

        if re.fullmatch(r"[0-9a-fA-F]{64}", recorded_hash) is None:
            return False

        computed_hash = compute_sha256(self.raw_payload)

        return computed_hash.casefold() == recorded_hash.casefold()

    # -------------------------------------------------------------------------
    # Representation
    # -------------------------------------------------------------------------

    def __repr__(self) -> str:
        return (
            f"<EvidenceArtifact id={self.id} type={self.source_type} "
            f"sha256={self.content_sha256[:12]}>"
        )


# =============================================================================
# EVIDENCE BUNDLE
# =============================================================================


class EvidenceBundle(Model):
    """
    Cryptographically sealed collection of evidence claims.

    Each bundle is associated with a trace identifier and
    an agent action.

    Existing seal serialization remains unchanged to preserve
    compatibility with previously generated bundle digests.
    """

    __tablename__ = "evidence_bundles"

    id: str = db.Column(
        db.String(36),
        primary_key=True,
        default=_uuid_str,
    )

    trace_id: str = db.Column(
        db.String(128),
        nullable=False,
        unique=True,
        index=True,
    )

    agent_name: str = db.Column(
        db.String(64),
        nullable=False,
        index=True,
    )

    intent_action: str = db.Column(
        db.String(128),
        nullable=False,
    )

    status: str = db.Column(
        db.String(32),
        nullable=False,
        default="DRAFT",
        index=True,
    )

    bundle_sha256: Optional[str] = db.Column(
        db.String(64),
        nullable=True,
    )

    sealed_at: Optional[datetime] = db.Column(
        db.DateTime,
        nullable=True,
    )

    created_at: datetime = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # -------------------------------------------------------------------------
    # Bundle relationship
    # -------------------------------------------------------------------------

    claims = db.relationship(
        "EvidenceClaim",
        back_populates="bundle",
        cascade="save-update, merge",
        passive_deletes="all",
        order_by="EvidenceClaim.created_at",
    )

    # -------------------------------------------------------------------------
    # Bundle digest calculation
    # -------------------------------------------------------------------------

    def compute_seal_digest(self) -> str:
        """
        Compute the canonical SHA-256 digest of the bundle.

        Preserves the original claim ordering, numeric formatting,
        and serialization structure.

        This method hashes claim metadata and values. It does not,
        by itself, verify the underlying artifact payloads.
        """

        claim_records: List[Dict[str, Any]] = []

        for c in sorted(
            self.claims,
            key=lambda x: str(x.id),
        ):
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

    # -------------------------------------------------------------------------
    # Bundle sealing
    # -------------------------------------------------------------------------

    def seal(self) -> str:
        """
        Seal the bundle using its canonical SHA-256 digest.

        A bundle containing no claims cannot be sealed.
        """

        if not self.claims:
            raise ValueError(
                "Cannot seal an EvidenceBundle with zero claims."
            )

        self.bundle_sha256 = self.compute_seal_digest()

        self.sealed_at = datetime.now(timezone.utc)

        self.status = "SEALED"

        return self.bundle_sha256

    # -------------------------------------------------------------------------
    # Bundle seal verification
    # -------------------------------------------------------------------------

    def verify_seal(self) -> bool:
        """
        Verify that the stored bundle digest matches the current
        canonical claim data.

        This check does not replace individual artifact integrity
        verification or establish database-level immutability.
        """

        if self.status != "SEALED" or not self.bundle_sha256:
            return False

        return self.compute_seal_digest() == self.bundle_sha256

    # -------------------------------------------------------------------------
    # Representation
    # -------------------------------------------------------------------------

    def __repr__(self) -> str:
        return (
            f"<EvidenceBundle id={self.id} trace_id={self.trace_id} "
            f"status={self.status}>"
        )


# =============================================================================
# EVIDENCE CLAIM
# =============================================================================


class EvidenceClaim(Model):
    """
    Atomic factual assertion grounded in an EvidenceArtifact.

    Every claim belongs to an EvidenceBundle and references
    an EvidenceArtifact.

    The artifact foreign key retains ON DELETE RESTRICT.
    """

    __tablename__ = "evidence_claims"

    id: str = db.Column(
        db.String(36),
        primary_key=True,
        default=_uuid_str,
    )

    bundle_id: str = db.Column(
        db.String(36),
        db.ForeignKey(
            "evidence_bundles.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
        index=True,
    )

    artifact_id: str = db.Column(
        db.String(36),
        db.ForeignKey(
            "evidence_artifacts.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
        index=True,
    )

    subject: str = db.Column(
        db.String(128),
        nullable=False,
    )

    predicate: str = db.Column(
        db.String(128),
        nullable=False,
    )

    value_text: str = db.Column(
        db.Text,
        nullable=False,
    )

    numeric_value: Optional[Decimal] = db.Column(
        db.Numeric(18, 4),
        nullable=True,
    )

    locator: str = db.Column(
        db.String(256),
        nullable=False,
    )

    confidence: float = db.Column(
        db.Float,
        nullable=False,
        default=1.0,
    )

    created_at: datetime = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # -------------------------------------------------------------------------
    # Relationships
    # -------------------------------------------------------------------------

    bundle = db.relationship(
        "EvidenceBundle",
        back_populates="claims",
    )

    artifact = db.relationship(
        "EvidenceArtifact",
        back_populates="claims",
    )

    # -------------------------------------------------------------------------
    # Representation
    # -------------------------------------------------------------------------

    def __repr__(self) -> str:
        return (
            f"<EvidenceClaim id={self.id} {self.subject}."
            f"{self.predicate}={self.value_text[:24]}>"
        )
