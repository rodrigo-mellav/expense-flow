from calendar import monthrange
from datetime import date
from decimal import Decimal
from typing import TypedDict

from django.db.models import QuerySet, Sum

from ..models import Expense


class MonthProjection(TypedDict):
    days_elapsed: int
    days_in_month: int
    days_remaining: int
    daily_average: Decimal
    projected_total: Decimal
    budget_difference: Decimal | None
    suggested_daily_spend: Decimal | None
    status: str


class MonthComparison(TypedDict):
    current_total: Decimal
    previous_total: Decimal
    amount_saved: Decimal
    percentage_saved: Decimal | None
    status: str


def previous_month_cutoff_date(reference_date: date) -> date:
    """Return the matching day in the previous month, clamped to its last day."""
    if reference_date.month == 1:
        previous_year = reference_date.year - 1
        previous_month = 12
    else:
        previous_year = reference_date.year
        previous_month = reference_date.month - 1

    previous_month_last_day = monthrange(previous_year, previous_month)[1]
    comparison_day = min(reference_date.day, previous_month_last_day)
    return date(previous_year, previous_month, comparison_day)


def total_previous_month_to_date(
    expenses: QuerySet[Expense],
    reference_date: date,
) -> Decimal:
    """Sum previous-month expenses through the matching, safely clamped date."""
    previous_month_cutoff = previous_month_cutoff_date(reference_date)
    return expenses.filter(
        date__gte=previous_month_cutoff.replace(day=1),
        date__lte=previous_month_cutoff,
    ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")


def calculate_month_comparison(
    current_total: Decimal,
    previous_total: Decimal,
) -> MonthComparison:
    """Compare month-to-date totals, leaving percentage undefined without a base."""
    amount_saved = previous_total - current_total
    percentage_saved = (
        amount_saved / previous_total * Decimal("100")
        if previous_total > 0
        else None
    )
    if amount_saved > 0:
        status = "success"
    elif amount_saved < 0:
        status = "warning"
    else:
        status = "neutral"

    return {
        "current_total": current_total,
        "previous_total": previous_total,
        "amount_saved": amount_saved,
        "percentage_saved": percentage_saved,
        "status": status,
    }


def calculate_month_projection(
    total_spent: Decimal,
    monthly_budget: Decimal | None,
    reference_date: date,
) -> MonthProjection:
    """Estimate month-end spending from totals through a valid calendar date."""
    days_in_month = monthrange(reference_date.year, reference_date.month)[1]
    days_elapsed = reference_date.day
    days_remaining = days_in_month - days_elapsed
    # A valid calendar date starts at day 1, so the daily-average divisor is nonzero.
    daily_average = total_spent / days_elapsed
    projected_total = daily_average * days_in_month
    budget_difference = (
        projected_total - monthly_budget if monthly_budget is not None else None
    )

    if monthly_budget is None:
        status = "neutral"
        suggested_daily_spend = None
    else:
        suggested_daily_spend = (
            max(Decimal("0"), monthly_budget - total_spent) / days_remaining
            if days_remaining
            else Decimal("0")
        )
        if budget_difference is not None and budget_difference > 0:
            status = "danger" if total_spent > monthly_budget else "warning"
        else:
            status = "success"

    return {
        "days_elapsed": days_elapsed,
        "days_in_month": days_in_month,
        "days_remaining": days_remaining,
        "daily_average": daily_average,
        "projected_total": projected_total,
        "budget_difference": budget_difference,
        "suggested_daily_spend": suggested_daily_spend,
        "status": status,
    }
