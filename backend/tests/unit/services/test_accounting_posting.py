"""Unit tests for the pure double-entry posting rules (no database)."""

from decimal import Decimal

from backend.libs.contracts.models.accounting import (
    SYSTEM_AP,
    SYSTEM_AR,
    SYSTEM_COGS,
    SYSTEM_INVENTORY,
    SYSTEM_OPERATING_EXPENSE,
    SYSTEM_OTHER_INCOME,
    SYSTEM_SALES,
    SYSTEM_SERVICE_REVENUE,
    SYSTEM_TAX_PAYABLE,
    SYSTEM_TAX_RECEIVABLE,
)
from backend.services.accounting.src.services.posting import (
    build_bill_lines,
    build_invoice_lines,
    build_payment_lines,
    compute_bill_totals,
    compute_invoice_totals,
    lines_are_balanced,
    split_proportionally,
)


def _totals(lines):
    debit = sum((line["debit"] for line in lines), Decimal("0.00"))
    credit = sum((line["credit"] for line in lines), Decimal("0.00"))
    return debit, credit


def _by_key(lines, key):
    return next(line for line in lines if line.get("system_key") == key)


def test_compute_invoice_totals_discount_before_tax():
    totals = compute_invoice_totals(Decimal("100.00"), Decimal("10"), Decimal("5"))
    assert totals["discount_amount"] == Decimal("10.00")
    assert totals["tax_amount"] == Decimal("4.50")
    assert totals["total"] == Decimal("94.50")


def test_split_proportionally_preserves_exact_total():
    shares = split_proportionally(
        Decimal("10.00"),
        {"a": Decimal("1"), "b": Decimal("1"), "c": Decimal("1")},
    )
    assert sum(shares.values(), Decimal("0.00")) == Decimal("10.00")
    assert sorted(shares.values()) == [Decimal("3.33"), Decimal("3.33"), Decimal("3.34")]


def test_split_proportionally_zero_weight_returns_zero():
    shares = split_proportionally(Decimal("50.00"), {"a": Decimal("0")})
    assert shares == {"a": Decimal("0.00")}


def test_build_invoice_lines_splits_product_and_service_revenue():
    invoice = {
        "total": Decimal("1100.00"),
        "subtotal": Decimal("1000.00"),
        "discount_percent": Decimal("0"),
        "tax_percent": Decimal("10"),
        "customer_name": "Acme",
    }
    items = [
        {"amount": Decimal("600.00"), "item_type": "product"},
        {"amount": Decimal("400.00"), "item_type": "service"},
    ]
    lines = build_invoice_lines(invoice, items, cogs_amount=Decimal("250.00"))
    assert lines_are_balanced(lines)
    assert _by_key(lines, SYSTEM_AR)["debit"] == Decimal("1100.00")
    assert _by_key(lines, SYSTEM_SALES)["credit"] == Decimal("600.00")
    assert _by_key(lines, SYSTEM_SERVICE_REVENUE)["credit"] == Decimal("400.00")
    assert _by_key(lines, SYSTEM_TAX_PAYABLE)["credit"] == Decimal("100.00")
    assert _by_key(lines, SYSTEM_COGS)["debit"] == Decimal("250.00")
    assert _by_key(lines, SYSTEM_INVENTORY)["credit"] == Decimal("250.00")


def test_build_invoice_lines_zero_total_posts_nothing():
    invoice = {
        "total": Decimal("0.00"),
        "subtotal": Decimal("0.00"),
        "discount_percent": Decimal("0"),
        "tax_percent": Decimal("0"),
        "customer_name": "Freebie",
    }
    items = [{"amount": Decimal("0.00"), "item_type": None}]
    assert build_invoice_lines(invoice, items) == []


def test_compute_bill_totals():
    priced, subtotal, tax, total = compute_bill_totals(
        [
            {"description": "Stock", "quantity": Decimal("2"), "unit_cost": Decimal("150.00")},
            {"description": "Rent", "quantity": Decimal("1"), "unit_cost": Decimal("200.00")},
        ],
        Decimal("10"),
    )
    assert [item["amount"] for item in priced] == [Decimal("300.00"), Decimal("200.00")]
    assert subtotal == Decimal("500.00")
    assert tax == Decimal("50.00")
    assert total == Decimal("550.00")


def test_build_bill_lines_splits_inventory_and_expense_with_tax():
    bill = {
        "subtotal": Decimal("500.00"),
        "total": Decimal("550.00"),
        "vendor_name": "Supplier",
    }
    items = [
        {"amount": Decimal("300.00"), "is_inventory": True},
        {"amount": Decimal("200.00"), "is_inventory": False},
    ]
    lines = build_bill_lines(bill, items)
    assert lines_are_balanced(lines)
    assert _by_key(lines, SYSTEM_INVENTORY)["debit"] == Decimal("300.00")
    assert _by_key(lines, SYSTEM_OPERATING_EXPENSE)["debit"] == Decimal("200.00")
    assert _by_key(lines, SYSTEM_TAX_RECEIVABLE)["debit"] == Decimal("50.00")
    assert _by_key(lines, SYSTEM_AP)["credit"] == Decimal("550.00")


def test_build_payment_lines_receipt_against_invoice():
    lines = build_payment_lines(
        {
            "direction": "in",
            "amount": Decimal("400.00"),
            "party_name": "Acme",
            "contact_id": "contact-1",
            "invoice_id": "invoice-1",
            "financial_ledger_account_id": "bank-ledger",
        }
    )
    assert lines_are_balanced(lines)
    assert lines[0]["ledger_account_id"] == "bank-ledger"
    assert lines[0]["debit"] == Decimal("400.00")
    assert _by_key(lines, SYSTEM_AR)["credit"] == Decimal("400.00")
    assert _by_key(lines, SYSTEM_AR)["contact_id"] == "contact-1"


def test_build_payment_lines_unapplied_receipt_uses_category_then_other_income():
    base = {
        "direction": "in",
        "amount": Decimal("75.00"),
        "party_name": "Walk-in",
        "financial_ledger_account_id": "cash-ledger",
    }
    with_category = build_payment_lines(
        base, {"id": "income-1", "name": "Consulting", "account_type": "income"}
    )
    assert lines_are_balanced(with_category)
    assert with_category[1]["ledger_account_id"] == "income-1"
    assert with_category[1]["credit"] == Decimal("75.00")

    default = build_payment_lines(base)
    assert lines_are_balanced(default)
    assert _by_key(default, SYSTEM_OTHER_INCOME)["credit"] == Decimal("75.00")


def test_build_payment_lines_payment_against_bill():
    lines = build_payment_lines(
        {
            "direction": "out",
            "amount": Decimal("120.00"),
            "party_name": "Supplier",
            "bill_id": "bill-1",
            "financial_ledger_account_id": "bank-ledger",
        }
    )
    assert lines_are_balanced(lines)
    assert _by_key(lines, SYSTEM_AP)["debit"] == Decimal("120.00")
    assert lines[1]["ledger_account_id"] == "bank-ledger"
    assert lines[1]["credit"] == Decimal("120.00")


def test_build_payment_lines_unapplied_payment_uses_category_then_expense():
    base = {
        "direction": "out",
        "amount": Decimal("45.00"),
        "party_name": "Landlord",
        "financial_ledger_account_id": "bank-ledger",
    }
    with_category = build_payment_lines(
        base, {"id": "expense-1", "name": "Rent", "account_type": "expense"}
    )
    assert lines_are_balanced(with_category)
    assert with_category[0]["ledger_account_id"] == "expense-1"
    assert with_category[0]["debit"] == Decimal("45.00")

    default = build_payment_lines(base)
    assert lines_are_balanced(default)
    assert _by_key(default, SYSTEM_OPERATING_EXPENSE)["debit"] == Decimal("45.00")
