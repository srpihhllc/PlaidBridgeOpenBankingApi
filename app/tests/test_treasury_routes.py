# /home/srpihhllc/PlaidBridgeOpenBankingApi/app/tests/test_treasury_routes.py

from unittest.mock import patch

import pytest
from flask_jwt_extended import create_access_token

from app.models.user import User

TREASURY_PREFIX = "/api/v1/treasury"


@pytest.fixture
def admin_headers(app, db_session):
    admin = db_session.query(User).filter_by(email="fixture_admin@example.com").first()
    if not admin:
        admin = User(
            username="fixture_admin",
            email="fixture_admin@example.com",
            role="admin",
            is_admin=True,
            is_approved=True,
        )
        admin.set_password("TestPass123!")
        db_session.add(admin)
        db_session.commit()
    with app.app_context():
        token = create_access_token(
            identity=str(admin.id),
            additional_claims={"role": "admin", "roles": ["admin"]},
        )
    return {"Authorization": f"Bearer {token}"}


@patch("app.routes.treasury_routes.suspend_card", return_value=True)
def test_suspend_card_success(mock_suspend, client, admin_headers):
    response = client.post(f"{TREASURY_PREFIX}/cards/card-123/suspend", headers=admin_headers)

    assert response.status_code == 200
    assert response.get_json() == {
        "status": "success",
        "message": "Card card-123 suspended.",
    }
    mock_suspend.assert_called_once_with("card-123")


@patch("app.routes.treasury_routes.suspend_card", return_value=False)
def test_suspend_card_failure(mock_suspend, client, admin_headers):
    response = client.post(f"{TREASURY_PREFIX}/cards/card-123/suspend", headers=admin_headers)

    assert response.status_code == 400
    assert response.get_json() == {
        "status": "error",
        "message": "Failed to suspend card card-123.",
    }
    mock_suspend.assert_called_once_with("card-123")


@patch(
    "app.routes.treasury_routes.suspend_card",
    side_effect=RuntimeError("card service unavailable"),
)
def test_suspend_card_exception(mock_suspend, client, admin_headers):
    response = client.post(f"{TREASURY_PREFIX}/cards/card-123/suspend", headers=admin_headers)

    assert response.status_code == 500
    assert response.get_json() == {
        "status": "error",
        "message": "card service unavailable",
    }
    mock_suspend.assert_called_once_with("card-123")


@patch("app.routes.treasury_routes.unfreeze_card", return_value=True)
def test_unfreeze_card_success(mock_unfreeze, client, admin_headers):
    response = client.post(f"{TREASURY_PREFIX}/cards/card-123/unfreeze", headers=admin_headers)

    assert response.status_code == 200
    assert response.get_json() == {
        "status": "success",
        "message": "Card card-123 unfrozen.",
    }
    mock_unfreeze.assert_called_once_with("card-123")


@patch("app.routes.treasury_routes.unfreeze_card", return_value=False)
def test_unfreeze_card_failure(mock_unfreeze, client, admin_headers):
    response = client.post(f"{TREASURY_PREFIX}/cards/card-123/unfreeze", headers=admin_headers)

    assert response.status_code == 400
    assert response.get_json() == {
        "status": "error",
        "message": "Failed to unfreeze card card-123.",
    }
    mock_unfreeze.assert_called_once_with("card-123")


@patch(
    "app.routes.treasury_routes.unfreeze_card",
    side_effect=RuntimeError("card service unavailable"),
)
def test_unfreeze_card_exception(mock_unfreeze, client, admin_headers):
    response = client.post(f"{TREASURY_PREFIX}/cards/card-123/unfreeze", headers=admin_headers)

    assert response.status_code == 500
    assert response.get_json() == {
        "status": "error",
        "message": "card service unavailable",
    }
    mock_unfreeze.assert_called_once_with("card-123")
