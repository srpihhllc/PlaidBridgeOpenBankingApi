# =============================================================================
# FILE: app/operator_cortex.py
# DESCRIPTION: Operator Cortex Governance Plane & CitationAndMathVerifier.
#              Enforces No Evidence = No Claim and No Citation = No Approval.
# =============================================================================

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

DEFAULT_REGISTRY_PATH = Path("app/agents/agent_registry.json")


@dataclass
class VerificationResult:
    """Deterministic governance verdict from CitationAndMathVerifier."""

    approved: bool
    reasons: List[str] = field(default_factory=list)
    verified_claim_ids: List[str] = field(default_factory=list)
    bundle_sha256: Optional[str] = None


class CitationAndMathVerifier:
    """Validates EvidenceBundle seal, claim citations, and Decimal math."""

    def __init__(self, tolerance: Optional[Decimal] = None) -> None:
        self.tolerance = (
            tolerance if tolerance is not None else Decimal("0.01")
        )

    def verify_bundle(
        self,
        bundle: Any,
        required_claim_ids: Optional[List[str]] = None,
        expected_totals: Optional[Dict[str, Decimal]] = None,
    ) -> VerificationResult:
        reasons: List[str] = []

        if bundle is None:
            return VerificationResult(
                approved=False, reasons=["Missing EvidenceBundle."]
            )

        if getattr(bundle, "status", None) != "SEALED":
            reasons.append("EvidenceBundle must be SEALED first.")

        if hasattr(bundle, "verify_seal") and not bundle.verify_seal():
            reasons.append(
                "EvidenceBundle SHA-256 seal mismatch or tampered."
            )

        claims = list(getattr(bundle, "claims", []) or [])
        if not claims:
            reasons.append("No Evidence = No Claim: bundle has no claims.")

        claim_map: Dict[str, Any] = {}
        for claim in claims:
            cid = str(getattr(claim, "id", ""))
            claim_map[cid] = claim
            artifact = getattr(claim, "artifact", None)
            locator = str(getattr(claim, "locator", "") or "").strip()

            if artifact is None or not getattr(claim, "artifact_id", None):
                reasons.append(
                    f"No Citation = No Approval: claim {cid} lacks artifact."
                )
            elif (
                hasattr(artifact, "verify_integrity")
                and not artifact.verify_integrity()
            ):
                reasons.append(
                    f"Artifact integrity failure for claim {cid}."
                )

            if not locator:
                reasons.append(
                    f"No Citation = No Approval: claim {cid} lacks locator."
                )

        if required_claim_ids:
            for req_id in required_claim_ids:
                if str(req_id) not in claim_map:
                    reasons.append(
                        f"Missing required cited claim_id: {req_id}"
                    )

        if expected_totals:
            for predicate, expected_val in expected_totals.items():
                matching = [
                    c
                    for c in claims
                    if getattr(c, "predicate", None) == predicate
                    and getattr(c, "numeric_value", None) is not None
                ]
                if not matching:
                    reasons.append(
                        f"Math verification failed: no numeric claim "
                        f"for predicate [{predicate}]."
                    )
                    continue
                try:
                    actual_sum = sum(
                        (Decimal(str(c.numeric_value)) for c in matching),
                        Decimal("0"),
                    )
                    target = Decimal(str(expected_val))
                except (InvalidOperation, ValueError):
                    reasons.append(
                        f"Invalid numeric value for predicate [{predicate}]."
                    )
                    continue

                if abs(actual_sum - target) > self.tolerance:
                    reasons.append(
                        f"Math mismatch on [{predicate}]: "
                        f"claimed {actual_sum} != ledger {target}."
                    )

        return VerificationResult(
            approved=len(reasons) == 0,
            reasons=reasons,
            verified_claim_ids=list(claim_map.keys()),
            bundle_sha256=getattr(bundle, "bundle_sha256", None),
        )


class OperatorCortex:
    def __init__(
        self,
        app: Optional[Any] = None,
        registry_path: Path = DEFAULT_REGISTRY_PATH,
    ) -> None:
        self.app = app
        self.is_enabled: bool = False
        self.registry_path = registry_path
        self.verifier = CitationAndMathVerifier()

        if app is not None:
            self.init_app(app)

    def init_app(self, app: Any) -> None:
        self.app = app

        if not hasattr(app, "extensions") or not isinstance(
            app.extensions, dict
        ):
            app.extensions = {}

        app.extensions["operator_cortex"] = self

        self.is_enabled = bool(
            app.config.get("OPERATOR_CORTEX_ENABLED", self.is_enabled)
        )

        if hasattr(app, "logger"):
            app.logger.info("<🧠 OperatorCortex initialized successfully.")
        else:
            logger.info("🧠 OperatorCortex initialized successfully.")

    def status(self) -> dict:
        """Return the detailed status of the subsystem."""
        return {
            "status": "ok",
            "enabled": self.is_enabled,
            "message": "Operator Cortex subsystem placeholder",
        }

    def enable(self) -> None:
        """Enable God-Mode stabilization."""
        self.is_enabled = True

    def disable(self) -> None:
        """Disable God-Mode stabilization."""
        self.is_enabled = False

    def load_agent_registry(self) -> Dict[str, Dict[str, Any]]:
        """Load and validate registered Cortex agent roles and tasks."""
        if not self.registry_path.exists():
            return {}
        data = json.loads(self.registry_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("agent_registry.json must be a JSON object.")
        return data

    def authorize_agent_action(
        self,
        agent_name: str,
        task_name: str,
        bundle: Any,
        required_claim_ids: Optional[List[str]] = None,
        expected_totals: Optional[Dict[str, Decimal]] = None,
    ) -> VerificationResult:
        """Gate agent execution on registry scope + verified EvidenceBundle."""
        registry = self.load_agent_registry()
        spec = registry.get(agent_name)
        if spec is None:
            return VerificationResult(
                approved=False,
                reasons=[f"Unregistered Cortex agent: {agent_name}"],
            )

        allowed_tasks = spec.get("tasks", [])
        if task_name not in allowed_tasks:
            return VerificationResult(
                approved=False,
                reasons=[
                    f"Task [{task_name}] not assigned to agent [{agent_name}]."
                ],
            )

        bundle_agent = getattr(bundle, "agent_name", None)
        if bundle_agent != agent_name:
            return VerificationResult(
                approved=False,
                reasons=[
                    f"EvidenceBundle agent [{bundle_agent}] does not match "
                    f"[{agent_name}]."
                ],
            )

        return self.verifier.verify_bundle(
            bundle=bundle,
            required_claim_ids=required_claim_ids,
            expected_totals=expected_totals,
        )


if __name__ == "__main__":
    cortex_instance = OperatorCortex()
    print("🧠 Testing OperatorCortex directly...")
    print(f"Initial Status: {cortex_instance.status()}")

    cortex_instance.enable()
    print(f"After Enable:   {cortex_instance.status()}")

    cortex_instance.disable()
    print(f"After Disable:  {cortex_instance.status()}")
