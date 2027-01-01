"""Shared validation and normalisation helpers for the accounting service."""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from enum import Enum as PyEnum
from typing import Any, Optional
from uuid import UUID

from backend.libs.common.exceptions import ValidationException

MONEY_QUANT = Decimal("0.01")
MAX_MONEY = Decimal("9999999999.99")


def enum_value(value: Any) -> Any:
    """Return the plain string for enum-typed columns."""
    return value.value if isinstance(value, PyEnum) else value


def normalize_text(
    value: Any,
    label: str,
    *,
    max_length: int,
    required: bool = False,
) -> Optional[str]:
    """Trim a text field and enforce its length; blanks become ``None``."""
    if value is None:
        if required:
            raise ValidationException(f"{label} is required")
        return None
    if not isinstance(value, str):
        value = str(value)
    cleaned = value.strip()
    if cleaned == "":
        if required:
            raise ValidationException(f"{label} is required")
        return None
    if len(cleaned) > max_length:
        raise ValidationException(f"{label} must be {max_length} characters or fewer")
    return cleaned


def decimal_field(
    value: Any,
    label: str,
    *,
    minimum: Optional[Decimal] = None,
    strictly_positive: bool = False,
) -> Decimal:
    """Parse a numeric input to a 2-decimal ``Decimal`` within limits."""
    if value is None or isinstance(value, bool):
        raise ValidationException(f"{label} must be a number")
    if isinstance(value, Decimal):
        number = value
    else:
        try:
            number = Decimal(str(value).strip())
        except (InvalidOperation, ValueError, TypeError):
            raise ValidationException(f"{label} must be a number")
    if not number.is_finite():
        raise ValidationException(f"{label} must be a number")
    number = number.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
    if strictly_positive and number <= 0:
        raise ValidationException(f"{label} must be greater than 0")
    if minimum is not None and number < minimum:
        raise ValidationException(f"{label} must be at least {minimum}")
    if number > MAX_MONEY:
        raise ValidationException(f"{label} is too large")
    return number


def parse_date(value: Any, label: str) -> Optional[date]:
    """Accept ``date``/``datetime``/ISO strings and return a plain ``date``."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip()[:10])
        except ValueError:
            pass
    raise ValidationException(f"{label} must be a valid date (YYYY-MM-DD)")


def optional_uuid(value: Any, label: str) -> Optional[UUID]:
    """Parse an optional UUID reference; blanks become ``None``."""
    if value is None or value == "":
        return None
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value))
    except (ValueError, AttributeError, TypeError):
        raise ValidationException(f"{label} is invalid")
