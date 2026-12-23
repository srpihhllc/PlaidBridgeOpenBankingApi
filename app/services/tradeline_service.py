# =============================================================================
# FILE: app/services/tradeline_service.py
# DESCRIPTION: Service layer for tradeline operations. Provides retrieval
#              and update helpers for tradeline records. Cockpit-grade with
#              error handling, logging, and DB safety.
# =============================================================================

import logging
from typing import Any

from app.models import Tradeline, db

logger = logging.getLogger(__name__)

ALLOWED_TRADELINE_FIELDS = frozenset({
    "vendor_name",
    "tradeline_type",
    "credit_limit",
    "annual_fee",
    "reports_to",
    "terms_url",
    "status",
})


def get_tradeline_details(tradeline_id: int) -> dict[str, Any] | None:
    """
    Retrieve details for a given tradeline.

    Args:
        tradeline_id (int): The ID of the tradeline.

    Returns:
        dict | None: Tradeline details as a dictionary, or None if not found/error.
    """
    try:
        tradeline = Tradeline.query.get(tradeline_id)
        if not tradeline:
            logger.warning(
                f"[get_tradeline_details] Tradeline {tradeline_id} not found."
            )
            return None

        return {
            "id": tradeline.id,
            "user_id": tradeline.user_id,
            "vendor_name": tradeline.vendor_name,
            "tradeline_type": tradeline.tradeline_type,
            "credit_limit": tradeline.credit_limit,
            "annual_fee": tradeline.annual_fee,
            "reports_to": tradeline.reports_to,
            "terms_url": tradeline.terms_url,
            "status": tradeline.status,
        }
    except Exception as e:
        logger.error(
            f"[get_tradeline_details] Failed to fetch tradeline {tradeline_id}: {e}",
            exc_info=True,
        )
        return None


def update_tradeline(
    tradeline_id: int,
    updates: dict[str, Any],
    owner_user_id: str | None = None,
) -> bool:
    """
    Update a tradeline record with allowlisted fields only.

    Args:
        tradeline_id (int): The ID of the tradeline to update.
        updates (dict): Dictionary of fields to update.
        owner_user_id (str | None): Optional user ID to enforce ownership.

    Returns:
        bool: True if update succeeded, False otherwise.
    """
    try:
        tradeline = Tradeline.query.get(tradeline_id)
        if not tradeline:
            logger.warning(
                f"[update_tradeline] Tradeline {tradeline_id} not found for update."
            )
            return False

        if owner_user_id is not None and str(tradeline.user_id) != str(owner_user_id):
            logger.warning(
                f"[update_tradeline] Unauthorized update attempt on tradeline "
                f"{tradeline_id} by user {owner_user_id}."
            )
            return False

        updated_fields = []
        ignored_fields = []

        for field, value in updates.items():
            if field in ALLOWED_TRADELINE_FIELDS:
                setattr(tradeline, field, value)
                updated_fields.append(field)
            else:
                ignored_fields.append(field)

        db.session.commit()

        logger.info(
            f"[update_tradeline] Tradeline {tradeline_id} updated successfully. "
            f"Updated fields: {updated_fields or 'none'}. Ignored fields: "
            f"{ignored_fields or 'none'}."
        )
        return True

    except Exception as e:
        db.session.rollback()
        logger.error(
            f"[update_tradeline] Failed to update tradeline {tradeline_id}: {e}",
            exc_info=True,
        )
        return False