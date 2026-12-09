from datetime import datetime, timezone
from decimal import Decimal


from app import create_app
from app.config import TestingConfig
from app.extensions import db
from app.models.borrower_card import BorrowerCard
from app.models.customer_wallet import CustomerWallet
from app.models.lender import Lender
from app.models.loan import LoanApplication
from app.models.user import User
from app.services.mock_shield_service import (
    MockShieldService,
    ShieldSecurityError,
)

import pytest


@pytest.fixture
def shield_ctx():

    app = create_app(config_class=TestingConfig)

    with app.app_context():

        db.create_all()

        lender_user = User(
            id="lender-user-001",
            username="apex_lender",
            email="lender@apex.example.com",
            role="lender",
        )

        lender_user.set_password("StrongPass!123")

        borrower_user = User(
            id="borrower-user-001",
            username="jane_borrower",
            email="jane@borrower.example.com",
            role="subscriber",
        )

        borrower_user.set_password("StrongPass!123")

        db.session.add_all([lender_user, borrower_user])

        db.session.flush()

        lender = Lender(
            user_id=lender_user.id,
            business_name="Apex Capital LLC",
            owner_name="Marcus Vance",
            ssn_or_ein="12-3456789",
            license_number="LIC-TN-9981",
            address="100 Main St, Memphis, TN",
            institution_name="Apex Bank",
            verification_status="pending",
            bank_linked=False,
        )

        db.session.add(lender)

        db.session.commit()

        yield app, lender_user, borrower_user, lender

        db.session.remove()

        db.drop_all()


def test_full_mock_shield_lifecycle(shield_ctx):

    _, lender_user, borrower_user, _ = shield_ctx

    # 1. Unverified lender is blocked before KYC

    with pytest.raises(ShieldSecurityError) as exc_unverified:

        MockShieldService.assert_lender_kyc_verified(lender_user.id)

    assert exc_unverified.value.status_code == 403

    # 2. Verify lender KYC (Photo ID + Phone + Bank Linked)

    verified = MockShieldService.verify_lender_kyc(
        lender_user_id=lender_user.id,
        photo_id_verified=True,
        phone_verified=True,
        bank_linked=True,
    )

    assert verified.verification_status == "verified"

    # 3. Scoped virtual proxy requires explicit borrower consent

    loan_app = LoanApplication(
        lender_id=lender_user.id,
        subscriber_id=borrower_user.id,
        requested_amount=Decimal("5000.00"),
        purpose="Working capital",
        status="approved",
        subscriber_consent_at=datetime.now(timezone.utc),
    )

    db.session.add(loan_app)

    db.session.commit()

    proxy = MockShieldService.issue_scoped_proxy_snapshot(
        lender_user_id=lender_user.id,
        application_id=loan_app.id,
        requested_fields=["balance_summary", "baas_statement_pdf"],
    )

    assert proxy["loan_review_data"]["proxy_mode"] == "zero_trust_shield"

    assert "watermarked_statement_pdf_base64" in proxy

    # 4. AI predatory loan check blocks >36% APR or unilateral sweep

    with pytest.raises(ShieldSecurityError) as exc_pred:

        MockShieldService.evaluate_loan_agreement(
            lender_user_id=lender_user.id,
            borrower_id=borrower_user.id,
            terms="Standard note with unilateral sweep clause",
            apr_percent=49.9,
            unilateral_sweep=True,
        )

    assert exc_pred.value.code == "E_PREDATORY_LOAN"

    # 5. Clean agreement clears AI audit; disbursement waits for signature

    clean_ag = MockShieldService.evaluate_loan_agreement(
        lender_user_id=lender_user.id,
        borrower_id=borrower_user.id,
        terms="Fixed 12-month installment note at 14.5% APR",
        apr_percent=14.5,
        origination_fee_percent=2.0,
    )

    assert clean_ag.status == "approved_pending_disclosure"

    with pytest.raises(ShieldSecurityError) as exc_unsigned:

        MockShieldService.disburse_escrowed_loan(
            lender_user_id=lender_user.id,
            agreement_id=clean_ag.id,
            principal_amount="5000.00",
        )

    assert exc_unsigned.value.code == "E_DISCLOSURE_UNSIGNED"

    # 6. Borrower signs disclosure -> escrow disbursement credits wallet

    signed_ag = MockShieldService.sign_borrower_disclosure(
        borrower_id=borrower_user.id,
        agreement_id=clean_ag.id,
        acknowledged_rules=True,
        signature_text="Jane Borrower /s/",
    )

    assert signed_ag.status == "disclosure_signed"

    disb = MockShieldService.disburse_escrowed_loan(
        lender_user_id=lender_user.id,
        agreement_id=clean_ag.id,
        principal_amount="5000.00",
    )

    assert disb["locked"] is True

    assert Decimal(disb["wallet_balance"]) == Decimal("5000.00")

    # 7. Anti-sweep guard blocks withdrawal exceeding authorized installment

    with pytest.raises(ShieldSecurityError) as exc_sweep:

        MockShieldService.guard_lender_debit(
            lender_user_id=lender_user.id,
            agreement_id=clean_ag.id,
            requested_debit="5000.00",
            authorized_installment="450.00",
        )

    assert exc_sweep.value.code == "E_PREDATORY_SWEEP_BLOCKED"

    # 8. Default enforcement freezes wallet & card and claws back unused funds

    card = BorrowerCard(
        user_id=borrower_user.id,
        card_number="4111222233334444",
        expiration_date="12/29",
        cvv="999",
        score=720,
        color="black",
    )

    db.session.add(card)

    db.session.commit()

    default_res = MockShieldService.enforce_loan_default(
        agreement_id=clean_ag.id, full_default=True
    )

    assert default_res["wallet_frozen"] is True

    assert Decimal(default_res["clawback_returned_to_lender"]) == Decimal(
        "5000.00"
    )

    wallet = CustomerWallet.query.filter_by(user_id=borrower_user.id).first()

    assert wallet.is_frozen is True

    assert Decimal(wallet.balance) == Decimal("0.00")


def test_shield_routes_and_default_enforcement_auth():
    from flask_jwt_extended import create_access_token

    app = create_app(config_class=TestingConfig)
    with app.app_context():
        db.create_all()
        lender_u = User(
            id="lnd-http-1",
            username="lnd_http",
            email="lnd_http@example.com",
            role="lender",
        )
        lender_u.set_password("StrongPass!123")
        borrower_u = User(
            id="brw-http-1",
            username="brw_http",
            email="brw_http@example.com",
            role="subscriber",
        )
        borrower_u.set_password("StrongPass!123")
        admin_u = User(
            id="adm-http-1",
            username="adm_http",
            email="adm_http@example.com",
            role="admin",
            is_admin=True,
        )
        admin_u.set_password("StrongPass!123")
        db.session.add_all([lender_u, borrower_u, admin_u])
        db.session.flush()
        lender = Lender(
            user_id=lender_u.id,
            business_name="HTTP Capital LLC",
            owner_name="Elena Cruz",
            ssn_or_ein="98-7654321",
            license_number="LIC-TN-4410",
            address="100 Main St, Memphis, TN 38103",
        )
        db.session.add(lender)
        db.session.commit()

        client = app.test_client()
        lender_hdr = {
            "Authorization": (
                f"Bearer {create_access_token(identity=lender_u.id)}"
            )
        }
        borrower_hdr = {
            "Authorization": (
                f"Bearer {create_access_token(identity=borrower_u.id)}"
            )
        }
        admin_hdr = {
            "Authorization": (
                f"Bearer {create_access_token(identity=admin_u.id)}"
            )
        }

        bad_kyc = client.post(
            "/api/v1/fintech/shield/kyc/verify",
            json={"photo_id_verified": False, "phone_verified": True},
            headers=lender_hdr,
        )
        assert bad_kyc.status_code == 403
        assert bad_kyc.get_json()["error"]["code"] == "E_KYC_FAILED"

        MockShieldService.verify_lender_kyc(
            lender_user_id=lender_u.id,
            photo_id_verified=True,
            phone_verified=True,
            bank_linked=True,
        )
        ag = MockShieldService.evaluate_loan_agreement(
            lender_user_id=lender_u.id,
            borrower_id=borrower_u.id,
            terms="Fixed 12-month installment",
            apr_percent=12.0,
            origination_fee_percent=2.0,
            unilateral_sweep=False,
        )
        MockShieldService.sign_borrower_disclosure(
            borrower_id=borrower_u.id,
            agreement_id=ag.id,
            acknowledged_rules=True,
            signature_text="Brw Http",
        )
        MockShieldService.disburse_escrowed_loan(
            lender_user_id=lender_u.id,
            agreement_id=ag.id,
            principal_amount="1500.00",
        )

        unauth_res = client.post(
            "/api/v1/fintech/shield/default/enforce",
            json={"agreement_id": ag.id, "full_default": False},
            headers=borrower_hdr,
        )
        assert unauth_res.status_code == 403
        assert (
            unauth_res.get_json()["error"]["code"]
            == "E_UNAUTHORIZED_ENFORCEMENT"
        )

        delinq_res = client.post(
            "/api/v1/fintech/shield/default/enforce",
            json={"agreement_id": ag.id, "full_default": False},
            headers=lender_hdr,
        )
        assert delinq_res.status_code == 200
        assert delinq_res.get_json()["data"]["status"] == "delinquent_frozen"

        final_res = client.post(
            "/api/v1/fintech/shield/default/enforce",
            json={"agreement_id": ag.id, "full_default": True},
            headers=admin_hdr,
        )
        assert final_res.status_code == 200
        assert final_res.get_json()["data"]["status"] == "defaulted_clawback"
        assert Decimal(
            final_res.get_json()["data"]["clawback_returned_to_lender"]
        ) == Decimal("1500.00")


def test_shield_default_enforcement_input_validation():
    from flask_jwt_extended import create_access_token

    app = create_app(config_class=TestingConfig)
    with app.app_context():
        db.create_all()
        lu = User(
            id="lnd-val-1",
            username="lnd_val",
            email="lnd_val@example.com",
            role="lender",
        )
        lu.set_password("StrongPass!123")
        bu = User(
            id="brw-val-1",
            username="brw_val",
            email="brw_val@example.com",
            role="subscriber",
        )
        bu.set_password("StrongPass!123")
        db.session.add_all([lu, bu])
        db.session.flush()
        db.session.add(
            Lender(
                user_id=lu.id,
                business_name="Val Capital",
                owner_name="Test Owner",
                ssn_or_ein="00-0000001",
                license_number="LIC-TEST-001",
                address="1 Test Way, Testville, TN 00000",
            )
        )
        db.session.commit()
        MockShieldService.verify_lender_kyc(
            lender_user_id=lu.id,
            photo_id_verified=True,
            phone_verified=True,
            bank_linked=True,
        )
        ag = MockShieldService.evaluate_loan_agreement(
            lender_user_id=lu.id,
            borrower_id=bu.id,
            terms="Fixed 12m",
            apr_percent=12.0,
            origination_fee_percent=2.0,
            unilateral_sweep=False,
        )
        MockShieldService.sign_borrower_disclosure(
            borrower_id=bu.id,
            agreement_id=ag.id,
            acknowledged_rules=True,
            signature_text="Test Borrower",
        )
        MockShieldService.disburse_escrowed_loan(
            lender_user_id=lu.id,
            agreement_id=ag.id,
            principal_amount="500.00",
        )
        client = app.test_client()
        token = create_access_token(identity=lu.id)
        hdr = {"Authorization": f"Bearer {token}"}
        bad_payloads = (
            {"full_default": False},
            {"agreement_id": "abc", "full_default": False},
            {"agreement_id": True, "full_default": False},
            {"agreement_id": 1.5, "full_default": False},
            {"agreement_id": ag.id, "full_default": "yes"},
            {"agreement_id": ag.id, "full_default": 1},
            {"agreement_id": ag.id, "full_default": None},
        )
        for bad in bad_payloads:
            r = client.post(
                "/api/v1/fintech/shield/default/enforce",
                json=bad,
                headers=hdr,
            )
            assert r.status_code == 422
            assert r.get_json()["error"]["code"] == "E_INPUT"
        r_false = client.post(
            "/api/v1/fintech/shield/default/enforce",
            json={"agreement_id": ag.id, "full_default": "false"},
            headers=hdr,
        )
        assert r_false.status_code == 200
        assert r_false.get_json()["data"]["status"] == "delinquent_frozen"
        r_true = client.post(
            "/api/v1/fintech/shield/default/enforce",
            json={"agreement_id": str(ag.id), "full_default": "TRUE"},
            headers=hdr,
        )
        assert r_true.status_code == 200
        assert r_true.get_json()["data"]["status"] == "defaulted_clawback"
