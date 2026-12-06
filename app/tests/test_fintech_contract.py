from flask_jwt_extended import create_access_token



from app.extensions import db

from app.models.bank_account import BankAccount

from app.models.bank_transaction import BankTransaction



EXPECTED_TXN_KEYS = {

    "id",

    "transactionType",

    "amount",

    "recipientName",

    "description",

    "status",

    "createdAt",

}





def _auth_for(app, user):

    with app.app_context():

        token = create_access_token(identity=str(user.id))

    return {"Authorization": f"Bearer {token}"}





def test_fintech_transactions_contract_and_ownership(app, client, user_factory):

    sender = user_factory(username="fintech_sender", role="subscriber")

    recipient = user_factory(username="fintech_recipient", role="subscriber")

    outsider = user_factory(username="fintech_outsider", role="subscriber")



    with app.app_context():

        sender_acct = BankAccount(

            user_id=str(sender.id),

            account_type="checking",

            account_number="CHK-CONTRACT-SENDER",

            balance=500.0,

        )

        recipient_acct = BankAccount(

            user_id=str(recipient.id),

            account_type="checking",

            account_number="CHK-CONTRACT-RECIP",

            balance=100.0,

        )

        db.session.add_all([sender_acct, recipient_acct])

        db.session.flush()

        txn = BankTransaction(

            from_account_id=sender_acct.id,

            to_account_id=recipient_acct.id,

            amount=42.5,

            txn_type="ach",

            method="online",

            payment_channel="ACH",

            ach_trace_number="SECRET-TRACE-999",

            originating_routing="021000021",

        )

        db.session.add(txn)

        db.session.commit()

        txn_id = txn.id



    sender_headers = _auth_for(app, sender)

    recipient_headers = _auth_for(app, recipient)

    outsider_headers = _auth_for(app, outsider)



    res = client.get("/api/v1/fintech/transactions", headers=sender_headers)

    assert res.status_code == 200

    body = res.get_json()

    assert body["status"] == "success"

    assert len(body["transactions"]) == 1

    item = body["transactions"][0]

    assert set(item.keys()) == EXPECTED_TXN_KEYS

    assert item["transactionType"] == "payment"

    assert item["amount"] == "42.50"

    assert "ach_trace_number" not in item

    assert "originating_routing" not in item



    recip_res = client.get("/api/v1/fintech/transactions", headers=recipient_headers)

    assert recip_res.status_code == 200

    recip_items = recip_res.get_json()["transactions"]

    assert len(recip_items) == 1

    assert recip_items[0]["transactionType"] == "deposit"



    outsider_list = client.get("/api/v1/fintech/transactions", headers=outsider_headers)

    assert outsider_list.status_code == 200

    assert outsider_list.get_json()["transactions"] == []



    outsider_detail = client.get(f"/api/v1/fintech/transactions/{txn_id}", headers=outsider_headers)

    assert outsider_detail.status_code == 404





def test_fintech_preferences_contract(client, auth_headers):

    res = client.get("/api/v1/fintech/preferences", headers=auth_headers)

    assert res.status_code == 200

    body = res.get_json()

    assert body["status"] == "success"

    assert set(body["preferences"].keys()) == {

        "theme",

        "language",

        "notificationsEnabled",

        "biometricEnabled",

        "twoFactorEnabled",

    }

