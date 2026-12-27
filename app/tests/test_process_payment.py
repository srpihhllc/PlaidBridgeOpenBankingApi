
# /home/srpihhllc/PlaidBridgeOpenBankingApi/app/tests/test_process_payment.py



import pytest

from unittest.mock import patch



from app import create_app

from app.extensions import db

from app.models.credit_ledger import CreditLedger





@pytest.fixture

def app():

    app = create_app()

    app.config.update(

        TESTING=True,

        WTF_CSRF_ENABLED=False,

        LOGIN_DISABLED=True,

    )

    with app.app_context():

        db.create_all()

        yield app

        db.session.remove()





@pytest.fixture

def client(app):

    return app.test_client()





def _seed_ledger(app, card_id, balance_used, credit_limit, suspended, user_id=1):

    with app.app_context():

        db.session.query(CreditLedger).filter_by(card_id=card_id).delete()

        ledger = CreditLedger(

            user_id=user_id,

            card_id=card_id,

            balance_used=balance_used,

            credit_limit=credit_limit,

            suspended=suspended,

        )

        db.session.add(ledger)

        db.session.commit()





def test_process_payment_unfreezes_at_threshold(app, client):

    _seed_ledger(app, "card_unfreeze_ok", balance_used=950.0, credit_limit=1000.0, suspended=True)

    with patch("app.blueprints.admin_ui_routes.unfreeze_card", return_value=True) as mock_unfreeze:

        resp = client.post(

            "/admin/payment_processor",

            data={"card_id": "card_unfreeze_ok", "amount": "50"},

            follow_redirects=False,

        )

    assert resp.status_code == 302

    mock_unfreeze.assert_called_once_with("card_unfreeze_ok")

    with app.app_context():

        row = db.session.query(CreditLedger).filter_by(card_id="card_unfreeze_ok").one()

        assert row.balance_used == 900.0

        assert row.suspended is False





def test_process_payment_rolls_back_when_unfreeze_fails(app, client):

    _seed_ledger(app, "card_unfreeze_fail", balance_used=950.0, credit_limit=1000.0, suspended=True)

    with patch("app.blueprints.admin_ui_routes.unfreeze_card", return_value=False) as mock_unfreeze:

        resp = client.post(

            "/admin/payment_processor",

            data={"card_id": "card_unfreeze_fail", "amount": "100"},

            follow_redirects=False,

        )

    assert resp.status_code == 302

    mock_unfreeze.assert_called_once_with("card_unfreeze_fail")

    with app.app_context():

        row = db.session.query(CreditLedger).filter_by(card_id="card_unfreeze_fail").one()

        assert row.balance_used == 950.0

        assert row.suspended is True





def test_process_payment_rolls_back_when_suspend_fails(app, client):

    _seed_ledger(app, "card_suspend_fail", balance_used=980.0, credit_limit=1000.0, suspended=False)

    with patch("app.blueprints.admin_ui_routes.suspend_card", return_value=False) as mock_suspend:

        resp = client.post(

            "/admin/payment_processor",

            data={"card_id": "card_suspend_fail", "amount": "10"},

            follow_redirects=False,

        )

    assert resp.status_code == 302

    mock_suspend.assert_called_once_with("card_suspend_fail")

    with app.app_context():

        row = db.session.query(CreditLedger).filter_by(card_id="card_suspend_fail").one()

        assert row.balance_used == 980.0

        assert row.suspended is False

