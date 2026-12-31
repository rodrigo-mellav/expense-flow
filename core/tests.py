from decimal import Decimal
from datetime import date, datetime
import json
import re
from pathlib import Path
import tempfile
from unittest.mock import Mock, patch

import joblib
import numpy as np
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.http import Http404, HttpResponse
from django.template.loader import get_template
from django.test import RequestFactory, TestCase, override_settings
from django.urls import resolve, reverse
from django.utils import timezone

from .models import Budget, Expense, RecurrenceAction, SavingGoal, UserProfile
from .management.commands.seed_projection_history import SEED_DESCRIPTION
from .services.categorizer import suggest_category
from .services.recurring import (
	advance_recurring_expenses,
	suggest_monthly_recurrence,
)
from .services.projection import (
	calculate_month_comparison,
	calculate_month_projection,
	total_previous_month_to_date,
)
from .services.reports import filter_expenses_for_report
from .views import (
	api_expenses_by_month,
	charts,
	expense_create,
	expense_detail,
	expense_calendar,
	expense_list,
	index,
)


class MonthProjectionTests(TestCase):
	def test_projection_stays_under_monthly_budget(self):
		projection = calculate_month_projection(
			Decimal("100.00"),
			Decimal("1000.00"),
			date(2026, 4, 10),
		)

		self.assertEqual(projection["days_elapsed"], 10)
		self.assertEqual(projection["days_in_month"], 30)
		self.assertEqual(projection["days_remaining"], 20)
		self.assertEqual(projection["daily_average"], Decimal("10"))
		self.assertEqual(projection["projected_total"], Decimal("300"))
		self.assertEqual(projection["budget_difference"], Decimal("-700.00"))
		self.assertEqual(projection["suggested_daily_spend"], Decimal("45"))
		self.assertEqual(projection["status"], "success")

	def test_projection_exceeds_budget(self):
		projection = calculate_month_projection(
			Decimal("600.00"),
			Decimal("500.00"),
			date(2026, 4, 10),
		)

		self.assertEqual(projection["budget_difference"], Decimal("1300.00"))
		self.assertEqual(projection["suggested_daily_spend"], Decimal("0"))
		self.assertEqual(projection["status"], "danger")

	def test_projection_warns_before_budget_is_reached(self):
		projection = calculate_month_projection(
			Decimal("200.00"),
			Decimal("500.00"),
			date(2026, 4, 10),
		)

		self.assertEqual(projection["budget_difference"], Decimal("100.00"))
		self.assertEqual(projection["suggested_daily_spend"], Decimal("15"))
		self.assertEqual(projection["status"], "warning")

	def test_projection_without_budget(self):
		projection = calculate_month_projection(
			Decimal("120.00"),
			None,
			date(2026, 4, 12),
		)

		self.assertEqual(projection["projected_total"], Decimal("300"))
		self.assertIsNone(projection["budget_difference"])
		self.assertIsNone(projection["suggested_daily_spend"])
		self.assertEqual(projection["status"], "neutral")

	def test_projection_keeps_decimal_precision_and_handles_zero_spend(self):
		projection = calculate_month_projection(
			Decimal("1234.56"),
			Decimal("5000.00"),
			date(2026, 4, 10),
		)

		self.assertEqual(projection["daily_average"], Decimal("123.456"))
		self.assertEqual(projection["projected_total"], Decimal("3703.680"))
		self.assertEqual(projection["budget_difference"], Decimal("-1296.320"))
		self.assertEqual(projection["suggested_daily_spend"], Decimal("188.272"))

		zero_spend = calculate_month_projection(
			Decimal("0.00"),
			Decimal("300.00"),
			date(2026, 4, 10),
		)
		self.assertEqual(zero_spend["daily_average"], Decimal("0"))
		self.assertEqual(zero_spend["projected_total"], Decimal("0"))
		self.assertEqual(zero_spend["suggested_daily_spend"], Decimal("15"))

		last_day = calculate_month_projection(
			Decimal("100.00"),
			Decimal("150.00"),
			date(2026, 4, 30),
		)
		self.assertEqual(last_day["days_remaining"], 0)
		self.assertEqual(last_day["suggested_daily_spend"], Decimal("0"))

	def test_projection_handles_first_day_of_leap_month(self):
		projection = calculate_month_projection(
			Decimal("10.00"),
			None,
			date(2028, 2, 1),
		)

		self.assertEqual(projection["days_elapsed"], 1)
		self.assertEqual(projection["days_in_month"], 29)
		self.assertEqual(projection["daily_average"], Decimal("10.00"))
		self.assertEqual(projection["projected_total"], Decimal("290.00"))


class MonthProjectionViewTests(TestCase):
	def test_future_expenses_do_not_change_projection_daily_average(self):
		user = User.objects.create_user(username="projection", password="test12345")
		Expense.objects.create(
			user=user,
			title="Gasto registrado",
			amount=Decimal("100.00"),
			category=Expense.CATEGORY_OTHER,
			date=date(2026, 4, 5),
		)
		Expense.objects.create(
			user=user,
			title="Gasto futuro",
			amount=Decimal("900.00"),
			category=Expense.CATEGORY_OTHER,
			date=date(2026, 4, 20),
		)
		request = RequestFactory().get(reverse("dashboard"))
		request.user = user

		with (
			patch("core.views._sync_recurring_expenses"),
			patch("core.views.sync_financial_automations"),
			patch("core.views.timezone.localdate", return_value=date(2026, 4, 10)),
			patch("core.views.render", return_value=HttpResponse()) as render_view,
		):
			response = index(request)

		self.assertEqual(response.status_code, 200)
		dashboard_context = render_view.call_args.args[2]
		self.assertEqual(
			dashboard_context["month_projection"]["daily_average"],
			Decimal("10"),
		)
		self.assertEqual(dashboard_context["total_this_month"], Decimal("1000"))

	def test_dashboard_shows_decimal_budget_available_for_current_month(self):
		user = User.objects.create_user(username="available-budget", password="test12345")
		Budget.objects.create(user=user, monthly_budget=Decimal("550000.00"))
		for expense_date, amount in (
			(date(2026, 3, 31), "10000.00"),
			(date(2026, 4, 5), "26500.00"),
			(date(2026, 5, 1), "9000.00"),
		):
			Expense.objects.create(
				user=user,
				title="Gasto",
				amount=Decimal(amount),
				category=Expense.CATEGORY_OTHER,
				date=expense_date,
			)

		request = RequestFactory().get(reverse("dashboard"))
		request.user = user
		with (
			patch("core.views._sync_recurring_expenses"),
			patch("core.views.sync_financial_automations"),
			patch("core.views.timezone.localdate", return_value=date(2026, 4, 10)),
			patch("core.views.render", return_value=HttpResponse()) as render_view,
		):
			response = index(request)

		self.assertEqual(response.status_code, 200)
		dashboard_context = render_view.call_args.args[2]
		self.assertEqual(dashboard_context["total_this_month"], Decimal("26500.00"))
		self.assertEqual(dashboard_context["remaining_budget"], Decimal("523500.00"))
		self.assertEqual(dashboard_context["expense_count"], 3)

	def test_dashboard_shows_no_budget_state_when_budget_is_not_configured(self):
		user = User.objects.create_user(username="no-budget", password="test12345")
		request = RequestFactory().get(reverse("dashboard"))
		request.user = user
		with (
			patch("core.views._sync_recurring_expenses"),
			patch("core.views.sync_financial_automations"),
			patch("core.views.timezone.localdate", return_value=date(2026, 4, 10)),
			patch("core.views.render", return_value=HttpResponse()) as render_view,
		):
			response = index(request)

		self.assertEqual(response.status_code, 200)
		dashboard_context = render_view.call_args.args[2]
		self.assertIsNone(dashboard_context["monthly_budget"])
		self.assertIsNone(dashboard_context["remaining_budget"])


class MonthComparisonTests(TestCase):
	def setUp(self):
		self.user = User.objects.create_user(username="month-comparison", password="test12345")

	def create_expense(self, expense_date, amount):
		return Expense.objects.create(
			user=self.user,
			title="Comparación mensual",
			amount=Decimal(amount),
			category=Expense.CATEGORY_OTHER,
			date=expense_date,
		)

	def test_previous_month_total_and_comparison_with_expenses(self):
		self.create_expense(date(2026, 3, 10), "100.00")
		self.create_expense(date(2026, 3, 16), "500.00")
		self.create_expense(date(2026, 4, 10), "60.00")
		expenses = Expense.objects.filter(user=self.user)

		previous_total = total_previous_month_to_date(expenses, date(2026, 4, 15))
		comparison = calculate_month_comparison(Decimal("75.00"), previous_total)

		self.assertEqual(previous_total, Decimal("100.00"))
		self.assertEqual(comparison["amount_saved"], Decimal("25.00"))
		self.assertEqual(comparison["percentage_saved"], Decimal("25.00"))
		self.assertEqual(comparison["status"], "success")

	def test_zero_previous_month_has_no_percentage_base(self):
		self.create_expense(date(2026, 4, 10), "75.00")
		expenses = Expense.objects.filter(user=self.user)

		previous_total = total_previous_month_to_date(expenses, date(2026, 4, 15))
		comparison = calculate_month_comparison(Decimal("75.00"), previous_total)

		self.assertEqual(previous_total, Decimal("0.00"))
		self.assertEqual(comparison["amount_saved"], Decimal("-75.00"))
		self.assertIsNone(comparison["percentage_saved"])
		self.assertEqual(comparison["status"], "warning")

	def test_previous_month_cutoff_clamps_to_shorter_month_and_same_day(self):
		self.create_expense(date(2026, 2, 28), "20.00")
		self.create_expense(date(2026, 3, 30), "30.00")
		self.create_expense(date(2026, 3, 31), "40.00")
		expenses = Expense.objects.filter(user=self.user)

		with self.subTest(reference_date=date(2026, 3, 31)):
			self.assertEqual(
				total_previous_month_to_date(expenses, date(2026, 3, 31)),
				Decimal("20.00"),
			)
		with self.subTest(reference_date=date(2026, 4, 30)):
			self.assertEqual(
				total_previous_month_to_date(expenses, date(2026, 4, 30)),
				Decimal("30.00"),
			)

	def test_previous_month_total_handles_year_rollover(self):
		self.create_expense(date(2025, 12, 15), "50.00")
		self.create_expense(date(2025, 12, 16), "100.00")
		expenses = Expense.objects.filter(user=self.user)

		self.assertEqual(
			total_previous_month_to_date(expenses, date(2026, 1, 15)),
			Decimal("50.00"),
		)


class MonthlyAccumulationChartTests(TestCase):
	def setUp(self):
		self.user = User.objects.create_user(username="monthly-chart", password="test12345")

	def create_expense(self, expense_date, amount):
		return Expense.objects.create(
			user=self.user,
			title="Gasto para gráfico",
			amount=Decimal(amount),
			category=Expense.CATEGORY_OTHER,
			date=expense_date,
		)

	def test_average_monthly_spending_uses_decimal_month_totals(self):
		self.create_expense(date(2026, 1, 4), "100.00")
		self.create_expense(date(2026, 1, 18), "50.00")
		self.create_expense(date(2026, 3, 8), "150.00")
		self.create_expense(date(2026, 6, 3), "300.00")
		request = RequestFactory().get(reverse("charts"))
		request.user = self.user

		with (
			patch("core.views._sync_recurring_expenses"),
			patch("core.views.timezone.localdate", return_value=date(2026, 6, 3)),
			patch("core.views.render", return_value=HttpResponse()) as render_view,
		):
			response = charts(request)

		self.assertEqual(response.status_code, 200)
		context = render_view.call_args.args[2]
		self.assertEqual(context["average_monthly_expenses"], Decimal("200"))
		self.assertEqual(context["months_with_expenses"], 3)
		self.assertEqual(context["total_this_month"], Decimal("300.00"))
		self.assertEqual(context["expense_count"], 4)

	def test_average_monthly_spending_without_expenses_is_zero(self):
		request = RequestFactory().get(reverse("charts"))
		request.user = self.user

		with (
			patch("core.views._sync_recurring_expenses"),
			patch("core.views.timezone.localdate", return_value=date(2026, 6, 3)),
			patch("core.views.render", return_value=HttpResponse()) as render_view,
		):
			response = charts(request)

		self.assertEqual(response.status_code, 200)
		context = render_view.call_args.args[2]
		self.assertEqual(context["average_monthly_expenses"], Decimal("0.00"))
		self.assertEqual(context["months_with_expenses"], 0)
		self.assertEqual(context["expense_count"], 0)

	def test_monthly_accumulation_uses_local_cutoff_and_budget_pace(self):
		Budget.objects.create(user=self.user, monthly_budget=Decimal("3000.00"))
		self.create_expense(date(2026, 6, 1), "100.25")
		self.create_expense(date(2026, 6, 3), "10.25")
		self.create_expense(date(2026, 6, 4), "900.00")

		request = RequestFactory().get(reverse("charts"))
		request.user = self.user
		with (
			patch("core.views._sync_recurring_expenses"),
			patch("core.views.timezone.localdate", return_value=date(2026, 6, 3)),
			patch("core.views.render", return_value=HttpResponse()) as render_view,
		):
			response = charts(request)

		self.assertEqual(response.status_code, 200)
		context = render_view.call_args.args[2]
		series = context["monthly_accumulation_data"]
		self.assertEqual(series["labels"], ["01", "02", "03"])
		self.assertEqual(
			series["cumulative_spending"],
			[Decimal("100.25"), Decimal("100.25"), Decimal("110.50")],
		)
		self.assertEqual(
			series["expected_budget_pace"],
			[Decimal("100"), Decimal("200"), Decimal("300")],
		)
		self.assertTrue(series["has_budget"])

	def test_monthly_evolution_labels_are_chronological_across_year_boundary(self):
		request = RequestFactory().get(reverse("api_expenses_by_month"))
		request.user = self.user

		with patch("core.views.timezone.localdate", return_value=date(2027, 1, 15)):
			response = api_expenses_by_month(request)

		labels = json.loads(response.content)["labels"]
		months = [datetime.strptime(label, "%b %Y") for label in labels]
		self.assertEqual(len(months), 12)
		self.assertEqual(months, sorted(months))

	def test_monthly_accumulation_without_budget_has_no_reference_line(self):
		self.create_expense(date(2026, 6, 2), "50.00")
		request = RequestFactory().get(reverse("charts"))
		request.user = self.user

		with (
			patch("core.views._sync_recurring_expenses"),
			patch("core.views.timezone.localdate", return_value=date(2026, 6, 3)),
			patch("core.views.render", return_value=HttpResponse()) as render_view,
		):
			charts(request)

		series = render_view.call_args.args[2]["monthly_accumulation_data"]
		self.assertFalse(series["has_budget"])
		self.assertEqual(series["expected_budget_pace"], [None, None, None])


class SeedProjectionHistoryCommandTests(TestCase):
	def setUp(self):
		self.user = User.objects.create_user(username="demo", password="test12345")

	def seeded_expenses(self, user):
		return Expense.objects.filter(user=user, description=SEED_DESCRIPTION)

	def test_missing_user_reports_a_command_error(self):
		with self.assertRaisesMessage(CommandError, "No existe el usuario"):
			call_command("seed_projection_history", username="missing-demo")

	def month_total(self, user, month, cutoff_day=None):
		expenses = self.seeded_expenses(user).filter(
			date__year=2026,
			date__month=month,
		)
		if cutoff_day is not None:
			expenses = expenses.filter(date__day__lte=cutoff_day)
		return sum(expenses.values_list("amount", flat=True), Decimal("0.00"))

	def test_default_seed_is_idempotent_and_preserves_existing_budget(self):
		Budget.objects.create(
			user=self.user,
			monthly_budget=Decimal("600000.00"),
		)

		call_command("seed_projection_history")
		call_command("seed_projection_history")

		self.assertEqual(self.seeded_expenses(self.user).count(), 41)
		self.assertEqual(self.month_total(self.user, 9), Decimal("345000.00"))
		self.assertEqual(self.month_total(self.user, 10), Decimal("415000.00"))
		self.assertEqual(self.month_total(self.user, 10, 30), Decimal("402000.00"))
		self.assertEqual(self.month_total(self.user, 11), Decimal("388000.00"))
		self.assertEqual(self.user.budget.monthly_budget, Decimal("600000.00"))

	def test_reset_only_replaces_seed_expenses_for_requested_user(self):
		other_user = User.objects.create_user(username="other-demo", password="test12345")
		call_command("seed_projection_history", username="other-demo")
		unrelated_expense = Expense.objects.create(
			user=self.user,
			title="Gasto propio",
			amount=Decimal("1000.00"),
			category=Expense.CATEGORY_OTHER,
			date=date(2026, 10, 10),
		)

		call_command("seed_projection_history", username="demo")
		call_command("seed_projection_history", username="demo", reset=True)

		self.assertEqual(self.seeded_expenses(self.user).count(), 41)
		self.assertTrue(Expense.objects.filter(pk=unrelated_expense.pk).exists())
		self.assertEqual(self.seeded_expenses(other_user).count(), 41)
		self.assertEqual(self.user.budget.monthly_budget, Decimal("550000.00"))


class ExpenseListFolderTests(TestCase):
	def setUp(self):
		self.user = User.objects.create_user(username="expense-folders", password="test12345")

	def create_expense(self, title, category, amount, day):
		return Expense.objects.create(
			user=self.user,
			title=title,
			amount=Decimal(amount),
			category=category,
			date=date(2026, 12, day),
		)

	def get_list_response(self, query=None):
		request = RequestFactory().get(reverse("expense_list"), data=query or {})
		request.user = self.user
		request.resolver_match = resolve(request.path_info)

		def render_template(request, template_name, context):
			context.update(
				{
					"request": request,
					"user": self.user,
					"user_currency": UserProfile.get_currency_meta(UserProfile.CURRENCY_CLP),
					"messages": [],
					"csrf_token": "test-token",
				}
			)
			return HttpResponse(get_template(template_name).render(context))

		with (
			patch("core.views._sync_recurring_expenses"),
			patch("core.views.render", side_effect=render_template),
		):
			return expense_list(request)

	def test_search_expands_folder_and_shows_subtotal_and_remaining_rows_control(self):
		for day in range(1, 7):
			self.create_expense(
				"Compra supermercado",
				Expense.CATEGORY_FOOD,
				"1000.00",
				day,
			)

		response = self.get_list_response({"search": "supermercado"})

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'id="expense-folder-food" open')
		self.assertContains(response, "6 gastos")
		self.assertContains(response, "$6.000")
		self.assertContains(response, "Ver 1 gasto más")
		self.assertContains(response, 'class="ef-row ef-expense-list-row is-overflow"')

	def test_category_filter_expands_matching_folder_but_unfiltered_folders_start_closed(self):
		self.create_expense("Compra de comida", Expense.CATEGORY_FOOD, "1200.00", 1)
		self.create_expense("Viaje en metro", Expense.CATEGORY_TRANSPORT, "800.00", 2)

		unfiltered_response = self.get_list_response()
		self.assertContains(unfiltered_response, 'id="expense-folder-food">')
		self.assertNotContains(unfiltered_response, 'id="expense-folder-food" open')

		filtered_response = self.get_list_response({"category": Expense.CATEGORY_TRANSPORT})
		self.assertContains(filtered_response, 'id="expense-folder-transport" open')


class RecentExpenseGroupingTests(TestCase):
	def setUp(self):
		self.user = User.objects.create_user(username="recent-groups", password="test12345")

	def test_recent_expenses_render_in_category_groups_with_subtotals(self):
		Expense.objects.create(
			user=self.user,
			title="Pan",
			amount=Decimal("1500.00"),
			category=Expense.CATEGORY_FOOD,
			date=date(2026, 12, 29),
		)
		Expense.objects.create(
			user=self.user,
			title="Almuerzo",
			amount=Decimal("3000.00"),
			category=Expense.CATEGORY_FOOD,
			date=date(2026, 12, 30),
		)
		Expense.objects.create(
			user=self.user,
			title="Metro",
			amount=Decimal("700.00"),
			category=Expense.CATEGORY_TRANSPORT,
			date=date(2026, 12, 28),
		)

		request = RequestFactory().get(reverse("dashboard"))
		request.user = self.user
		request.resolver_match = resolve(request.path_info)

		def render_template(request, template_name, context):
			context.update(
				{
					"request": request,
					"user": self.user,
					"user_currency": UserProfile.get_currency_meta(UserProfile.CURRENCY_CLP),
					"messages": [],
					"csrf_token": "test-token",
				}
			)
			return HttpResponse(get_template(template_name).render(context))

		with (
			patch("core.views._sync_recurring_expenses"),
			patch("core.views.sync_financial_automations"),
			patch("core.views.render", side_effect=render_template),
		):
			response = index(request)

		content = response.content.decode()
		self.assertEqual(content.count('class="ef-recent-group"'), 2)
		self.assertIn("Alimentación", content)
		self.assertIn("2 gastos", content)
		self.assertIn("$4.500", content)
		self.assertIn("Transporte", content)
		self.assertIn("Metro", content)


class SavingGoalCarouselTests(TestCase):
	def setUp(self):
		self.user = User.objects.create_user(username="goal-carousel", password="test12345")

	def render_dashboard(self):
		request = RequestFactory().get(reverse("dashboard"))
		request.user = self.user
		request.resolver_match = resolve(request.path_info)

		def render_template(request, template_name, context):
			context.update(
				{
					"request": request,
					"user": self.user,
					"user_currency": UserProfile.get_currency_meta(UserProfile.CURRENCY_CLP),
					"messages": [],
					"csrf_token": "test-token",
				}
			)
			return HttpResponse(get_template(template_name).render(context))

		with (
			patch("core.views._sync_recurring_expenses"),
			patch("core.views.sync_financial_automations"),
			patch("core.views.render", side_effect=render_template),
		):
			return index(request)

	def test_multiple_goals_render_one_visible_slide_and_navigation(self):
		for number in range(1, 4):
			SavingGoal.objects.create(
				user=self.user,
				title=f"Meta {number}",
				target_amount=Decimal("100000.00"),
			)

		response = self.render_dashboard()
		content = response.content.decode()

		self.assertEqual(response.status_code, 200)
		self.assertEqual(content.count('class="ef-goal-item"'), 3)
		self.assertNotRegex(content, r'data-goal-index="1"\s+hidden')
		self.assertRegex(content, r'data-goal-index="2"\s+hidden')
		self.assertRegex(content, r'data-goal-index="3"\s+hidden')
		self.assertIn('class="ef-carousel-btn" data-carousel-previous', content)
		self.assertIn('class="ef-carousel-btn" data-carousel-next', content)
		self.assertIn("1 / 3", content)

	def test_single_goal_does_not_render_carousel_controls(self):
		SavingGoal.objects.create(
			user=self.user,
			title="Meta única",
			target_amount=Decimal("100000.00"),
		)

		response = self.render_dashboard()
		content = response.content.decode()

		self.assertIn('data-goal-index="1"', content)
		self.assertNotIn('class="ef-carousel-btn" data-carousel-previous', content)
		self.assertNotIn('class="ef-carousel-btn" data-carousel-next', content)


class UpcomingExpenseCarouselTests(TestCase):
	def setUp(self):
		self.user = User.objects.create_user(username="upcoming-carousel", password="test12345")

	def create_expense(self, title, expense_date, recurring=False, next_occurrence=None):
		return Expense.objects.create(
			user=self.user,
			title=title,
			amount=Decimal("2500.00"),
			category=Expense.CATEGORY_OTHER,
			date=expense_date,
			is_recurring=recurring,
			recurrence_frequency=(
				Expense.RECURRING_FREQUENCY_DAILY if recurring else ""
			),
			next_occurrence=next_occurrence,
		)

	def render_dashboard(self):
		request = RequestFactory().get(reverse("dashboard"))
		request.user = self.user
		request.resolver_match = resolve(request.path_info)

		def render_template(request, template_name, context):
			context.update(
				{
					"request": request,
					"user": self.user,
					"user_currency": UserProfile.get_currency_meta(UserProfile.CURRENCY_CLP),
					"messages": [],
					"csrf_token": "test-token",
				}
			)
			return HttpResponse(get_template(template_name).render(context))

		with (
			patch("core.views._sync_recurring_expenses"),
			patch("core.views.sync_financial_automations"),
			patch("core.views.render", side_effect=render_template),
		):
			return index(request)

	def test_upcoming_and_automatic_expenses_show_one_slide_with_navigation(self):
		self.create_expense("Gasto futuro 1", date(2026, 12, 31))
		self.create_expense("Gasto futuro 2", date(2027, 1, 1))
		self.create_expense(
			"Recurrente 1",
			date(2026, 12, 1),
			recurring=True,
			next_occurrence=date(2026, 12, 31),
		)
		self.create_expense(
			"Recurrente 2",
			date(2026, 12, 1),
			recurring=True,
			next_occurrence=date(2027, 1, 1),
		)

		with patch("core.views.timezone.localdate", return_value=date(2026, 12, 30)):
			response = self.render_dashboard()

		content = response.content.decode()
		slides = re.findall(r'<div\s+class="ef-row ef-upcoming-slide"[^>]*>', content)
		self.assertEqual(len(slides), 4)
		self.assertEqual(sum("hidden" in slide for slide in slides), 2)
		self.assertEqual(content.count('class="ef-carousel-btn" data-carousel-previous'), 2)
		self.assertEqual(content.count('class="ef-carousel-btn" data-carousel-next'), 2)
		self.assertEqual(content.count("1 / 2"), 2)


class ExpenseAccessTests(TestCase):
	def setUp(self):
		self.user1 = User.objects.create_user(username="user1", password="test12345")
		self.user2 = User.objects.create_user(username="user2", password="test12345")
		self.expense = Expense.objects.create(
			user=self.user1,
			title="Lunch",
			amount=Decimal("10.50"),
			category=Expense.CATEGORY_FOOD,
			date="2026-05-12",
		)

	def test_dashboard_requires_login(self):
		response = self.client.get(reverse("dashboard"))
		self.assertEqual(response.status_code, 302)
		self.assertIn(reverse("login"), response.url)

	def test_user_cannot_access_another_users_expense(self):
		request = RequestFactory().get(reverse("expense_detail", args=[self.expense.id]))
		request.user = self.user2

		with self.assertRaises(Http404):
			expense_detail(request, self.expense.id)


class CategorySuggestionTests(TestCase):
	def setUp(self):
		self.user = User.objects.create_user(username="categorizer", password="test12345")

	def test_rules_suggest_category_when_user_has_too_few_expenses(self):
		suggestion = suggest_category(self.user, "Compra en el supermercado", "")

		self.assertEqual(suggestion["category"], Expense.CATEGORY_FOOD)
		self.assertEqual(suggestion["source"], "rules")

	def test_unmatched_text_uses_other_fallback(self):
		suggestion = suggest_category(self.user, "Compra sin detalle", "")

		self.assertEqual(suggestion["category"], Expense.CATEGORY_OTHER)
		self.assertEqual(suggestion["source"], "fallback")

	def test_chilean_keyword_rules(self):
		cases = (
			("tarjeta bip", Expense.CATEGORY_TRANSPORT),
			("pan", Expense.CATEGORY_FOOD),
			("pan o paltas", Expense.CATEGORY_FOOD),
			("fideos", Expense.CATEGORY_FOOD),
			("pasta", Expense.CATEGORY_FOOD),
			("arroz", Expense.CATEGORY_FOOD),
			("fruta", Expense.CATEGORY_FOOD),
			("frutas", Expense.CATEGORY_FOOD),
			("verdura", Expense.CATEGORY_FOOD),
			("verduras", Expense.CATEGORY_FOOD),
			("carne", Expense.CATEGORY_FOOD),
			("pollo", Expense.CATEGORY_FOOD),
			("huevos", Expense.CATEGORY_FOOD),
			("leche", Expense.CATEGORY_FOOD),
			("queso", Expense.CATEGORY_FOOD),
			("palta", Expense.CATEGORY_FOOD),
			("paltas", Expense.CATEGORY_FOOD),
			("supermercado", Expense.CATEGORY_FOOD),
			("almacen", Expense.CATEGORY_FOOD),
			("feria", Expense.CATEGORY_FOOD),
			("colacion", Expense.CATEGORY_FOOD),
			("once", Expense.CATEGORY_FOOD),
			("almuerzo", Expense.CATEGORY_FOOD),
			("cena", Expense.CATEGORY_FOOD),
			("cafe", Expense.CATEGORY_FOOD),
			("sushi", Expense.CATEGORY_FOOD),
			("pago luz", Expense.CATEGORY_OTHER),
		)
		for text, expected_category in cases:
			with self.subTest(text=text):
				suggestion = suggest_category(self.user, text, "")
				self.assertEqual(suggestion["category"], expected_category)
				self.assertEqual(suggestion["source"], "rules")

	def test_rules_normalize_accents_case_and_whitespace(self):
		suggestion = suggest_category(self.user, "  PÁGO   LUZ  ", "")

		self.assertEqual(suggestion["category"], Expense.CATEGORY_OTHER)
		self.assertEqual(suggestion["source"], "rules")

	def test_low_model_confidence_uses_rule_suggestion(self):
		classifier = Mock()
		classifier.classes_ = [
			Expense.CATEGORY_FOOD,
			Expense.CATEGORY_TRANSPORT,
			Expense.CATEGORY_OTHER,
		]
		classifier.predict_proba.return_value = np.array([[0.5, 0.3, 0.2]])
		artifact = {
			"vectorizer": Mock(),
			"classifier": classifier,
		}

		with patch("core.services.categorizer._get_user_model", return_value=artifact):
			suggestion = suggest_category(self.user, "tarjeta bip", "")

		self.assertEqual(suggestion["category"], Expense.CATEGORY_TRANSPORT)
		self.assertEqual(suggestion["source"], "rules")

	def test_food_rule_overrides_high_confidence_other_model_prediction(self):
		classifier = Mock()
		classifier.classes_ = [Expense.CATEGORY_OTHER]
		classifier.predict_proba.return_value = np.array([[0.99]])
		artifact = {
			"vectorizer": Mock(),
			"classifier": classifier,
		}

		with patch("core.services.categorizer._get_user_model", return_value=artifact):
			for title in ("pan", "fideos", "frutas"):
				with self.subTest(title=title):
					suggestion = suggest_category(self.user, title, "")
					self.assertEqual(suggestion["category"], Expense.CATEGORY_FOOD)
					self.assertEqual(suggestion["source"], "rules")

	def test_model_trains_and_saves_an_artifact_per_user(self):
		for index in range(5):
			Expense.objects.create(
				user=self.user,
				title=f"Supermercado compra {index}",
				amount=Decimal("10.00"),
				category=Expense.CATEGORY_FOOD,
				date="2026-12-24",
			)
			Expense.objects.create(
				user=self.user,
				title=f"Metro viaje {index}",
				amount=Decimal("10.00"),
				category=Expense.CATEGORY_TRANSPORT,
				date="2026-12-24",
			)

		with tempfile.TemporaryDirectory() as artifact_dir:
			with override_settings(BASE_DIR=Path(artifact_dir)):
				suggestion = suggest_category(self.user, "Supermercado", "")
				artifact_path = Path(artifact_dir) / ".artifacts" / "category_models" / f"user_{self.user.pk}.joblib"
				artifact_saved = artifact_path.is_file()
				old_signature = joblib.load(artifact_path)["signature"]
				expense = Expense.objects.filter(
					user=self.user,
					category=Expense.CATEGORY_FOOD,
				).first()
				expense.description = "despensa actualizada"
				expense.save()
				updated_suggestion = suggest_category(self.user, "Supermercado", "")
				new_signature = joblib.load(artifact_path)["signature"]

		self.assertEqual(suggestion["category"], Expense.CATEGORY_FOOD)
		self.assertEqual(suggestion["source"], "model")
		self.assertTrue(artifact_saved)
		self.assertEqual(updated_suggestion["source"], "model")
		self.assertNotEqual(old_signature, new_signature)

	def test_expense_create_preserves_manually_submitted_category(self):
		suggestion = suggest_category(self.user, "Uber al centro", "")
		self.assertEqual(suggestion["category"], Expense.CATEGORY_TRANSPORT)

		self.client.force_login(self.user)
		response = self.client.post(
			reverse("expense_create"),
			{
				"title": "Uber al centro",
				"amount": "10.00",
				"category": Expense.CATEGORY_GAMES,
				"date": "2026-12-24",
				"description": "",
				"is_recurring": "",
				"recurrence_frequency": "",
				"next_occurrence": "",
			},
		)

		self.assertEqual(response.status_code, 302)
		self.assertEqual(response["Location"], reverse("expense_list"))
		self.assertEqual(
			Expense.objects.get(user=self.user).category,
			Expense.CATEGORY_GAMES,
		)

	def test_suggestion_endpoint_returns_json_for_authenticated_user(self):
		self.client.force_login(self.user)
		response = self.client.post(
			reverse("expense_suggest_category"),
			data=json.dumps({"title": "Metro", "description": "Pasaje"}),
			content_type="application/json",
		)

		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.json()["category"], Expense.CATEGORY_TRANSPORT)
		self.assertEqual(response.json()["source"], "rules")

	def test_suggestion_endpoint_requires_authentication(self):
		response = self.client.post(
			reverse("expense_suggest_category"),
			data=json.dumps({"title": "Metro", "description": ""}),
			content_type="application/json",
		)

		self.assertEqual(response.status_code, 302)


class RecurringExpenseTests(TestCase):
	def setUp(self):
		self.user = User.objects.create_user(username="recurring", password="test12345")

	def create_recurring_template(self, next_occurrence="2026-02-15"):
		return Expense.objects.create(
			user=self.user,
			title="Suscripción mensual",
			amount=Decimal("20.00"),
			category=Expense.CATEGORY_SUBSCRIPTIONS,
			date="2026-01-15",
			is_recurring=True,
			recurrence_frequency=Expense.RECURRING_FREQUENCY_MONTHLY,
			next_occurrence=next_occurrence,
		)

	def create_occurrence(self, template, occurrence_date, amount="20.00"):
		expense = Expense.objects.create(
			user=self.user,
			title=template.title,
			amount=Decimal(amount),
			category=template.category,
			date=occurrence_date,
			recurrence_parent=template,
		)
		expense.refresh_from_db()
		return expense

	def test_expense_create_defaults_date_to_local_today(self):
		request = RequestFactory().get(reverse("expense_create"))
		request.user = self.user

		with patch("core.views.render", return_value=HttpResponse()) as render_view:
			expense_create(request)

		form = render_view.call_args.args[2]["form"]
		self.assertEqual(form["date"].value(), timezone.localdate())

	def test_expense_create_uses_local_today_when_post_omits_date(self):
		self.client.force_login(self.user)
		response = self.client.post(
			reverse("expense_create"),
			{
				"title": "Compra sin fecha",
				"amount": "10.00",
				"category": Expense.CATEGORY_OTHER,
				"description": "",
				"is_recurring": "",
				"recurrence_frequency": "",
				"next_occurrence": "",
			},
		)

		self.assertEqual(response.status_code, 302)
		self.assertEqual(Expense.objects.get(user=self.user).date, timezone.localdate())

	def test_monthly_recurrence_suggestion_covers_subscriptions_and_services(self):
		for title in ("Netflix", "Pago de luz", "Aguas Andinas", "Arriendo"):
			with self.subTest(title=title):
				self.assertTrue(suggest_monthly_recurrence(title))

		self.assertTrue(
			suggest_monthly_recurrence(
				"Compra mensual",
				category=Expense.CATEGORY_SUBSCRIPTIONS,
			)
		)
		self.assertFalse(suggest_monthly_recurrence("Compra de supermercado"))

	def test_monthly_recurrence_starts_after_the_creation_date(self):
		self.client.force_login(self.user)
		response = self.client.post(
			reverse("expense_create"),
			{
				"title": "Netflix",
				"amount": "10.00",
				"category": Expense.CATEGORY_SUBSCRIPTIONS,
				"date": "2026-01-31",
				"description": "",
				"is_recurring": "on",
				"recurrence_frequency": Expense.RECURRING_FREQUENCY_MONTHLY,
				"next_occurrence": "",
			},
		)

		self.assertEqual(response.status_code, 302)
		template = Expense.objects.get(user=self.user)
		self.assertEqual(template.next_occurrence, date(2026, 2, 28))

	def test_expense_edit_keeps_existing_date_and_changes_only_that_occurrence(self):
		template = self.create_recurring_template()
		previous = self.create_occurrence(template, "2026-02-15", "15.00")
		current = self.create_occurrence(template, "2026-03-15", "20.00")
		self.client.force_login(self.user)

		response = self.client.post(
			reverse("expense_update", args=[current.pk]),
			{
				"title": current.title,
				"amount": "35.00",
				"category": current.category,
				"date": "2026-03-15",
				"description": "",
				"is_recurring": "",
				"recurrence_frequency": "",
				"next_occurrence": "",
			},
		)

		self.assertEqual(response.status_code, 302)
		previous.refresh_from_db()
		current.refresh_from_db()
		template.refresh_from_db()
		self.assertEqual(previous.amount, Decimal("15.00"))
		self.assertEqual(current.amount, Decimal("35.00"))
		self.assertEqual(template.amount, Decimal("20.00"))
		self.assertEqual(current.date.isoformat(), "2026-03-15")

	def test_calendar_generates_missing_monthly_occurrences_idempotently(self):
		template = self.create_recurring_template()
		request = RequestFactory().get(
			reverse("expense_calendar"),
			{"year": "2026", "month": "4"},
		)
		request.user = self.user

		with patch("core.views.render", return_value=HttpResponse()):
			with patch("django.utils.timezone.localdate", return_value=date(2026, 4, 30)):
				expense_calendar(request)
				expense_calendar(request)

		occurrences = Expense.objects.filter(recurrence_parent=template)
		self.assertEqual(occurrences.count(), 3)
		self.assertEqual(
			set(occurrences.values_list("date", flat=True)),
			{date(2026, 2, 15), date(2026, 3, 15), date(2026, 4, 15)},
		)

	def test_skip_and_cancel_preserve_history_and_can_be_undone(self):
		template = self.create_recurring_template(next_occurrence="2026-09-15")
		may_occurrence = self.create_occurrence(template, "2026-05-15")
		june_occurrence = self.create_occurrence(template, "2026-06-15")
		july_occurrence = self.create_occurrence(template, "2026-07-15")
		august_occurrence = self.create_occurrence(template, "2026-08-15")

		self.client.force_login(self.user)
		response = self.client.post(
			reverse("expense_recurrence_action", args=[june_occurrence.pk]),
			{"action": RecurrenceAction.ACTION_SKIP},
		)
		self.assertEqual(response.status_code, 302)
		skip_action = RecurrenceAction.objects.get(
			template=template,
			action=RecurrenceAction.ACTION_SKIP,
		)
		response = self.client.post(
			reverse("expense_recurrence_action", args=[july_occurrence.pk]),
			{"action": RecurrenceAction.ACTION_CANCEL},
		)
		self.assertEqual(response.status_code, 302)
		cancel_action = RecurrenceAction.objects.get(
			template=template,
			action=RecurrenceAction.ACTION_CANCEL,
		)
		self.assertEqual(
			advance_recurring_expenses(self.user, as_of=date(2026, 10, 15)),
			0,
		)

		active_occurrences = Expense.objects.active().filter(recurrence_parent=template)
		self.assertEqual(list(active_occurrences.values_list("pk", flat=True)), [may_occurrence.pk])
		self.assertEqual(Expense.objects.filter(recurrence_parent=template).count(), 4)
		self.assertEqual(
			filter_expenses_for_report(self.user, {"scope": "all"})
			.filter(recurrence_parent=template)
			.count(),
			1,
		)

		response = self.client.post(
			reverse("undo_recurrence_action"),
			{"token": str(cancel_action.undo_token)},
		)
		self.assertEqual(response.status_code, 302)
		self.assertFalse(RecurrenceAction.objects.filter(pk=cancel_action.pk).exists())
		self.assertEqual(
			set(
				Expense.objects.active()
				.filter(recurrence_parent=template)
				.values_list("pk", flat=True)
			),
			{may_occurrence.pk, july_occurrence.pk, august_occurrence.pk},
		)

		response = self.client.post(
			reverse("undo_recurrence_action"),
			{"token": str(skip_action.undo_token)},
		)
		self.assertEqual(response.status_code, 302)
		self.assertEqual(
			Expense.objects.active().filter(recurrence_parent=template).count(),
			4,
		)


class ProfileAndCurrencyTests(TestCase):
	def setUp(self):
		self.user = User.objects.create_user(username="profileuser", password="test12345")
		self.client.force_login(self.user)

	def test_profile_requires_authentication(self):
		self.client.logout()
		response = self.client.get(reverse("profile_edit"))
		self.assertEqual(response.status_code, 302)
		self.assertIn(reverse("login"), response.url)

	def test_profile_edit_updates_user_currency_and_budget(self):
		response = self.client.post(
			reverse("profile_edit"),
			{
				"first_name": "Ana",
				"last_name": "Soto",
				"email": "ana@example.com",
				"age": "26",
				"currency": UserProfile.CURRENCY_USD,
				"monthly_budget": "1200.50",
				"monthly_income": "2500.00",
				"payday": "28",
			},
		)
		self.assertEqual(response.status_code, 302)
		self.assertEqual(response["Location"], reverse("profile_edit"))
		self.user.refresh_from_db()
		profile = UserProfile.objects.get(user=self.user)
		budget = Budget.objects.get(user=self.user)
		self.assertEqual(self.user.first_name, "Ana")
		self.assertEqual(profile.currency, UserProfile.CURRENCY_USD)
		self.assertEqual(profile.age, 26)
		self.assertEqual(profile.payday, 28)
		self.assertEqual(budget.monthly_budget, Decimal("1200.50"))

	def test_profile_personal_form_hides_age_timezone_and_saves_personal_fields_separately(self):
		from .forms import ProfileForm

		profile = UserProfile.objects.create(
			user=self.user,
			age=34,
			currency=UserProfile.CURRENCY_EUR,
			time_zone="UTC",
			budget_alert_threshold=90,
		)
		budget = Budget.objects.create(user=self.user, monthly_budget=Decimal("1500.25"))

		personal_form = ProfileForm(section="personal")
		template_source = (
			Path(__file__).parent / "templates" / "core" / "profile_form.html"
		).read_text(encoding="utf-8")
		self.assertNotIn("age", personal_form.fields)
		self.assertNotIn("time_zone", personal_form.fields)
		self.assertNotIn("Seguridad de cuenta", template_source)
		self.assertNotIn("Cambiar contraseña", template_source)
		self.assertNotIn("Cerrar sesión", template_source)
		self.assertNotIn("Zona horaria", template_source)
		self.assertNotIn("time_zone", template_source)

		response = self.client.post(
			reverse("profile_edit"),
			{
				"profile_section": "personal",
				"first_name": "Elena",
				"last_name": "Rojas",
				"email": "elena@example.com",
			},
		)
		self.assertEqual(response.status_code, 302)
		self.user.refresh_from_db()
		profile.refresh_from_db()
		budget.refresh_from_db()
		self.assertEqual(self.user.first_name, "Elena")
		self.assertEqual(profile.time_zone, "UTC")
		self.assertEqual(profile.age, 34)
		self.assertEqual(profile.currency, UserProfile.CURRENCY_EUR)
		self.assertEqual(profile.budget_alert_threshold, 90)
		self.assertEqual(budget.monthly_budget, Decimal("1500.25"))

	def test_profile_budget_form_saves_decimal_budget_and_alert_threshold(self):
		from django.forms import RadioSelect
		from .forms import ProfileForm

		profile = UserProfile.objects.create(user=self.user)
		budget = Budget.objects.create(user=self.user, monthly_budget=Decimal("700.00"))
		alert_field = ProfileForm(section="budget").fields["budget_alert_threshold"]
		self.assertIsInstance(alert_field.widget, RadioSelect)

		response = self.client.post(
			reverse("profile_edit"),
			{
				"profile_section": "budget",
				"currency": UserProfile.CURRENCY_USD,
				"budget_alert_threshold": "90",
				"monthly_budget": "1234.56",
				"monthly_income": "",
				"income_frequency": UserProfile.INCOME_FREQUENCY_MONTHLY,
				"payday": "",
				"payday_second": "",
			},
		)
		self.assertEqual(response.status_code, 302)
		profile.refresh_from_db()
		budget.refresh_from_db()
		self.assertEqual(profile.currency, UserProfile.CURRENCY_USD)
		self.assertEqual(profile.budget_alert_threshold, 90)
		self.assertEqual(budget.monthly_budget, Decimal("1234.56"))
		self.assertEqual(self.user.first_name, "")

	def test_profile_budget_form_can_disable_the_alert_threshold(self):
		profile = UserProfile.objects.create(user=self.user)

		response = self.client.post(
			reverse("profile_edit"),
			{
				"profile_section": "budget",
				"currency": UserProfile.CURRENCY_CLP,
				"budget_alert_threshold": "0",
				"monthly_budget": "100000",
				"income_frequency": UserProfile.INCOME_FREQUENCY_MONTHLY,
			},
		)
		self.assertEqual(response.status_code, 302)
		profile.refresh_from_db()
		self.assertEqual(profile.budget_alert_threshold, 0)

	def test_budget_form_hides_decimals_for_clp_and_shows_for_eur(self):
		from .forms import BudgetForm

		budget = Budget.objects.create(user=self.user, monthly_budget=Decimal("550000.00"))
		clp_form = BudgetForm(instance=budget, currency_meta=UserProfile.get_currency_meta(UserProfile.CURRENCY_CLP))
		self.assertIn('value="550000"', str(clp_form["monthly_budget"]))
		self.assertNotIn('value="550000.00"', str(clp_form["monthly_budget"]))

		eur_form = BudgetForm(instance=budget, currency_meta=UserProfile.get_currency_meta(UserProfile.CURRENCY_EUR))
		self.assertIn('value="550000.00"', str(eur_form["monthly_budget"]))


class ProfileTimezoneAndScheduleTests(TestCase):
	def test_authenticated_request_uses_saved_profile_timezone(self):
		from .middleware import UserTimezoneMiddleware

		user = User.objects.create_user(username="timezone-user", password="test12345")
		UserProfile.objects.create(user=user, time_zone="America/Santiago")
		request = RequestFactory().get("/")
		request.user = user

		response = UserTimezoneMiddleware(
			lambda request: HttpResponse(timezone.get_current_timezone_name())
		)(request)

		self.assertEqual(response.content.decode(), "America/Santiago")

	def test_next_scheduled_income_date_handles_monthly_and_biweekly_paydays(self):
		from .services.automation import next_scheduled_income_date

		monthly_profile = UserProfile(
			auto_income=True,
			monthly_income=Decimal("1000.00"),
			income_frequency=UserProfile.INCOME_FREQUENCY_MONTHLY,
			payday=10,
		)
		biweekly_profile = UserProfile(
			auto_income=True,
			monthly_income=Decimal("1000.00"),
			income_frequency=UserProfile.INCOME_FREQUENCY_BIWEEKLY,
			payday=10,
			payday_second=20,
		)

		self.assertEqual(
			next_scheduled_income_date(monthly_profile, as_of=date(2026, 4, 15)),
			date(2026, 5, 10),
		)
		self.assertEqual(
			next_scheduled_income_date(biweekly_profile, as_of=date(2026, 4, 15)),
			date(2026, 4, 20),
		)


class FinancialAutomationTests(TestCase):
	def setUp(self):
		self.user = User.objects.create_user(username="autouser", password="test12345")
		self.budget = Budget.objects.create(user=self.user, monthly_budget=Decimal("500000.00"))
		self.profile = UserProfile.objects.create(
			user=self.user,
			currency=UserProfile.CURRENCY_CLP,
			monthly_income=Decimal("400000.00"),
			income_frequency=UserProfile.INCOME_FREQUENCY_MONTHLY,
			payday=5,
			auto_income=True,
		)

	def test_manual_goal_contribution_deducts_from_budget(self):
		from .models import SavingGoal, SavingGoalContribution

		goal = SavingGoal.objects.create(
			user=self.user,
			title="Fondo emergencia",
			target_amount=Decimal("200000.00"),
			saved_amount=Decimal("50000.00"),
		)
		self.client.force_login(self.user)
		response = self.client.post(
			reverse("saving_goal_contribute", args=[goal.pk]),
			{"amount": "30000", "note": "Extra", "deduct_from_budget": "on"},
		)
		self.assertEqual(response.status_code, 302)
		goal.refresh_from_db()
		self.budget.refresh_from_db()
		self.assertEqual(goal.saved_amount, Decimal("80000.00"))
		self.assertEqual(self.budget.monthly_budget, Decimal("470000.00"))
		self.assertEqual(SavingGoalContribution.objects.filter(goal=goal, source="manual").count(), 1)

	def test_auto_goal_contribution_is_idempotent_and_caps_at_target(self):
		from .models import SavingGoal, SavingGoalContribution
		from .services.automation import sync_auto_goal_contributions

		goal = SavingGoal.objects.create(
			user=self.user,
			title="Notebook",
			target_amount=Decimal("100000.00"),
			saved_amount=Decimal("80000.00"),
			auto_contribute=True,
			auto_amount=Decimal("50000.00"),
			auto_day=10,
			deduct_from_budget=True,
		)

		self.assertEqual(sync_auto_goal_contributions(self.user, as_of=date(2026, 12, 9)), 0)
		self.assertEqual(sync_auto_goal_contributions(self.user, as_of=date(2026, 12, 10)), 1)
		self.assertEqual(sync_auto_goal_contributions(self.user, as_of=date(2026, 12, 15)), 0)

		goal.refresh_from_db()
		self.budget.refresh_from_db()
		self.assertEqual(goal.saved_amount, Decimal("100000.00"))
		self.assertEqual(self.budget.monthly_budget, Decimal("480000.00"))
		self.assertEqual(SavingGoalContribution.objects.filter(goal=goal, source="auto").count(), 1)

	def test_auto_income_monthly_and_biweekly_are_idempotent(self):
		from .models import IncomeCreditLog
		from .services.automation import sync_auto_income

		# Monthly
		self.assertEqual(sync_auto_income(self.user, as_of=date(2026, 12, 4)), 0)
		self.assertEqual(sync_auto_income(self.user, as_of=date(2026, 12, 5)), 1)
		self.assertEqual(sync_auto_income(self.user, as_of=date(2026, 12, 10)), 0)
		self.budget.refresh_from_db()
		self.assertEqual(self.budget.monthly_budget, Decimal("900000.00"))

		# Switch to biweekly with second payday on 20th
		self.profile.income_frequency = UserProfile.INCOME_FREQUENCY_BIWEEKLY
		self.profile.payday_second = 20
		self.profile.monthly_income = Decimal("250000.00")
		self.profile.save()

		self.assertEqual(sync_auto_income(self.user, as_of=date(2026, 12, 20)), 1)
		self.assertEqual(sync_auto_income(self.user, as_of=date(2026, 12, 25)), 0)
		self.budget.refresh_from_db()
		self.assertEqual(self.budget.monthly_budget, Decimal("1150000.00"))
		self.assertEqual(IncomeCreditLog.objects.filter(user=self.user).count(), 2)

	def test_toggle_pin_prioritizes_goal_and_is_scoped_to_owner(self):
		from .models import SavingGoal

		g1 = SavingGoal.objects.create(user=self.user, title="Meta 1", target_amount=Decimal("100000.00"))
		g2 = SavingGoal.objects.create(user=self.user, title="Meta 2", target_amount=Decimal("100000.00"))
		self.client.force_login(self.user)

		response = self.client.post(reverse("saving_goal_toggle_pin", args=[g1.pk]))
		self.assertEqual(response.status_code, 302)
		g1.refresh_from_db()
		self.assertTrue(g1.is_pinned)
		self.assertEqual(list(SavingGoal.objects.filter(user=self.user)), [g1, g2])

	def test_priority_ordering_and_deadline_urgency(self):
		from datetime import timedelta
		from .models import SavingGoal
		from .views import _ordered_saving_goals

		low = SavingGoal.objects.create(user=self.user, title="Baja", target_amount=Decimal("100000.00"), priority=SavingGoal.PRIORITY_LOW)
		high = SavingGoal.objects.create(
			user=self.user,
			title="Alta urgente",
			target_amount=Decimal("100000.00"),
			priority=SavingGoal.PRIORITY_HIGH,
			deadline=timezone.localdate() + timedelta(days=5),
		)
		med = SavingGoal.objects.create(
			user=self.user,
			title="Media",
			target_amount=Decimal("100000.00"),
			priority=SavingGoal.PRIORITY_MEDIUM,
			deadline=timezone.localdate() + timedelta(days=5),
		)

		self.assertEqual(list(_ordered_saving_goals(self.user)), [high, med, low])
		self.assertTrue(high.is_deadline_urgent)
		self.assertFalse(med.is_deadline_urgent)
