from decimal import Decimal
from datetime import date, timedelta
import json

from django.contrib import messages
from django.contrib.auth import authenticate, login
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.db.models import Case, IntegerField, Q, Sum, Value, When
from django.http import JsonResponse, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import (
    CustomUserCreationForm,
    ExpenseForm,
    BudgetForm,
    SavingGoalForm,
    SavingGoalContributionForm,
    ExpenseReportFilterForm,
    ProfileForm,
)
from .models import Expense, Budget, SavingGoal, RecurrenceAction, UserProfile, IncomeCreditLog
from .services.automation import (
    apply_manual_contribution,
    next_scheduled_income_date,
    sync_financial_automations,
)
from .services.categorizer import suggest_category as categorize_expense
from .services import advance_recurring_expenses, ensure_recurring_defaults, build_report_filename, filter_expenses_for_report
from .services.calendar import build_month_calendar
from .services.charts import build_monthly_accumulation_series
from .services.exporters import build_pdf_report, build_xlsx_report
from .services.recurring import record_recurrence_action, suggest_monthly_recurrence
from .services.projection import (
    calculate_month_comparison,
    calculate_month_projection,
    previous_month_cutoff_date,
    total_previous_month_to_date,
)


def _get_user_budget(user):
    """Helper function to get user's budget or None."""
    return Budget.objects.filter(user=user).first()


def _get_user_currency_meta(user):
    """Helper function to get user's currency metadata dictionary."""
    profile = UserProfile.objects.filter(user=user).only("currency").first()
    code = profile.currency if profile else UserProfile.CURRENCY_CLP
    return UserProfile.get_currency_meta(code)


def _ordered_saving_goals(user):
    """Order saving goals by pinned state, then priority (Alta > Media > Baja), then newest."""
    return SavingGoal.objects.filter(user=user).annotate(
        _priority_rank=Case(
            When(priority=SavingGoal.PRIORITY_HIGH, then=Value(1)),
            When(priority=SavingGoal.PRIORITY_MEDIUM, then=Value(2)),
            default=Value(3),
            output_field=IntegerField(),
        )
    ).order_by("-is_pinned", "_priority_rank", "-created_at")


def _sync_recurring_expenses(user):
    return advance_recurring_expenses(user)


@login_required
def index(request):
    _sync_recurring_expenses(request.user)
    sync_financial_automations(request.user)
    expenses = Expense.objects.active().filter(user=request.user)
    today = timezone.localdate()
    month_start = today.replace(day=1)
    previous_month_cutoff_day = previous_month_cutoff_date(today).day

    total_expenses = expenses.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    total_this_month = expenses.filter(
        date__year=today.year,
        date__month=today.month,
    ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    # Future-dated entries must not inflate the projection's daily spending rate.
    spent_through_today = expenses.filter(
        date__gte=month_start,
        date__lte=today,
    ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    previous_month_total = total_previous_month_to_date(expenses, today)
    month_comparison = calculate_month_comparison(
        spent_through_today,
        previous_month_total,
    )
    latest_expenses = expenses[:4]
    
    # Get or create budget for user
    budget = _get_user_budget(request.user)
    monthly_budget = budget.monthly_budget if budget else None
    month_projection = calculate_month_projection(
        spent_through_today,
        monthly_budget,
        today,
    )
    remaining_budget = None
    budget_percentage = 0
    
    if monthly_budget:
        remaining_budget = monthly_budget - total_this_month
        budget_percentage = min(int((total_this_month / monthly_budget * 100)), 100) if monthly_budget > 0 else 0
    profile = UserProfile.objects.filter(user_id=request.user.pk).only("budget_alert_threshold").first()
    budget_alert_threshold = (
        profile.budget_alert_threshold
        if profile
        else UserProfile.DEFAULT_BUDGET_ALERT_THRESHOLD
    )

    # Get saving goals for user (pinned first, then priority Alta > Media > Baja)
    saving_goals = _ordered_saving_goals(request.user)
    upcoming_fixed_expenses = expenses.filter(date__gte=today).order_by("date")[:5]
    upcoming_recurring_templates = expenses.filter(
        is_recurring=True,
        next_occurrence__isnull=False,
        next_occurrence__gte=today,
    ).exclude(
        pk__in=RecurrenceAction.objects.filter(
            action=RecurrenceAction.ACTION_CANCEL,
        ).values("template_id")
    ).order_by("next_occurrence")[:5]

    data = {
        "total_expenses": total_expenses,
        "total_this_month": total_this_month,
        "expense_count": expenses.count(),
        "latest_expenses": latest_expenses,
        "monthly_budget": monthly_budget,
        "remaining_budget": remaining_budget,
        "budget_percentage": budget_percentage,
        "budget_alert_threshold": budget_alert_threshold,
        "budget_alert_triggered": bool(
            monthly_budget
            and budget_alert_threshold
            and budget_percentage >= budget_alert_threshold
        ),
        "budget": budget,
        "month_projection": month_projection,
        "month_comparison": month_comparison,
        "reference_date": today,
        "previous_month_cutoff_day": previous_month_cutoff_day,
        "saving_goals": saving_goals,
        "upcoming_fixed_expenses": upcoming_fixed_expenses,
        "upcoming_recurring_templates": upcoming_recurring_templates,
    }
    return render(request, "core/index.html", data)


@login_required
def charts(request):
    _sync_recurring_expenses(request.user)
    expenses = Expense.objects.active().filter(user=request.user)
    today = timezone.localdate()
    month_start = today.replace(day=1)
    budget = _get_user_budget(request.user)
    monthly_budget = (
        budget.monthly_budget
        if budget and budget.monthly_budget > 0
        else None
    )
    total_expenses = expenses.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    months_with_expenses = expenses.dates("date", "month").count()
    average_monthly_expenses = (
        total_expenses / Decimal(months_with_expenses)
        if months_with_expenses
        else Decimal("0.00")
    )
    daily_totals = {
        row["date"]: row["total"]
        for row in expenses.filter(
            date__gte=month_start,
            date__lte=today,
        ).values("date").annotate(total=Sum("amount")).order_by("date")
    }

    data = {
        "average_monthly_expenses": average_monthly_expenses,
        "months_with_expenses": months_with_expenses,
        "total_this_month": expenses.filter(date__gte=month_start).aggregate(total=Sum("amount"))["total"] or Decimal("0.00"),
        "expense_count": expenses.count(),
        "monthly_budget": monthly_budget,
        "reference_date": today,
        "monthly_accumulation_data": build_monthly_accumulation_series(
            daily_totals,
            monthly_budget,
            today,
        ),
    }
    return render(request, "core/charts.html", data)

def custom_logout(request):
    """Handle user logout and redirect to login page."""
    logout(request)
    return redirect("login")


def register(request):
    """Handle user registration."""
    data = {"form": CustomUserCreationForm()}

    if request.method == "POST":
        formulario = CustomUserCreationForm(data=request.POST)
        if formulario.is_valid():
            formulario.save()
            usuario = authenticate(
                username=formulario.cleaned_data["username"],
                password=formulario.cleaned_data["password1"],
            )
            login(request, usuario)
            return redirect(to="dashboard")
        data["form"] = formulario

    return render(request, "registration/register.html", data)


def home(request):
    """Landing page for non-authenticated users"""
    if request.user.is_authenticated:
        return redirect("dashboard")
    return render(request, "core/home.html")


@login_required
def expense_list(request):
    """Display list of user's expenses with filtering options."""
    _sync_recurring_expenses(request.user)
    expenses = Expense.objects.active().filter(user=request.user)
    
    # Filter by category
    category = request.GET.get('category')
    if category and category != '':
        expenses = expenses.filter(category=category)
    
    # Filter by month/year (format: YYYY-MM)
    month = request.GET.get('month')
    if month and month != '':
        try:
            year, month_num = month.split('-')
            expenses = expenses.filter(date__year=int(year), date__month=int(month_num))
        except (ValueError, AttributeError):
            pass
    
    # Search by title or description
    search = request.GET.get('search')
    if search and search != '':
        expenses = expenses.filter(
            Q(title__icontains=search) | Q(description__icontains=search)
        )
    
    context = {
        "expenses": expenses,
        "categories": Expense.CATEGORY_CHOICES,
        "selected_category": category or '',
        "selected_month": month or '',
        "search_query": search or '',
        "report_form": ExpenseReportFilterForm(initial={"scope": "filtered", "category": category or ''}),
    }
    return render(request, "core/expenses/expense_list.html", context)


@login_required
def expense_detail(request, expense_id):
    """Display details of a specific expense."""
    _sync_recurring_expenses(request.user)
    expense = get_object_or_404(Expense.objects.active(), id=expense_id, user=request.user)
    return render(request, "core/expenses/expense_detail.html", {"expense": expense})


@login_required
def expense_create(request):
    """Create a new expense."""
    currency_meta = _get_user_currency_meta(request.user)
    if request.method == "POST":
        form_data = request.POST.copy()
        if not form_data.get("date"):
            form_data["date"] = timezone.localdate().isoformat()
        form = ExpenseForm(form_data, currency_meta=currency_meta)
    else:
        form = ExpenseForm(initial={"date": timezone.localdate()}, currency_meta=currency_meta)
    budget = _get_user_budget(request.user)
    
    if request.method == "POST" and form.is_valid():
        expense = form.save(commit=False)
        expense.user = request.user
        ensure_recurring_defaults(expense)
        expense.save()
        messages.success(request, "Gasto creado correctamente.")
        return redirect("expense_list")
    
    return render(
        request,
        "core/expenses/expense_form.html",
        {
            "form": form,
            "page_title": "Create Expense",
            "monthly_budget": budget.monthly_budget if budget else None,
        },
    )


@login_required
def expense_update(request, expense_id):
    """Update an existing expense."""
    expense = get_object_or_404(Expense.objects.active(), id=expense_id, user=request.user)
    currency_meta = _get_user_currency_meta(request.user)
    form = ExpenseForm(request.POST or None, instance=expense, currency_meta=currency_meta)
    budget = _get_user_budget(request.user)
    
    if request.method == "POST" and form.is_valid():
        updated_expense = form.save(commit=False)
        ensure_recurring_defaults(updated_expense)
        updated_expense.save()
        messages.success(request, "Gasto actualizado correctamente.")
        return redirect("expense_list")
    
    return render(
        request,
        "core/expenses/expense_form.html",
        {
            "form": form,
            "page_title": "Edit Expense",
            "monthly_budget": budget.monthly_budget if budget else None,
        },
    )


@login_required
@require_POST
def expense_suggest_category(request):
    try:
        payload = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "El cuerpo debe ser JSON válido."}, status=400)

    if not isinstance(payload, dict):
        return JsonResponse({"error": "El cuerpo debe ser un objeto JSON."}, status=400)

    title = payload.get("title", "")
    description = payload.get("description", "")
    if not isinstance(title, str) or not isinstance(description, str):
        return JsonResponse({"error": "Título y descripción deben ser texto."}, status=400)
    if len(title) > 120 or len(description) > 2000:
        return JsonResponse({"error": "Título o descripción demasiado largos."}, status=400)

    suggestion = categorize_expense(request.user, title, description)
    suggestion["suggest_monthly_recurrence"] = suggest_monthly_recurrence(
        title,
        description,
        suggestion["category"],
    )
    return JsonResponse(suggestion)


@login_required
@require_POST
def expense_recurrence_action(request, expense_id):
    expense = get_object_or_404(
        Expense.objects.active(),
        id=expense_id,
        user=request.user,
        recurrence_parent__isnull=False,
        recurrence_parent__is_recurring=True,
        recurrence_parent__user=request.user,
    )
    try:
        action, created = record_recurrence_action(expense, request.POST.get("action"))
    except ValueError as error:
        messages.error(request, str(error))
        return redirect("expense_list")

    if created:
        request.session["recurrence_undo_token"] = str(action.undo_token)
        request.session["recurrence_undo_expires_at"] = int(
            (action.created_at + timedelta(seconds=10)).timestamp() * 1000
        )
        if action.action == RecurrenceAction.ACTION_SKIP:
            message = "Ocurrencia quitada solo este mes."
        else:
            message = "Recurrencia cancelada desde este mes en adelante."
        messages.success(request, message, extra_tags="recurrence-undo")
    else:
        messages.info(request, "Esta acción de recurrencia ya estaba aplicada.")

    return redirect("expense_list")


@login_required
@require_POST
def undo_recurrence_action(request):
    token = request.POST.get("token")
    action = get_object_or_404(
        RecurrenceAction,
        undo_token=token,
        template__user=request.user,
    )
    if timezone.now() > action.created_at + timedelta(seconds=10):
        messages.error(request, "El plazo para deshacer esta acción ya terminó.")
    else:
        action.delete()
        messages.success(request, "Acción de recurrencia deshecha.")

    if request.session.get("recurrence_undo_token") == token:
        request.session.pop("recurrence_undo_token", None)
        request.session.pop("recurrence_undo_expires_at", None)
    return redirect("expense_list")


@login_required
def expense_delete(request, expense_id):
    expense = get_object_or_404(Expense.objects.active(), id=expense_id, user=request.user)
    if request.method == "POST":
        expense.delete()
        messages.success(request, "Gasto eliminado correctamente.")
        return redirect("expense_list")
    return render(request, "core/expenses/expense_confirm_delete.html", {"expense": expense})


@login_required
def expense_calendar(request):
    _sync_recurring_expenses(request.user)
    current_date = timezone.localdate()
    year = request.GET.get("year")
    month = request.GET.get("month")
    category = request.GET.get("category") or ""

    try:
        year = int(year) if year else current_date.year
        month = int(month) if month else current_date.month
    except ValueError:
        year = current_date.year
        month = current_date.month

    calendar_data = build_month_calendar(request.user, year=year, month=month, category=category or None)
    month_start = calendar_data["month_start"]
    previous_month = month_start.replace(day=1) - timedelta(days=1)
    next_month = month_start.replace(day=28) + timedelta(days=4)
    next_month = next_month.replace(day=1)

    return render(
        request,
        "core/expenses/expense_calendar.html",
        {
            **calendar_data,
            "categories": Expense.CATEGORY_CHOICES,
            "selected_category": category,
            "selected_category_label": dict(Expense.CATEGORY_CHOICES).get(category, "Todas las categorías"),
            "previous_month": previous_month,
            "next_month": next_month,
        },
    )


@login_required
def export_expenses_pdf(request):
    _sync_recurring_expenses(request.user)
    form = ExpenseReportFilterForm(request.GET or None)
    form.is_valid()
    expenses = filter_expenses_for_report(request.user, form.cleaned_data if form.is_valid() else {})
    pdf_bytes = build_pdf_report(request.user, expenses)
    filename = build_report_filename(request.user, "pdf")
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@login_required
def export_expenses_xlsx(request):
    _sync_recurring_expenses(request.user)
    form = ExpenseReportFilterForm(request.GET or None)
    form.is_valid()
    expenses = filter_expenses_for_report(request.user, form.cleaned_data if form.is_valid() else {})
    xlsx_bytes = build_xlsx_report(request.user, expenses)
    filename = build_report_filename(request.user, "xlsx")
    response = HttpResponse(
        xlsx_bytes,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


# API endpoints for charts
@login_required
def api_expenses_by_category(request):
    """Return JSON data for pie chart: expenses by category"""
    expenses = Expense.objects.active().filter(user=request.user)
    
    category_data = {}
    for cat_key, cat_label in Expense.CATEGORY_CHOICES:
        total = expenses.filter(category=cat_key).aggregate(total=Sum("amount"))["total"] or 0
        category_data[cat_label] = float(total)
    
    # Filter out zero values for cleaner chart
    filtered_data = {k: v for k, v in category_data.items() if v > 0}
    
    return JsonResponse({
        "labels": list(filtered_data.keys()),
        "data": list(filtered_data.values()),
    })


@login_required
def api_expenses_by_month(request):
    """Return JSON data for bar chart: expenses by month (last 12 months)."""
    expenses = Expense.objects.active().filter(user=request.user)
    today = timezone.localdate()
    month_labels = []
    monthly_totals = []
    
    # Build labels oldest-first so the X axis always reads chronologically.
    for months_ago in range(11, -1, -1):
        year = today.year
        month = today.month - months_ago
        if month <= 0:
            month += 12
            year -= 1
        
        month_date = date(year, month, 1)
        month_label = month_date.strftime('%b %Y')
        
        total = expenses.filter(
            date__year=month_date.year,
            date__month=month_date.month
        ).aggregate(total=Sum("amount"))["total"] or 0
        
        month_labels.append(month_label)
        monthly_totals.append(float(total))
    
    return JsonResponse({
        "labels": month_labels,
        "data": monthly_totals,
    })


# Budget views
@login_required
def budget_edit(request):
    """View to edit user's monthly budget"""
    budget, _ = Budget.objects.get_or_create(user=request.user)
    currency_meta = _get_user_currency_meta(request.user)
    
    form = BudgetForm(request.POST or None, instance=budget, currency_meta=currency_meta)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Presupuesto actualizado correctamente.")
        return redirect("dashboard")
    
    return render(request, "core/budget_form.html", {"form": form, "budget": budget})


# Profile views
@login_required
def profile_edit(request):
    """View to edit the authenticated user's profile, currency, and automated salary preferences."""
    sync_financial_automations(request.user)
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    budget, _ = Budget.objects.get_or_create(user=request.user)
    currency_meta = profile.currency_meta

    initial = {
        "first_name": request.user.first_name,
        "last_name": request.user.last_name,
        "email": request.user.email,
        "age": profile.age,
        "currency": profile.currency,
        "budget_alert_threshold": profile.budget_alert_threshold,
        "monthly_budget": budget.monthly_budget,
        "monthly_income": profile.monthly_income,
        "income_frequency": profile.income_frequency,
        "payday": profile.payday,
        "payday_second": profile.payday_second,
        "auto_income": profile.auto_income,
    }

    section = request.POST.get("profile_section") if request.method == "POST" else None
    form = ProfileForm(initial=initial, currency_meta=currency_meta, section="budget")
    personal_form = ProfileForm(initial=initial, currency_meta=currency_meta, section="personal")

    if request.method == "POST":
        if section == "personal":
            personal_form = ProfileForm(
                request.POST,
                initial=initial,
                currency_meta=currency_meta,
                section="personal",
            )
            if personal_form.is_valid():
                cleaned = personal_form.cleaned_data
                request.user.first_name = cleaned["first_name"]
                request.user.last_name = cleaned["last_name"]
                request.user.email = cleaned["email"]
                request.user.save(update_fields=["first_name", "last_name", "email"])

                messages.success(request, "Datos personales actualizados correctamente.")
                return redirect("profile_edit")
        elif section == "budget":
            form = ProfileForm(
                request.POST,
                initial=initial,
                currency_meta=currency_meta,
                section="budget",
            )
            if form.is_valid():
                cleaned = form.cleaned_data
                profile.currency = cleaned["currency"]
                profile.budget_alert_threshold = int(cleaned["budget_alert_threshold"])
                profile.monthly_income = cleaned["monthly_income"]
                profile.income_frequency = cleaned["income_frequency"]
                profile.payday = cleaned["payday"]
                profile.payday_second = (
                    cleaned["payday_second"]
                    if cleaned["income_frequency"] == UserProfile.INCOME_FREQUENCY_BIWEEKLY
                    else None
                )
                profile.auto_income = bool(cleaned["auto_income"])
                profile.save(update_fields=[
                    "currency",
                    "budget_alert_threshold",
                    "monthly_income",
                    "income_frequency",
                    "payday",
                    "payday_second",
                    "auto_income",
                    "updated_at",
                ])

                if cleaned["monthly_budget"] is not None:
                    budget.monthly_budget = cleaned["monthly_budget"]
                    budget.save(update_fields=["monthly_budget", "updated_at"])

                sync_financial_automations(request.user)
                messages.success(request, "Moneda, presupuesto y abonos actualizados correctamente.")
                return redirect("profile_edit")
        else:
            # Keep accepting the original combined profile form for existing clients.
            form = ProfileForm(request.POST, initial=initial, currency_meta=currency_meta)
            personal_form = form
            if form.is_valid():
                cleaned = form.cleaned_data
                request.user.first_name = cleaned["first_name"]
                request.user.last_name = cleaned["last_name"]
                request.user.email = cleaned["email"]
                request.user.save(update_fields=["first_name", "last_name", "email"])

                profile.currency = cleaned["currency"]
                profile.budget_alert_threshold = int(cleaned["budget_alert_threshold"])
                profile.monthly_income = cleaned["monthly_income"]
                profile.income_frequency = cleaned["income_frequency"]
                profile.payday = cleaned["payday"]
                profile.payday_second = (
                    cleaned["payday_second"]
                    if cleaned["income_frequency"] == UserProfile.INCOME_FREQUENCY_BIWEEKLY
                    else None
                )
                profile.auto_income = bool(cleaned["auto_income"])
                update_fields = [
                    "currency",
                    "budget_alert_threshold",
                    "monthly_income",
                    "income_frequency",
                    "payday",
                    "payday_second",
                    "auto_income",
                    "updated_at",
                ]
                if "age" in request.POST:
                    profile.age = cleaned["age"]
                    update_fields.append("age")
                profile.save(update_fields=update_fields)

                if cleaned["monthly_budget"] is not None:
                    budget.monthly_budget = cleaned["monthly_budget"]
                    budget.save(update_fields=["monthly_budget", "updated_at"])

                sync_financial_automations(request.user)
                messages.success(request, "Perfil, moneda y preferencias de sueldo actualizados correctamente.")
                return redirect("profile_edit")

    recent_income_credits = IncomeCreditLog.objects.filter(user=request.user)[:3]
    last_income_credit = IncomeCreditLog.objects.filter(user=request.user).first()

    return render(
        request,
        "core/profile_form.html",
        {
            "form": form,
            "personal_form": personal_form,
            "profile": profile,
            "budget": budget,
            "recent_income_credits": recent_income_credits,
            "last_income_credit": last_income_credit,
            "next_income_credit_date": next_scheduled_income_date(profile),
            "budget_alert_amount": (
                budget.monthly_budget * Decimal(profile.budget_alert_threshold) / Decimal("100")
                if profile.budget_alert_threshold
                else None
            ),
            "currency_meta_map": UserProfile.CURRENCY_META,
        },
    )


# Saving Goals views
@login_required
def saving_goals_list(request):
    """View to list all saving goals for the user"""
    sync_financial_automations(request.user)
    currency_meta = _get_user_currency_meta(request.user)
    goals = list(_ordered_saving_goals(request.user).prefetch_related("contributions"))
    goal_items = [
        {
            "goal": goal,
            "edit_form": SavingGoalForm(instance=goal, currency_meta=currency_meta, prefix=f"goal_{goal.pk}"),
        }
        for goal in goals
    ]
    contribution_form = SavingGoalContributionForm(currency_meta=currency_meta)
    return render(
        request,
        "core/saving_goals/goals_list.html",
        {
            "goals": goals,
            "goal_items": goal_items,
            "contribution_form": contribution_form,
        },
    )


@login_required
@require_POST
def saving_goal_contribute(request, pk):
    """Apply a manual money contribution to a saving goal owned by the authenticated user."""
    goal = get_object_or_404(SavingGoal, pk=pk, user=request.user)
    currency_meta = _get_user_currency_meta(request.user)
    form = SavingGoalContributionForm(request.POST, currency_meta=currency_meta)
    if form.is_valid():
        cleaned = form.cleaned_data
        try:
            apply_manual_contribution(
                goal,
                amount=cleaned["amount"],
                note=cleaned.get("note", ""),
                deduct_from_budget=cleaned.get("deduct_from_budget", True),
            )
            messages.success(request, f"Abono registrado en «{goal.title}».")
        except ValueError as error:
            messages.error(request, str(error))
    else:
        first_error = next(iter(form.errors.values()))[0]
        messages.error(request, f"No se pudo registrar el abono: {first_error}")
    return redirect("saving_goals_list")


@login_required
@require_POST
def saving_goal_toggle_pin(request, pk):
    """Toggle pinned priority state for a saving goal owned by the authenticated user."""
    goal = get_object_or_404(SavingGoal, pk=pk, user=request.user)
    goal.is_pinned = not goal.is_pinned
    goal.save(update_fields=["is_pinned", "updated_at"])
    next_view = request.POST.get("next")
    target = "dashboard" if next_view == "dashboard" else "saving_goals_list"
    return redirect(target)


@login_required
def saving_goal_create(request):
    """View to create a new saving goal"""
    currency_meta = _get_user_currency_meta(request.user)
    form = SavingGoalForm(request.POST or None, currency_meta=currency_meta)
    if request.method == "POST" and form.is_valid():
        goal = form.save(commit=False)
        goal.user = request.user
        goal.save()
        messages.success(request, "Meta de ahorro creada correctamente.")
        return redirect("dashboard")
    
    return render(request, "core/saving_goals/goal_form.html", {"form": form, "page_title": "Crear Meta de Ahorro"})


@login_required
def saving_goal_edit(request, pk):
    """View to edit a saving goal (supports both standalone page and modal submissions)."""
    goal = get_object_or_404(SavingGoal, pk=pk, user=request.user)
    currency_meta = _get_user_currency_meta(request.user)
    prefix = request.POST.get("form_prefix") or None
    form = SavingGoalForm(request.POST or None, instance=goal, currency_meta=currency_meta, prefix=prefix)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Meta de ahorro actualizada correctamente.")
        next_view = request.POST.get("next")
        target = "saving_goals_list" if next_view == "saving_goals_list" else "dashboard"
        return redirect(target)
    
    return render(request, "core/saving_goals/goal_form.html", {"form": form, "page_title": "Editar Meta de Ahorro", "goal": goal})


@login_required
def saving_goal_delete(request, pk):
    """View to delete a saving goal"""
    goal = get_object_or_404(SavingGoal, pk=pk, user=request.user)
    if request.method == "POST":
        goal.delete()
        messages.success(request, "Meta de ahorro eliminada correctamente.")
        return redirect("dashboard")
    
    return render(request, "core/saving_goals/goal_confirm_delete.html", {"goal": goal})
