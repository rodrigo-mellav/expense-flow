import calendar
from datetime import date
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from ..models import Budget, IncomeCreditLog, SavingGoal, SavingGoalContribution, UserProfile


def _clamped_month_date(year, month, day):
    last_day = calendar.monthrange(year, month)[1]
    safe_day = max(1, min(int(day), last_day))
    return date(year, month, safe_day)


def next_scheduled_income_date(profile, as_of=None):
    if (
        not profile.auto_income
        or not profile.monthly_income
        or profile.monthly_income <= 0
        or not profile.payday
    ):
        return None

    today = as_of or timezone.localdate()
    year, month = today.year, today.month
    for _ in range(2):
        scheduled_days = [profile.payday]
        if profile.income_frequency == UserProfile.INCOME_FREQUENCY_BIWEEKLY and profile.payday_second:
            scheduled_days.append(profile.payday_second)
        upcoming_dates = [
            _clamped_month_date(year, month, day)
            for day in set(scheduled_days)
        ]
        upcoming_dates = [scheduled_date for scheduled_date in upcoming_dates if scheduled_date > today]
        if upcoming_dates:
            return min(upcoming_dates)

        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1

    return None


def _deduct_from_budget(user, amount):
    budget, _ = Budget.objects.select_for_update().get_or_create(user=user)
    new_budget = max(Decimal("0.00"), (budget.monthly_budget or Decimal("0.00")) - amount)
    budget.monthly_budget = new_budget
    budget.save(update_fields=["monthly_budget", "updated_at"])
    return budget


def apply_manual_contribution(goal, amount, note="", deduct_from_budget=True, contribution_date=None):
    """Apply a manual contribution to a saving goal and optionally deduct from monthly budget."""
    contribution_amount = Decimal(amount)
    if contribution_amount <= 0:
        raise ValueError("El monto del abono debe ser mayor a 0.")

    today = contribution_date or timezone.localdate()

    with transaction.atomic():
        locked_goal = SavingGoal.objects.select_for_update().get(pk=goal.pk, user=goal.user)
        contribution = SavingGoalContribution.objects.create(
            goal=locked_goal,
            amount=contribution_amount,
            date=today,
            source=SavingGoalContribution.SOURCE_MANUAL,
            deducted_from_budget=bool(deduct_from_budget),
            note=(note or "").strip()[:140],
        )
        locked_goal.saved_amount = (locked_goal.saved_amount or Decimal("0.00")) + contribution_amount
        locked_goal.save(update_fields=["saved_amount", "updated_at"])

        if deduct_from_budget:
            _deduct_from_budget(locked_goal.user, contribution_amount)

    return contribution


def sync_auto_income(user, as_of=None):
    """Idempotently credit scheduled salary payments to the user's monthly budget."""
    profile = UserProfile.objects.filter(user=user).first()
    if not profile or not profile.auto_income:
        return 0
    if not profile.monthly_income or profile.monthly_income <= 0 or not profile.payday:
        return 0

    today = as_of or timezone.localdate()
    scheduled_days = [_clamped_month_date(today.year, today.month, profile.payday)]
    if profile.income_frequency == UserProfile.INCOME_FREQUENCY_BIWEEKLY and profile.payday_second:
        second_date = _clamped_month_date(today.year, today.month, profile.payday_second)
        if second_date not in scheduled_days:
            scheduled_days.append(second_date)

    credited_count = 0
    label = "Abono quincenal automático" if profile.income_frequency == UserProfile.INCOME_FREQUENCY_BIWEEKLY else "Sueldo mensual automático"

    for pay_date in sorted(scheduled_days):
        if pay_date > today:
            continue
        try:
            with transaction.atomic():
                credit, created = IncomeCreditLog.objects.get_or_create(
                    user=user,
                    date=pay_date,
                    defaults={
                        "amount": profile.monthly_income,
                        "note": label,
                    },
                )
                if created:
                    budget, _ = Budget.objects.select_for_update().get_or_create(user=user)
                    budget.monthly_budget = (budget.monthly_budget or Decimal("0.00")) + credit.amount
                    budget.save(update_fields=["monthly_budget", "updated_at"])
                    credited_count += 1
        except IntegrityError:
            # Already credited concurrently; stay idempotent.
            continue

    return credited_count


def sync_auto_goal_contributions(user, as_of=None):
    """Idempotently apply scheduled monthly saving goal contributions."""
    today = as_of or timezone.localdate()
    goals = SavingGoal.objects.filter(
        user=user,
        auto_contribute=True,
        auto_amount__gt=0,
        auto_day__isnull=False,
    )

    applied_count = 0
    for goal in goals:
        scheduled_date = _clamped_month_date(today.year, today.month, goal.auto_day)
        if scheduled_date > today:
            continue
        if SavingGoalContribution.objects.filter(
            goal=goal,
            date=scheduled_date,
            source=SavingGoalContribution.SOURCE_AUTO,
        ).exists():
            continue

        try:
            with transaction.atomic():
                locked_goal = SavingGoal.objects.select_for_update().get(pk=goal.pk, user=user)
                remaining = locked_goal.get_remaining()
                if locked_goal.target_amount > 0 and remaining <= 0:
                    continue

                amount = locked_goal.auto_amount
                if locked_goal.target_amount > 0 and amount > remaining:
                    amount = remaining

                if amount <= 0:
                    continue

                SavingGoalContribution.objects.create(
                    goal=locked_goal,
                    amount=amount,
                    date=scheduled_date,
                    source=SavingGoalContribution.SOURCE_AUTO,
                    deducted_from_budget=bool(locked_goal.deduct_from_budget),
                    note="Abono mensual automático",
                )
                locked_goal.saved_amount = (locked_goal.saved_amount or Decimal("0.00")) + amount
                locked_goal.save(update_fields=["saved_amount", "updated_at"])

                if locked_goal.deduct_from_budget:
                    _deduct_from_budget(user, amount)

                applied_count += 1
        except IntegrityError:
            continue

    return applied_count


def sync_financial_automations(user, as_of=None):
    """Run salary credits first, then automated saving goal contributions."""
    credited = sync_auto_income(user, as_of=as_of)
    contributed = sync_auto_goal_contributions(user, as_of=as_of)
    return {"credited": credited, "contributed": contributed}
