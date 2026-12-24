from decimal import Decimal
from datetime import date
import json
from pathlib import Path
import tempfile
from unittest.mock import Mock, patch

import joblib
import numpy as np
from django.contrib.auth.models import User
from django.http import Http404, HttpResponse
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Expense, RecurrenceAction
from .services.categorizer import suggest_category
from .services.recurring import (
	advance_recurring_expenses,
	suggest_monthly_recurrence,
)
from .services.reports import filter_expenses_for_report
from .views import expense_create, expense_detail, expense_update, expense_calendar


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
