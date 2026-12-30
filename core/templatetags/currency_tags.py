from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django import template

from core.models import UserProfile

register = template.Library()


def _to_decimal(value):
    if value is None or value == "":
        return Decimal("0")
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return Decimal("0")


@register.filter
def money(value, currency_meta=None):
    """Format a numeric amount using the user's currency metadata."""
    if isinstance(currency_meta, str):
        meta = UserProfile.get_currency_meta(currency_meta)
    elif isinstance(currency_meta, dict):
        meta = currency_meta
    else:
        meta = UserProfile.get_currency_meta(UserProfile.CURRENCY_CLP)

    amount = _to_decimal(value)
    decimals = meta.get("decimals", 0)
    symbol = meta.get("symbol", "$")
    code = meta.get("code", "CLP")

    quant = Decimal("1") if decimals == 0 else Decimal("0.01")
    rounded = amount.quantize(quant, rounding=ROUND_HALF_UP)

    sign = "-" if rounded < 0 else ""
    abs_val = abs(rounded)

    if decimals == 0:
        formatted = f"{int(abs_val):,}".replace(",", ".")
    elif code == "EUR":
        formatted = f"{abs_val:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    else:
        formatted = f"{abs_val:,.2f}"

    return f"{sign}{symbol}{formatted}"


@register.filter
def money_budget_difference(value, currency_meta=None):
    """Format a budget margin as positive and a projected overspend as negative."""
    amount = _to_decimal(value)
    formatted = money(abs(amount), currency_meta)
    sign = "-" if amount > 0 else "+"
    return f"{sign}{formatted}"


@register.filter
def money_raw(value, currency_meta=None):
    """Format an amount for HTML <input type='number'> without trailing .00 on CLP."""
    if value is None or value == "":
        return ""
    if isinstance(currency_meta, str):
        meta = UserProfile.get_currency_meta(currency_meta)
    elif isinstance(currency_meta, dict):
        meta = currency_meta
    else:
        meta = UserProfile.get_currency_meta(UserProfile.CURRENCY_CLP)

    amount = _to_decimal(value)
    decimals = meta.get("decimals", 0)
    if decimals == 0:
        return str(int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP)))
    return f"{amount.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):.2f}"


@register.filter
def sum_expense_amount(expenses):
    """Sum expense amounts without converting away their Decimal precision."""
    return sum((expense.amount for expense in expenses), Decimal("0.00"))
