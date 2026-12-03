# =============================================================================
# FILE: app/services/mock_data_service.py
# DESCRIPTION: Central mock-data engine for the lender sandbox.
# =============================================================================

from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from app.services.bank_statement_generator import (
    render_branded_bank_statement_pdf,
)


_RNG = secrets.SystemRandom()


class MockDataService:
    """
    Central mock-data engine for the lender sandbox.
    Generates high-fidelity fake accounts, balances, transactions, statements,
    and analytics WITHOUT touching real subscriber data. Mirrors Open Banking
    schemas (e.g., Plaid, MX) for realistic downstream testing.
    """

    BANK_NAMES = [
        "Found Bank",
        "Piermont Bank",
        "Mock Federal Savings",
        "Demo Community Bank",
        "First FinTech Trust",
    ]

    MERCHANTS = [
        {
            "name": "Amazon",
            "channel": "online",
            "primary": "GENERAL_MERCHANDISE",
            "detailed": "GENERAL_MERCHANDISE_ONLINE_MARKETPLACE",
        },
        {
            "name": "Walmart",
            "channel": "in store",
            "primary": "GENERAL_MERCHANDISE",
            "detailed": "GENERAL_MERCHANDISE_SUPERSTORES",
        },
        {
            "name": "Costco",
            "channel": "in store",
            "primary": "GENERAL_MERCHANDISE",
            "detailed": "GENERAL_MERCHANDISE_SUPERSTORES",
        },
        {
            "name": "Target",
            "channel": "in store",
            "primary": "GENERAL_MERCHANDISE",
            "detailed": "GENERAL_MERCHANDISE_SUPERSTORES",
        },
        {
            "name": "Shell Gas",
            "channel": "in store",
            "primary": "TRANSPORTATION",
            "detailed": "TRANSPORTATION_GAS_STATIONS",
        },
        {
            "name": "Uber",
            "channel": "online",
            "primary": "TRANSPORTATION",
            "detailed": "TRANSPORTATION_TAXIS_AND_RIDE_SHARES",
        },
        {
            "name": "Lyft",
            "channel": "online",
            "primary": "TRANSPORTATION",
            "detailed": "TRANSPORTATION_TAXIS_AND_RIDE_SHARES",
        },
        {
            "name": "Starbucks",
            "channel": "in store",
            "primary": "FOOD_AND_DRINK",
            "detailed": "FOOD_AND_DRINK_COFFEE",
        },
        {
            "name": "Whole Foods",
            "channel": "in store",
            "primary": "FOOD_AND_DRINK",
            "detailed": "FOOD_AND_DRINK_GROCERIES",
        },
        {
            "name": "Stripe Payout",
            "channel": "online",
            "primary": "INCOME",
            "detailed": "INCOME_WAGES",
        },
        {
            "name": "ACH Credit",
            "channel": "online",
            "primary": "INCOME",
            "detailed": "INCOME_TRANSFER",
        },
    ]

    @classmethod
    def generate_mock_account_metadata(
        cls, lender_user_id: str | int
    ) -> dict[str, Any]:
        """
        Returns rich account metadata mirroring an Open Banking Account object.
        Keys are bound to the lender sandbox context.
        """
        bank_name = _RNG.choice(cls.BANK_NAMES)
        last4 = _RNG.randint(1000, 9999)

        return {
            "account_id": f"acc_{uuid.uuid4().hex[:16]}",
            "bank_name": bank_name,
            "official_name": f"{bank_name} Premier Checking",
            "account_number_masked": f"****{last4}",
            "mask": str(last4),
            "routing_number": f"0210{_RNG.randint(10000, 99999)}",
            "wire_routing_number": f"0210{_RNG.randint(10000, 99999)}",
            "account_type": "depository",
            "account_subtype": "checking",
            "currency": "USD",
            "lender_user_id": lender_user_id,
            "status": "active",
            "verification_status": "automatically_verified",
            "institution": {
                "name": bank_name,
                "phishing_risk_level": "LOW",
            },
            "compliance_audit": {
                "unethical_lending_flag": False,
                "predatory_score": 0.02,
            },
            "owners": [
                {
                    "name": f"Lender Sandbox User {lender_user_id}",
                    "addresses": [
                        {
                            "data": {
                                "city": "San Francisco",
                                "region": "CA",
                                "street": "123 Sandbox Blvd",
                                "postal_code": "94105",
                                "country": "US",
                            },
                            "primary": True,
                        }
                    ],
                    "emails": [
                        {
                            "data": f"sandbox_{lender_user_id}@mock.local",
                            "primary": True,
                            "type": "primary",
                        }
                    ],
                    "phone_numbers": [
                        {
                            "data": "+14155550199",
                            "primary": True,
                            "type": "mobile",
                        }
                    ],
                }
            ],
        }

    @classmethod
    def generate_mock_balance(
        cls, initial: float | None = None
    ) -> dict[str, Any]:
        """
        Generates a fake current and available balance with ISO currency codes
        and timestamps to mimic live institution checks.
        """
        base = (
            initial if initial is not None else _RNG.uniform(500.0, 5000.0)
        )
        available = base - _RNG.uniform(0.0, 200.0)

        return {
            "current_balance": round(base, 2),
            "available_balance": round(max(available, 0), 2),
            "iso_currency_code": "USD",
            "unofficial_currency_code": None,
            "credit_limit": None,
            "overdraft_limit": 0.0,
            "last_updated_datetime": (
                datetime.now(timezone.utc).isoformat() + "Z"
            ),
        }

    @classmethod
    def generate_mock_transactions(
        cls,
        days: int = 30,
        min_per_day: int = 1,
        max_per_day: int = 5,
    ) -> list[dict[str, Any]]:
        """
        Generates a highly detailed list of fake transactions.
        Maintains legacy keys for PDF generator while adding geolocation,
        pending flags, and taxonomy categories.
        """
        now = datetime.now(timezone.utc)
        txns: list[dict[str, Any]] = []

        for d in range(days):
            day = now - timedelta(days=d)
            count = _RNG.randint(min_per_day, max_per_day)

            for _ in range(count):
                merchant = _RNG.choice(cls.MERCHANTS)
                is_income = merchant["primary"] == "INCOME"

                if is_income:
                    amount = round(_RNG.uniform(300.0, 2000.0), 2)
                else:
                    amount = round(-_RNG.uniform(5.0, 250.0), 2)

                is_pending = d < 3 and _RNG.choice([True, False])
                authorized_day = day - timedelta(hours=_RNG.randint(4, 48))
                slug = merchant["name"].lower().replace(" ", "")
                street_num = _RNG.randint(100, 9999)

                txns.append(
                    {
                        "date": day.strftime("%Y-%m-%d"),
                        "description": merchant["name"],
                        "amount": amount,
                        "category": merchant["primary"].lower(),
                        "id": f"tx_{uuid.uuid4().hex}",
                        "account_id": f"acc_{uuid.uuid4().hex[:16]}",
                        "pending": is_pending,
                        "authorized_date": authorized_day.strftime("%Y-%m-%d"),
                        "payment_channel": merchant["channel"],
                        "merchant_name": merchant["name"],
                        "website": f"www.{slug}.com",
                        "personal_finance_category": {
                            "primary": merchant["primary"],
                            "detailed": merchant["detailed"],
                            "confidence_level": "VERY_HIGH",
                        },
                        "location": (
                            {
                                "address": f"{street_num} Mockingbird Ln",
                                "city": "San Francisco",
                                "region": "CA",
                                "postal_code": "94105",
                                "country": "US",
                                "lat": round(_RNG.uniform(37.7, 37.8), 4),
                                "lon": round(
                                    _RNG.uniform(-122.5, -122.4), 4
                                ),
                            }
                            if merchant["channel"] == "in store"
                            else None
                        ),
                    }
                )

        txns.sort(key=lambda t: t["date"])
        return txns

    @classmethod
    def generate_mock_analytics(
        cls, transactions: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """
        Compute category totals, monthly summaries, and mock risk indicators
        (e.g., velocity, overdraft risk).
        """
        category_totals: dict[str, float] = {}
        income_total = 0.0
        expense_total = 0.0
        transaction_count = len(transactions)

        for tx in transactions:
            amount = float(tx.get("amount", 0) or 0)
            cat = tx.get("personal_finance_category", {}).get(
                "primary", tx.get("category", "UNCATEGORIZED")
            )

            category_totals.setdefault(cat, 0.0)
            category_totals[cat] += amount

            if amount > 0:
                income_total += amount
            else:
                expense_total += amount

        net = income_total + expense_total

        return {
            "cash_flow": {
                "income_total": round(income_total, 2),
                "expense_total": round(expense_total, 2),
                "net_cash_flow": round(net, 2),
            },
            "category_totals": {
                k: round(v, 2) for k, v in category_totals.items()
            },
            "risk_indicators": {
                "days_with_negative_balance": 0,
                "insufficient_funds_count": _RNG.choice([0, 0, 0, 1]),
                "high_velocity_transactions": transaction_count > 50,
            },
            "metadata": {
                "analyzed_transaction_count": transaction_count,
                "last_analyzed_at": (
                    datetime.now(timezone.utc).isoformat() + "Z"
                ),
            },
        }

    @classmethod
    def generate_mock_statement_pdf(
        cls,
        lender_user_id: str | int,
        days: int = 30,
        static_folder: str | None = None,
    ) -> dict[str, Any]:
        """
        Generate a branded mock bank statement PDF and return metadata + bytes.
        """
        account_meta = cls.generate_mock_account_metadata(lender_user_id)
        transactions = cls.generate_mock_transactions(days=days)

        pdf_bytes = render_branded_bank_statement_pdf(
            bank_name=(
                f"{account_meta['bank_name']} - "
                "SANDBOX SAMPLE (NOT FOR OFFICIAL USE)"
            ),
            account_number=account_meta["account_number_masked"],
            transactions=transactions,
            static_folder=static_folder,
        )

        analytics = cls.generate_mock_analytics(transactions)

        return {
            "account": account_meta,
            "analytics": analytics,
            "statement_period": {
                "start_date": (
                    datetime.now(timezone.utc) - timedelta(days=days)
                ).strftime("%Y-%m-%d"),
                "end_date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            },
            "transaction_count": len(transactions),
            "pdf_bytes": pdf_bytes,
        }
