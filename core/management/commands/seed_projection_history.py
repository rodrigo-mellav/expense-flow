from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.models import Budget, Expense


SEED_DESCRIPTION = "[expenseflow:seed_projection_history:v1]"
MONTHLY_BUDGET = Decimal("550000.00")
SEED_EXPENSES = (
    (date(2026, 9, 1), "Internet / plan móvil", "39000.00", Expense.CATEGORY_SUBSCRIPTIONS),
    (date(2026, 9, 3), "Carga tarjeta bip", "20000.00", Expense.CATEGORY_TRANSPORT),
    (date(2026, 9, 5), "Pan y abarrotes", "42000.00", Expense.CATEGORY_FOOD),
    (date(2026, 9, 8), "Almuerzo", "8500.00", Expense.CATEGORY_FOOD),
    (date(2026, 9, 10), "Insumos hogar", "28000.00", Expense.CATEGORY_OTHER),
    (date(2026, 9, 12), "Supermercado", "68000.00", Expense.CATEGORY_FOOD),
    (date(2026, 9, 15), "Carga tarjeta bip", "15000.00", Expense.CATEGORY_TRANSPORT),
    (date(2026, 9, 18), "Salida / entretenimiento", "24000.00", Expense.CATEGORY_ENTERTAINMENT),
    (date(2026, 9, 20), "Almuerzo", "12500.00", Expense.CATEGORY_FOOD),
    (date(2026, 9, 22), "Farmacia", "13000.00", Expense.CATEGORY_OTHER),
    (date(2026, 9, 25), "Pan y abarrotes", "20000.00", Expense.CATEGORY_FOOD),
    (date(2026, 9, 27), "Cuenta de electricidad", "23000.00", Expense.CATEGORY_OTHER),
    (date(2026, 9, 29), "Supermercado", "32000.00", Expense.CATEGORY_FOOD),
    (date(2026, 10, 1), "Internet / plan móvil", "39000.00", Expense.CATEGORY_SUBSCRIPTIONS),
    (date(2026, 10, 3), "Carga tarjeta bip", "25000.00", Expense.CATEGORY_TRANSPORT),
    (date(2026, 10, 5), "Pan y abarrotes", "45000.00", Expense.CATEGORY_FOOD),
    (date(2026, 10, 7), "Almuerzo", "9500.00", Expense.CATEGORY_FOOD),
    (date(2026, 10, 9), "Insumos hogar", "30000.00", Expense.CATEGORY_OTHER),
    (date(2026, 10, 11), "Supermercado", "75000.00", Expense.CATEGORY_FOOD),
    (date(2026, 10, 13), "Carga tarjeta bip", "20000.00", Expense.CATEGORY_TRANSPORT),
    (date(2026, 10, 15), "Salida / entretenimiento", "32000.00", Expense.CATEGORY_ENTERTAINMENT),
    (date(2026, 10, 17), "Almuerzo", "12000.00", Expense.CATEGORY_FOOD),
    (date(2026, 10, 19), "Farmacia", "15000.00", Expense.CATEGORY_OTHER),
    (date(2026, 10, 21), "Pan y abarrotes", "22000.00", Expense.CATEGORY_FOOD),
    (date(2026, 10, 23), "Cuenta de electricidad", "27000.00", Expense.CATEGORY_OTHER),
    (date(2026, 10, 25), "Supermercado", "45000.00", Expense.CATEGORY_FOOD),
    (date(2026, 10, 30), "Café y colación", "5500.00", Expense.CATEGORY_FOOD),
    (date(2026, 10, 31), "Compras de fin de mes", "13000.00", Expense.CATEGORY_OTHER),
    (date(2026, 11, 1), "Internet / plan móvil", "39000.00", Expense.CATEGORY_SUBSCRIPTIONS),
    (date(2026, 11, 3), "Carga tarjeta bip", "24000.00", Expense.CATEGORY_TRANSPORT),
    (date(2026, 11, 5), "Pan y abarrotes", "44000.00", Expense.CATEGORY_FOOD),
    (date(2026, 11, 8), "Almuerzo", "10000.00", Expense.CATEGORY_FOOD),
    (date(2026, 11, 10), "Insumos hogar", "32000.00", Expense.CATEGORY_OTHER),
    (date(2026, 11, 12), "Supermercado", "82000.00", Expense.CATEGORY_FOOD),
    (date(2026, 11, 15), "Carga tarjeta bip", "18000.00", Expense.CATEGORY_TRANSPORT),
    (date(2026, 11, 18), "Salida / entretenimiento", "29000.00", Expense.CATEGORY_ENTERTAINMENT),
    (date(2026, 11, 20), "Almuerzo", "14000.00", Expense.CATEGORY_FOOD),
    (date(2026, 11, 22), "Farmacia", "16000.00", Expense.CATEGORY_OTHER),
    (date(2026, 11, 25), "Pan y abarrotes", "21000.00", Expense.CATEGORY_FOOD),
    (date(2026, 11, 27), "Cuenta de electricidad", "26000.00", Expense.CATEGORY_OTHER),
    (date(2026, 11, 29), "Supermercado", "33000.00", Expense.CATEGORY_FOOD),
)


class Command(BaseCommand):
    help = "Carga gastos históricos de ejemplo para probar la proyección mensual."

    def add_arguments(self, parser):
        parser.add_argument("--username", default="demo")
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Elimina y vuelve a crear solo los gastos generados por este seed.",
        )

    @transaction.atomic
    def handle(self, *_args, **options):
        """Create only the marked sample expenses for the selected account."""
        username = options["username"]
        user = get_user_model().objects.filter(username=username).first()
        if user is None:
            raise CommandError(
                f"No existe el usuario '{username}'. Créalo antes de ejecutar este comando."
            )

        budget, budget_created = Budget.objects.get_or_create(
            user=user,
            defaults={"monthly_budget": MONTHLY_BUDGET},
        )

        removed_count = 0
        if options["reset"]:
            seed_expenses = Expense.objects.filter(
                user=user,
                description=SEED_DESCRIPTION,
            )
            removed_count = seed_expenses.count()
            seed_expenses.delete()

        created_count = 0
        for expense_date, title, amount, category in SEED_EXPENSES:
            _, created = Expense.objects.get_or_create(
                user=user,
                date=expense_date,
                title=title,
                amount=Decimal(amount),
                category=category,
                description=SEED_DESCRIPTION,
            )
            created_count += int(created)

        budget_message = (
            f"Presupuesto de ${budget.monthly_budget} creado."
            if budget_created
            else f"Presupuesto existente de ${budget.monthly_budget} conservado."
        )
        reset_message = (
            f" Se restablecieron {removed_count} gastos del seed."
            if options["reset"]
            else ""
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"{budget_message}{reset_message} "
                f"{created_count} gastos nuevos creados para '{username}'."
            )
        )
