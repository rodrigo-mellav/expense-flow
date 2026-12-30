from calendar import monthrange
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import TypedDict


class MonthlyAccumulationSeries(TypedDict):
    labels: list[str]
    cumulative_spending: list[Decimal]
    expected_budget_pace: list[Decimal | None]
    has_budget: bool


def build_monthly_accumulation_series(
    daily_totals: Mapping[date, Decimal],
    monthly_budget: Decimal | None,
    reference_date: date,
) -> MonthlyAccumulationSeries:
    """Build exact cumulative spending and optional linear budget pace through a date."""
    days_in_month = monthrange(reference_date.year, reference_date.month)[1]
    cumulative_total = Decimal("0.00")
    labels = []
    cumulative_spending = []
    expected_budget_pace = []

    for day in range(1, reference_date.day + 1):
        current_date = reference_date.replace(day=day)
        cumulative_total += daily_totals.get(current_date, Decimal("0.00"))
        labels.append(f"{day:02d}")
        cumulative_spending.append(cumulative_total)
        expected_budget_pace.append(
            monthly_budget * Decimal(day) / Decimal(days_in_month)
            if monthly_budget is not None
            else None
        )

    return {
        "labels": labels,
        "cumulative_spending": cumulative_spending,
        "expected_budget_pace": expected_budget_pace,
        "has_budget": monthly_budget is not None,
    }
