from decimal import Decimal, InvalidOperation

from typing import Any



from sqlalchemy import or_, select



from app.models.bank_account import BankAccount

from app.models.bank_transaction import BankTransaction





def owned_account_ids_subquery(user_id: str):

    return select(BankAccount.id).where(BankAccount.user_id == str(user_id))





def user_owned_account_id_set(user_id: str) -> set[int]:

    rows = (

        BankAccount.query.filter_by(user_id=str(user_id))

        .with_entities(BankAccount.id)

        .all()

    )

    return {int(row.id) for row in rows}





def user_transactions_query(user_id: str):

    """Transactions where user_id owns either side of the transfer (fails closed to empty when none)."""

    owned = owned_account_ids_subquery(user_id)

    return BankTransaction.query.filter(

        or_(

            BankTransaction.from_account_id.in_(owned),

            BankTransaction.to_account_id.in_(owned),

        )

    )





def get_user_transaction(user_id: str, transaction_id: int) -> BankTransaction | None:

    return (

        user_transactions_query(user_id)

        .filter(BankTransaction.id == transaction_id)

        .first()

    )





def _format_decimal_amount(raw_amount: Any) -> str:

    if raw_amount is None:

        return "0.00"

    try:

        return f"{abs(Decimal(str(raw_amount))):.2f}"

    except (InvalidOperation, TypeError, ValueError):

        return "0.00"





def serialize_mobile_transaction(

    txn: BankTransaction,

    owned_account_ids: set[int],

) -> dict[str, Any]:

    """Serialize only safe, non-rail fields for mobile clients without inventing missing timestamps/labels."""

    is_incoming = (

        txn.to_account_id in owned_account_ids

        and txn.from_account_id not in owned_account_ids

    )

    created_at = txn.timestamp.isoformat() if getattr(txn, "timestamp", None) else None

    label_source = txn.payment_channel or txn.txn_type or txn.method

    recipient_name = label_source.upper() if label_source else None

    desc_parts = [p for p in (txn.txn_type, txn.method) if p]

    description = " via ".join(desc_parts) if desc_parts else None

    return {

        "id": txn.id,

        "transactionType": "deposit" if is_incoming else "payment",

        "amount": _format_decimal_amount(txn.amount),

        "recipientName": recipient_name,

        "description": description,

        "status": "completed",

        "createdAt": created_at,

    }

