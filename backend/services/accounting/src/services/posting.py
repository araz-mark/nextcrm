"""Pure double-entry posting rules for the accounting module.

No I/O lives here: every builder takes plain mappings and returns journal line
specs ``{system_key | ledger_account_id, description, debit, credit,
contact_id}``. The accounting service resolves ``system_key`` to the tenant's
ledger account ids and writes a balanced ``journal_entries`` / ``journal_lines``
pair. Keeping the rules pure makes the accounting invariants unit-testable
without a database.
"""

from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Mapping, Optional, Tuple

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

MONEY_QUANT = Decimal("0.01")
HUNDRED = Decimal("100")
ZERO = Decimal("0.00")


def money(value: Any) -> Decimal:
    """Quantise a numeric value to 2 decimals with ``ROUND_HALF_UP``."""
    if isinstance(value, Decimal):
        number = value
    else:
        number = Decimal(str(value if value is not None else 0))
    return number.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def _line(
    *,
    system_key: Optional[str] = None,
    ledger_account_id: Optional[str] = None,
    description: str,
    debit: Decimal = ZERO,
    credit: Decimal = ZERO,
    contact_id: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "system_key": system_key,
        "ledger_account_id": ledger_account_id,
        "description": description,
        "debit": money(debit),
        "credit": money(credit),
        "contact_id": contact_id,
    }


def split_proportionally(
    amount: Decimal, weights: Mapping[str, Decimal]
) -> Dict[str, Decimal]:
    """Split ``amount`` across keys proportionally, preserving the exact total.

    Each share is rounded to cents; the rounding remainder is applied to the
    key with the largest weight so the shares always add back to ``amount``.
    """
    total = money(amount)
    keys = list(weights.keys())
    total_weight = sum((Decimal(str(weights[key] or 0)) for key in keys), Decimal("0"))
    if total <= 0 or total_weight <= 0:
        return {key: ZERO for key in keys}

    shares = {
        key: money(total * Decimal(str(weights[key] or 0)) / total_weight)
        for key in keys
    }
    diff = total - sum(shares.values(), ZERO)
    if diff != 0:
        target = max(keys, key=lambda key: Decimal(str(weights[key] or 0)))
        shares[target] = money(shares[target] + diff)
    return shares


def compute_invoice_totals(
    subtotal: Any, discount_percent: Any, tax_percent: Any
) -> Dict[str, Decimal]:
    """Mirror the invoice service totals: discount first, tax after discount."""
    subtotal_value = money(subtotal)
    discount = money(subtotal_value * Decimal(str(discount_percent or 0)) / HUNDRED)
    taxable = subtotal_value - discount
    tax_amount = money(taxable * Decimal(str(tax_percent or 0)) / HUNDRED)
    total = money(taxable + tax_amount)
    return {
        "discount_amount": discount,
        "tax_amount": tax_amount,
        "total": total,
    }


def compute_bill_totals(
    items: List[Mapping[str, Any]], tax_percent: Any
) -> Tuple[List[Dict[str, Any]], Decimal, Decimal, Decimal]:
    """Price vendor bill lines and compute subtotal, tax and total."""
    priced: List[Dict[str, Any]] = []
    subtotal = ZERO
    for item in items:
        quantity = Decimal(str(item["quantity"]))
        unit_cost = Decimal(str(item["unit_cost"]))
        amount = money(quantity * unit_cost)
        subtotal += amount
        priced.append({**item, "amount": amount})
    subtotal = money(subtotal)
    tax_amount = money(subtotal * Decimal(str(tax_percent or 0)) / HUNDRED)
    total = money(subtotal + tax_amount)
    return priced, subtotal, tax_amount, total


def build_invoice_lines(
    invoice: Mapping[str, Any],
    items: List[Mapping[str, Any]],
    cogs_amount: Any = ZERO,
) -> List[Dict[str, Any]]:
    """Build the journal lines for an issued invoice.

    Debit Accounts Receivable for the invoice total; credit Sales/Service
    Revenue for the net amount (total minus tax), split by line item type;
    credit Tax Payable for the tax portion. When catalog variant costs are
    known, also recognise Cost of Goods Sold against Inventory.
    """
    total = money(invoice["total"])
    subtotal = money(invoice["subtotal"])
    discount_percent = Decimal(str(invoice.get("discount_percent") or 0))
    tax_percent = Decimal(str(invoice.get("tax_percent") or 0))
    totals = compute_invoice_totals(subtotal, discount_percent, tax_percent)
    tax_amount = totals["tax_amount"]
    # The stored total is authoritative; net revenue backs into it so the
    # entry always balances even if a document was edited historically.
    net_revenue = money(total - tax_amount)

    product_weight = ZERO
    service_weight = ZERO
    for item in items:
        amount = money(item.get("amount") or 0)
        if item.get("item_type") == "service":
            service_weight += amount
        else:
            product_weight += amount
    if product_weight == 0 and service_weight == 0:
        product_weight = Decimal("1")

    shares = split_proportionally(
        net_revenue,
        {"product": product_weight, "service": service_weight},
    )

    customer = str(invoice.get("customer_name") or "Customer")
    lines: List[Dict[str, Any]] = []
    if total > 0:
        lines.append(
            _line(
                system_key=SYSTEM_AR,
                description=f"Invoice receivable — {customer}",
                debit=total,
            )
        )
    if shares["product"] > 0:
        lines.append(
            _line(
                system_key=SYSTEM_SALES,
                description=f"Product sales — {customer}",
                credit=shares["product"],
            )
        )
    if shares["service"] > 0:
        lines.append(
            _line(
                system_key=SYSTEM_SERVICE_REVENUE,
                description=f"Service revenue — {customer}",
                credit=shares["service"],
            )
        )
    if tax_amount > 0:
        lines.append(
            _line(
                system_key=SYSTEM_TAX_PAYABLE,
                description=f"Output tax — {customer}",
                credit=tax_amount,
            )
        )

    cogs = money(cogs_amount)
    if cogs > 0:
        lines.append(
            _line(
                system_key=SYSTEM_COGS,
                description=f"Cost of goods sold — {customer}",
                debit=cogs,
            )
        )
        lines.append(
            _line(
                system_key=SYSTEM_INVENTORY,
                description=f"Inventory issued — {customer}",
                credit=cogs,
            )
        )
    return lines


def build_bill_lines(
    bill: Mapping[str, Any], items: List[Mapping[str, Any]]
) -> List[Dict[str, Any]]:
    """Build the journal lines for a vendor bill.

    Inventory-linked product lines debit Inventory; everything else debits
    Operating Expenses. Tax debits Tax Receivable; the total credits Accounts
    Payable.
    """
    subtotal = money(bill["subtotal"])
    total = money(bill["total"])
    tax_amount = money(total - subtotal)
    vendor = str(bill.get("vendor_name") or "Vendor")

    inventory_weight = ZERO
    expense_weight = ZERO
    for item in items:
        amount = money(item.get("amount") or 0)
        if item.get("is_inventory"):
            inventory_weight += amount
        else:
            expense_weight += amount
    if inventory_weight == 0 and expense_weight == 0:
        expense_weight = Decimal("1")

    shares = split_proportionally(
        subtotal,
        {"inventory": inventory_weight, "expense": expense_weight},
    )

    lines: List[Dict[str, Any]] = []
    if shares["inventory"] > 0:
        lines.append(
            _line(
                system_key=SYSTEM_INVENTORY,
                description=f"Inventory purchase — {vendor}",
                debit=shares["inventory"],
            )
        )
    if shares["expense"] > 0:
        lines.append(
            _line(
                system_key=SYSTEM_OPERATING_EXPENSE,
                description=f"Expense bill — {vendor}",
                debit=shares["expense"],
            )
        )
    if tax_amount > 0:
        lines.append(
            _line(
                system_key=SYSTEM_TAX_RECEIVABLE,
                description=f"Input tax — {vendor}",
                debit=tax_amount,
            )
        )
    if total > 0:
        lines.append(
            _line(
                system_key=SYSTEM_AP,
                description=f"Bill payable — {vendor}",
                credit=total,
            )
        )
    return lines


def build_payment_lines(
    payment: Mapping[str, Any],
    category_account: Optional[Mapping[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Build the journal lines for a receipt (``in``) or payment (``out``).

    ``payment`` must carry ``financial_ledger_account_id`` (the ledger account
    backing the money account), ``direction``, ``amount``, ``party_name`` and
    optional ``invoice_id`` / ``bill_id`` / ``contact_id``. A receipt applied
    to an invoice credits Accounts Receivable; a bill payment debits Accounts
    Payable. Unapplied entries use ``category_account`` (income for receipts,
    expense for payments) or the system default when none was chosen.
    """
    amount = money(payment["amount"])
    party = str(payment.get("party_name") or "Party")
    contact_id = str(payment["contact_id"]) if payment.get("contact_id") else None
    ledger_account_id = str(payment["financial_ledger_account_id"])
    direction = str(payment.get("direction") or "in")
    category_id = (
        str(category_account["id"]) if category_account and category_account.get("id") else None
    )
    category_name = (
        str(category_account.get("name")) if category_account else None
    )

    lines: List[Dict[str, Any]] = []
    if direction == "in":
        lines.append(
            _line(
                ledger_account_id=ledger_account_id,
                description=f"Received from {party}",
                debit=amount,
            )
        )
        if payment.get("invoice_id"):
            lines.append(
                _line(
                    system_key=SYSTEM_AR,
                    description=f"Applied to invoice — {party}",
                    credit=amount,
                    contact_id=contact_id,
                )
            )
        elif category_id:
            lines.append(
                _line(
                    ledger_account_id=category_id,
                    description=f"Income — {category_name or party}",
                    credit=amount,
                    contact_id=contact_id,
                )
            )
        else:
            lines.append(
                _line(
                    system_key=SYSTEM_OTHER_INCOME,
                    description=f"Other income — {party}",
                    credit=amount,
                    contact_id=contact_id,
                )
            )
    else:
        if payment.get("bill_id"):
            lines.append(
                _line(
                    system_key=SYSTEM_AP,
                    description=f"Applied to bill — {party}",
                    debit=amount,
                    contact_id=contact_id,
                )
            )
        elif category_id:
            lines.append(
                _line(
                    ledger_account_id=category_id,
                    description=f"Expense — {category_name or party}",
                    debit=amount,
                    contact_id=contact_id,
                )
            )
        else:
            lines.append(
                _line(
                    system_key=SYSTEM_OPERATING_EXPENSE,
                    description=f"Operating expense — {party}",
                    debit=amount,
                    contact_id=contact_id,
                )
            )
        lines.append(
            _line(
                ledger_account_id=ledger_account_id,
                description=f"Paid to {party}",
                credit=amount,
            )
        )
    return lines


def lines_are_balanced(lines: List[Mapping[str, Any]]) -> bool:
    """True when total debits equal total credits."""
    debits = sum((money(line.get("debit") or 0) for line in lines), ZERO)
    credits = sum((money(line.get("credit") or 0) for line in lines), ZERO)
    return money(debits) == money(credits)
