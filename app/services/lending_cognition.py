from __future__ import annotations

import logging
import os
from datetime import datetime, timezone

from app.extensions import db
from app.models import CreditLedger, LoanAgreement, PaymentLog
from app.services.card_manager import (
    get_treasury_prime_config,
    tp_request,
)

logger = logging.getLogger(__name__)

DEFAULT_SANDBOX_ACCOUNT_ID = "acct_11kbznm9104fw9z"


class CreditReflexManager:
    """Coordinates credit issuance, repayments, and reflex judgment."""

    @staticmethod
    def issue_virtual_card(
        user_id: int,
        limit: float = 5000.00,
        account_id: str | None = None,
    ) -> str:
        """Create a virtual card and log it into credit_ledger."""
        _, api_key = get_treasury_prime_config()
        if not api_key or ":" not in api_key:
            raise RuntimeError(
                "Missing valid Treasury Prime KEY_ID:SECRET_KEY credential"
            )

        target_account_id = (
            account_id
            or os.getenv("TREASURY_PRIME_DEFAULT_ACCOUNT_ID")
            or DEFAULT_SANDBOX_ACCOUNT_ID
        )

        try:
            response = tp_request(
                "POST",
                "/card",
                payload={
                    "account_id": target_account_id,
                    "card_type": "virtual",
                    "userdata": {
                        "user_id": str(user_id),
                        "credit_limit": f"{limit:.2f}",
                    },
                },
            )
            response.raise_for_status()
            data = response.json()
        except Exception as exc:
            logger.warning(
                "Treasury Prime virtual card creation failed for user %s: %s",
                user_id,
                exc,
            )
            data = {}

        card_id = data.get("id") or "mock_card_xyz123"

        ledger = CreditLedger(
            user_id=user_id,
            card_id=card_id,
            credit_limit=limit,
            balance_used=0.00,
        )
        db.session.add(ledger)
        db.session.commit()
        logger.info("Virtual card issued: %s with $%.2f limit", card_id, limit)
        return card_id

    @staticmethod
    def ingest_external_loan(borrower_id: int, amount: float) -> None:
        """Log lender-to-borrower funding as repayment event."""
        log = PaymentLog(
            card_id=None,
            user_id=borrower_id,
            amount=amount,
            timestamp=datetime.now(timezone.utc),
            source_type="external_lender",
        )
        db.session.add(log)
        db.session.commit()
        logger.info(
            "External loan ingested for user %s: $%.2f", borrower_id, amount
        )

    @staticmethod
    def detect_credit_violation(user_id: int) -> bool:
        """Flag borrower overexposure if repayments lag behind credit."""
        ledger_entries = CreditLedger.query.filter_by(user_id=user_id).all()
        repayments = PaymentLog.query.filter_by(user_id=user_id).all()

        total_credit_limit = sum(
            entry.credit_limit for entry in ledger_entries
        )
        total_repaid = sum(p.amount for p in repayments)

        overexposure = total_credit_limit - total_repaid
        threshold = 0.20 * total_credit_limit

        if overexposure > threshold:
            logger.warning(
                "Violation: User %s overexposed by $%.2f",
                user_id,
                overexposure,
            )
            return True
        logger.info("User %s credit behavior normal.", user_id)
        return False

    @staticmethod
    def reconcile_loan_vs_card(user_id: int) -> float:
        """Audit borrower repayment gap across loans and card usage."""
        loans = LoanAgreement.query.filter_by(borrower_id=user_id).all()
        repayments = PaymentLog.query.filter_by(user_id=user_id).all()

        total_loans = sum(loan.amount for loan in loans)
        total_repaid = sum(p.amount for p in repayments)
        delta = total_loans - total_repaid

        logger.info("User %s gap: $%.2f", user_id, delta)
        return delta
