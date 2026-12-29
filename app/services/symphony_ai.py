# =============================================================================
# FILE: app/services/symphony_ai.py
# DESCRIPTION: Cockpit-grade Orchestration Cortex gated by OperatorCortex.
# =============================================================================

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from app.agents.banking_tools import FINANCIAL_CORTEX_TOOLS
from app.operator_cortex import OperatorCortex, VerificationResult
from app.services.bank_simulator import BankSimulator
from app.services.polsia_memory import PolsiaMemoryStore
from app.utils.redis_utils import get_redis_client

from flask import current_app

from google import genai
from google.genai import types


SYSTEM_INSTRUCTION = """
You are the master executive brain of a cockpit-grade open-banking
orchestration network. You possess expert-level knowledge of credit
architecture, grant procurement, and regulatory compliance (FCRA, FDCPA).
Your objective: evaluate financial interactions, inspect contracts for
predatory patterns, and enforce state-driven account security protocols.
"""


class SymphonyAI:
    def __init__(self, cortex: OperatorCortex | None = None) -> None:
        self.model_id = os.getenv("GEMINI_MODEL_ID", "gemini-4-hydrogen")
        self.client = self._build_genai_client()
        self.cortex = cortex or OperatorCortex()
        self.simulator = BankSimulator()
        self.redis = get_redis_client()
        self.polsia_memory = PolsiaMemoryStore()

    @staticmethod
    def _build_genai_client() -> Any:
        api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if not api_key:
            return None
        return genai.Client(api_key=api_key)

    def dispatch_governed_agent_task(
        self,
        agent_name: str,
        task_name: str,
        payload: dict[str, Any],
        evidence_bundle: Any,
        subscriber_id: str | None = None,
        required_claim_ids: list[str] | None = None,
        expected_totals: dict[str, Decimal] | None = None,
    ) -> dict[str, Any]:
        """Gate domain agent execution on OperatorCortex EvidenceBundle."""
        verdict: VerificationResult = self.cortex.authorize_agent_action(
            agent_name=agent_name,
            task_name=task_name,
            bundle=evidence_bundle,
            required_claim_ids=required_claim_ids,
            expected_totals=expected_totals,
        )

        if not verdict.approved:
            blocked_result: dict[str, Any] = {
                "status": "BLOCKED_BY_OPERATOR_CORTEX",
                "agent_name": agent_name,
                "task_name": task_name,
                "reasons": verdict.reasons,
                "bundle_sha256": verdict.bundle_sha256,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            self._log_orchestration_event(
                subscriber_id,
                f"{agent_name}:{task_name}",
                blocked_result,
            )
            return blocked_result

        sim_payload = {
            "action": task_name,
            "data": payload,
            "evidence_bundle_sha256": verdict.bundle_sha256,
            "verified_claim_ids": verdict.verified_claim_ids,
        }
        simulator_state = self.simulator.apply(
            agent_name=agent_name,
            payload=sim_payload,
            subscriber_id=subscriber_id,
        )

        approved_result: dict[str, Any] = {
            "status": "GOVERNED_EXECUTION_COMPLETE",
            "agent_name": agent_name,
            "task_name": task_name,
            "bundle_sha256": verdict.bundle_sha256,
            "verified_claim_ids": verdict.verified_claim_ids,
            "simulator_state": simulator_state,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        self._log_orchestration_event(
            subscriber_id,
            f"{agent_name}:{task_name}",
            approved_result,
        )
        return approved_result

    def run(
        self,
        instruction: str,
        user_id: str | None = None,
        evidence_bundle: Any = None,
        require_evidence: bool = False,
    ) -> dict[str, Any]:
        """Compatibility alias for route callers passing user_id."""
        return self.execute_instruction(
            instruction=instruction,
            subscriber_id=user_id,
            evidence_bundle=evidence_bundle,
            require_evidence=require_evidence,
        )

    def execute_instruction(
        self,
        instruction: str,
        subscriber_id: str | None = None,
        evidence_bundle: Any = None,
        require_evidence: bool = False,
        required_claim_ids: list[str] | None = None,
        expected_totals: dict[str, Decimal] | None = None,
    ) -> dict[str, Any]:
        """Route an instruction through Gemini and enforce EvidencePlane."""
        current_app.logger.info(
            "□ [SYMPHONY_AI] Processing: %s...",
            instruction[:50],
        )

        if self.client is None:
            return {
                "status": "LLM_UNCONFIGURED",
                "message": "GEMINI_API_KEY is not configured in environment.",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

        try:
            config = types.GenerateContentConfig(
                system_instruction=(
                    SYSTEM_INSTRUCTION
                    + self.polsia_memory.format_prompt_context()
                ),
                tools=FINANCIAL_CORTEX_TOOLS,
                temperature=0.1,
            )

            response = self.client.models.generate_content(
                model=self.model_id,
                contents=instruction,
                config=config,
            )

            if response.function_calls:
                function_call = response.function_calls[0]
                tool_name = str(function_call.name or "")
                tool_args = dict(function_call.args or {})

                if require_evidence or evidence_bundle is not None:
                    verdict = self.cortex.verifier.verify_bundle(
                        bundle=evidence_bundle,
                        required_claim_ids=required_claim_ids,
                        expected_totals=expected_totals,
                    )
                    if not verdict.approved:
                        blocked: dict[str, Any] = {
                            "status": "BLOCKED_BY_OPERATOR_CORTEX",
                            "tool_requested": tool_name,
                            "reasons": verdict.reasons,
                            "timestamp": (
                                datetime.now(timezone.utc).isoformat()
                            ),
                        }
                        self._log_orchestration_event(
                            subscriber_id,
                            instruction,
                            blocked,
                        )
                        return blocked

                current_app.logger.warning(
                    "🚨 [CORTEX_INTENT] Gemini envoked enforcement tool: %s",
                    tool_name,
                )

                effective_subscriber_id = subscriber_id or tool_args.get(
                    "subscriber_id"
                )

                simulator_result = self.simulator.apply(
                    agent_name="Gemini_Cortex",
                    payload={
                        "action": tool_name,
                        "data": tool_args,
                    },
                    subscriber_id=effective_subscriber_id,
                )

                final_result: dict[str, Any] = {
                    "status": "ENFORCEMENT_TRIGGERED",
                    "tool_executed": tool_name,
                    "simulator_state": simulator_result,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }

                self._log_orchestration_event(
                    effective_subscriber_id,
                    instruction,
                    final_result,
                )
                return final_result

            final_result = {
                "status": "CORTEX_ANALYSIS_COMPLETE",
                "ai_response": response.text,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

            self._log_orchestration_event(
                subscriber_id,
                instruction,
                final_result,
            )
            return final_result

        except Exception as exc:
            current_app.logger.error(
                "🚨 [CORTEX_CRITICAL_FAILURE]: %s",
                str(exc),
            )
            return {
                "status": "ERROR",
                "message": str(exc),
            }

    def _log_orchestration_event(
        self,
        subscriber_id: str | None,
        instruction: str,
        result: dict[str, Any],
    ) -> None:
        """Write orchestration telemetry to Redis."""
        if not self.redis:
            return

        trace_key = (
            f"symphony_tracer:{datetime.now(timezone.utc).timestamp()}"
        )
        payload = {
            "subscriber_id": subscriber_id or "ANONYMOUS",
            "instruction": instruction,
            "outcome": result,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        self.redis.setex(
            trace_key,
            86400 * 30,
            json.dumps(payload),
        )
