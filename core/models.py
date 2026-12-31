import uuid

from django.conf import settings
from django.db import models
from django.db.models import Exists, OuterRef, Q


class ExpenseQuerySet(models.QuerySet):
    def active(self):
        cancelled_occurrences = RecurrenceAction.objects.filter(
            template_id=OuterRef("recurrence_parent_id"),
            action=RecurrenceAction.ACTION_CANCEL,
            effective_date__lte=OuterRef("date"),
        )
        skipped_occurrences = RecurrenceAction.objects.filter(
            template_id=OuterRef("recurrence_parent_id"),
            action=RecurrenceAction.ACTION_SKIP,
            effective_date=OuterRef("date"),
        )
        return self.annotate(
            _is_cancelled_occurrence=Exists(cancelled_occurrences),
            _is_skipped_occurrence=Exists(skipped_occurrences),
        ).filter(
            _is_cancelled_occurrence=False,
            _is_skipped_occurrence=False,
        )


class Expense(models.Model):
    CATEGORY_FOOD = "food"
    CATEGORY_TRANSPORT = "transport"
    CATEGORY_ENTERTAINMENT = "entertainment"
    CATEGORY_GAMES = "games"
    CATEGORY_SUBSCRIPTIONS = "subscriptions"
    CATEGORY_EDUCATION = "education"
    CATEGORY_OTHER = "other"

    CATEGORY_CHOICES = [
        (CATEGORY_FOOD, "Alimentación"),
        (CATEGORY_TRANSPORT, "Transporte"),
        (CATEGORY_ENTERTAINMENT, "Entretenimiento"),
        (CATEGORY_GAMES, "Juegos"),
        (CATEGORY_SUBSCRIPTIONS, "Suscripciones"),
        (CATEGORY_EDUCATION, "Educación"),
        (CATEGORY_OTHER, "Otro"),
    ]

    RECURRING_FREQUENCY_NONE = ""
    RECURRING_FREQUENCY_DAILY = "daily"
    RECURRING_FREQUENCY_WEEKLY = "weekly"
    RECURRING_FREQUENCY_MONTHLY = "monthly"

    RECURRING_FREQUENCY_CHOICES = [
        (RECURRING_FREQUENCY_NONE, "No recurrente"),
        (RECURRING_FREQUENCY_DAILY, "Diario"),
        (RECURRING_FREQUENCY_WEEKLY, "Semanal"),
        (RECURRING_FREQUENCY_MONTHLY, "Mensual"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="expenses",
    )
    title = models.CharField(max_length=120)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default=CATEGORY_OTHER)
    date = models.DateField()
    description = models.TextField(blank=True)
    is_recurring = models.BooleanField(default=False)
    recurrence_frequency = models.CharField(
        max_length=10,
        choices=RECURRING_FREQUENCY_CHOICES,
        blank=True,
        default=RECURRING_FREQUENCY_NONE,
    )
    next_occurrence = models.DateField(null=True, blank=True)
    recurrence_parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        related_name="generated_instances",
        on_delete=models.SET_NULL,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ExpenseQuerySet.as_manager()

    class Meta:
        ordering = ["-date", "-created_at"]

    def __str__(self):
        return f"{self.title} - {self.amount}"

    @property
    def recurring_source(self):
        return self if self.is_recurring else self.recurrence_parent

    @property
    def is_recurring_expense(self):
        return bool(self.is_recurring or self.recurrence_parent_id)

    @property
    def recurrence_frequency_label(self):
        source = self.recurring_source
        if not source:
            return ""
        return dict(self.RECURRING_FREQUENCY_CHOICES).get(source.recurrence_frequency, "")


class RecurrenceAction(models.Model):
    ACTION_SKIP = "skip"
    ACTION_CANCEL = "cancel"
    ACTION_CHOICES = [
        (ACTION_SKIP, "Omitir esta ocurrencia"),
        (ACTION_CANCEL, "Cancelar ocurrencias futuras"),
    ]

    template = models.ForeignKey(
        Expense,
        on_delete=models.CASCADE,
        related_name="recurrence_actions",
    )
    action = models.CharField(max_length=10, choices=ACTION_CHOICES)
    effective_date = models.DateField()
    undo_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["template", "action", "effective_date"],
                name="unique_recurring_action_date",
            ),
        ]

    def __str__(self):
        return f"{self.get_action_display()} - {self.template} ({self.effective_date})"


class Budget(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="budget",
    )
    monthly_budget = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        help_text="Presupuesto mensual en pesos",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Budget for {self.user.username}: ${self.monthly_budget}"


class SavingGoal(models.Model):
    PRIORITY_HIGH = "high"
    PRIORITY_MEDIUM = "medium"
    PRIORITY_LOW = "low"
    PRIORITY_CHOICES = [
        (PRIORITY_LOW, "Baja"),
        (PRIORITY_MEDIUM, "Media"),
        (PRIORITY_HIGH, "Alta"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="saving_goals",
    )
    title = models.CharField(max_length=120, help_text="Nombre de la meta (ej: Comprar PC Gamer)")
    target_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        help_text="Cantidad objetivo a ahorrar",
    )
    saved_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        help_text="Cantidad ahorrada hasta ahora",
    )
    deadline = models.DateField(
        null=True,
        blank=True,
        help_text="Fecha límite opcional para cumplir la meta",
    )
    emoji = models.CharField(
        max_length=10,
        default="🎯",
        help_text="Emoji representativo de la meta",
    )
    priority = models.CharField(
        max_length=10,
        choices=PRIORITY_CHOICES,
        default=PRIORITY_MEDIUM,
        help_text="Prioridad de la meta de ahorro",
    )
    auto_contribute = models.BooleanField(
        default=False,
        help_text="Activar abono mensual automático",
    )
    auto_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Monto a abonar automáticamente cada mes",
    )
    auto_day = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Día del mes para realizar el abono (1-31)",
    )
    deduct_from_budget = models.BooleanField(
        default=True,
        help_text="Descontar el abono del presupuesto mensual",
    )
    is_pinned = models.BooleanField(
        default=False,
        help_text="Fijar esta meta como prioritaria",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_pinned", "-created_at"]

    def __str__(self):
        return f"{self.title} - {self.user.username}"

    def get_percentage(self):
        """Calcula el porcentaje completado de la meta"""
        if self.target_amount == 0:
            return 0
        percentage = (float(self.saved_amount) / float(self.target_amount)) * 100
        return min(100, round(percentage, 1))

    def get_remaining(self):
        """Calcula cuánto falta para completar la meta"""
        remaining = self.target_amount - self.saved_amount
        return max(0, remaining)

    @property
    def days_until_deadline(self):
        if not self.deadline:
            return None
        from django.utils import timezone
        return (self.deadline - timezone.localdate()).days

    @property
    def is_deadline_urgent(self):
        days = self.days_until_deadline
        return (
            self.priority == self.PRIORITY_HIGH
            and days is not None
            and self.get_remaining() > 0
            and days <= 14
        )


class SavingGoalContribution(models.Model):
    SOURCE_MANUAL = "manual"
    SOURCE_AUTO = "auto"
    SOURCE_CHOICES = [
        (SOURCE_MANUAL, "Manual"),
        (SOURCE_AUTO, "Automático"),
    ]

    goal = models.ForeignKey(
        SavingGoal,
        on_delete=models.CASCADE,
        related_name="contributions",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    date = models.DateField()
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default=SOURCE_MANUAL)
    deducted_from_budget = models.BooleanField(default=False)
    note = models.CharField(max_length=140, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["goal", "date", "source"],
                condition=Q(source="auto"),
                name="unique_auto_goal_contribution_date",
            ),
        ]

    def __str__(self):
        return f"{self.goal.title}: {self.amount} ({self.source} - {self.date})"


class UserProfile(models.Model):
    CURRENCY_CLP = "CLP"
    CURRENCY_USD = "USD"
    CURRENCY_EUR = "EUR"
    DEFAULT_BUDGET_ALERT_THRESHOLD = 80
    BUDGET_ALERT_THRESHOLD_CHOICES = [
        (80, "80%"),
        (90, "90%"),
        (0, "Desactivada"),
    ]

    INCOME_FREQUENCY_MONTHLY = "monthly"
    INCOME_FREQUENCY_BIWEEKLY = "biweekly"
    INCOME_FREQUENCY_CHOICES = [
        (INCOME_FREQUENCY_MONTHLY, "Mensual"),
        (INCOME_FREQUENCY_BIWEEKLY, "Quincenal"),
    ]

    CURRENCY_CHOICES = [
        (CURRENCY_CLP, "CLP — Peso chileno ($)"),
        (CURRENCY_USD, "USD — Dólar estadounidense (US$)"),
        (CURRENCY_EUR, "EUR — Euro (€)"),
    ]

    CURRENCY_META = {
        CURRENCY_CLP: {
            "code": "CLP",
            "symbol": "$",
            "decimals": 0,
            "step": "1",
            "locale": "es-CL",
            "label": "Peso chileno",
        },
        CURRENCY_USD: {
            "code": "USD",
            "symbol": "US$",
            "decimals": 2,
            "step": "0.01",
            "locale": "en-US",
            "label": "Dólar estadounidense",
        },
        CURRENCY_EUR: {
            "code": "EUR",
            "symbol": "€",
            "decimals": 2,
            "step": "0.01",
            "locale": "es-ES",
            "label": "Euro",
        },
    }

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    time_zone = models.CharField(
        max_length=64,
        default="America/Santiago",
        help_text="Zona horaria preferida para mostrar fechas y horas",
    )
    budget_alert_threshold = models.PositiveSmallIntegerField(
        choices=BUDGET_ALERT_THRESHOLD_CHOICES,
        default=DEFAULT_BUDGET_ALERT_THRESHOLD,
        help_text="Porcentaje de uso del presupuesto para mostrar una alerta",
    )
    currency = models.CharField(
        max_length=3,
        choices=CURRENCY_CHOICES,
        default=CURRENCY_CLP,
        help_text="Moneda preferida para mostrar y registrar montos",
    )
    age = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Edad opcional",
    )
    monthly_income = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Ingreso mensual estimado opcional",
    )
    payday = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Día habitual de pago (1-31)",
    )
    payday_second = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Segundo día de pago si la frecuencia es quincenal (1-31)",
    )
    income_frequency = models.CharField(
        max_length=10,
        choices=INCOME_FREQUENCY_CHOICES,
        default=INCOME_FREQUENCY_MONTHLY,
        help_text="Frecuencia de pago del sueldo",
    )
    auto_income = models.BooleanField(
        default=False,
        help_text="Abonar automáticamente el sueldo al presupuesto mensual en el día de pago",
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Perfil de {self.user.username} ({self.currency})"

    @classmethod
    def get_currency_meta(cls, code):
        return cls.CURRENCY_META.get(code, cls.CURRENCY_META[cls.CURRENCY_CLP])

    @property
    def currency_meta(self):
        return self.get_currency_meta(self.currency)


class IncomeCreditLog(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="income_credits",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    date = models.DateField()
    note = models.CharField(max_length=140, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "date"],
                name="unique_auto_income_credit_date",
            ),
        ]

    def __str__(self):
        return f"{self.user.username}: +{self.amount} ({self.date})"