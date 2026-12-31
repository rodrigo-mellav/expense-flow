from decimal import Decimal

from django import forms
from django.forms import ModelForm
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import Expense, Budget, SavingGoal, UserProfile


def _format_decimal_for_input(value, decimals):
    if value is None or value == "":
        return value
    if decimals == 0:
        return int(round(value))
    return f"{value:.2f}"


class ExpenseForm(ModelForm):
    class Meta:
        model = Expense
        fields = ["title", "amount", "category", "date", "description", "is_recurring", "recurrence_frequency", "next_occurrence"]
        labels = {
            "title": "Título",
            "amount": "Monto",
            "category": "Categoría",
            "date": "Fecha",
            "description": "Descripción",
            "is_recurring": "Gasto recurrente",
            "recurrence_frequency": "Frecuencia",
            "next_occurrence": "Próximo gasto",
        }
        widgets = {
            "date": forms.DateInput(attrs={"type": "date", "class": "form-control"}),
            "title": forms.TextInput(attrs={"class": "form-control", "placeholder": "Ej: Supermercado"}),
            "amount": forms.NumberInput(attrs={"class": "form-control", "step": "1", "min": "0"}),
            "category": forms.Select(attrs={"class": "form-control"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 4, "placeholder": "Notas opcionales"}),
            "is_recurring": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "recurrence_frequency": forms.Select(attrs={"class": "form-control"}),
            "next_occurrence": forms.DateInput(attrs={"type": "date", "class": "form-control"}),
        }

    def __init__(self, *args, currency_meta=None, **kwargs):
        super().__init__(*args, **kwargs)
        meta = currency_meta or UserProfile.get_currency_meta(UserProfile.CURRENCY_CLP)
        decimals = meta.get("decimals", 0)
        self.fields["title"].widget.attrs.setdefault("class", "form-control")
        self.fields["amount"].widget.attrs.setdefault("class", "form-control")
        self.fields["amount"].widget.attrs["step"] = meta.get("step", "1")
        self.fields["category"].widget.attrs.setdefault("class", "form-control")
        self.fields["recurrence_frequency"].required = False
        self.fields["next_occurrence"].required = False
        if self.instance and self.instance.pk and self.instance.amount is not None and not self.is_bound:
            self.initial["amount"] = _format_decimal_for_input(self.instance.amount, decimals)

    def clean(self):
        cleaned_data = super().clean()
        is_recurring = cleaned_data.get("is_recurring")
        recurrence_frequency = cleaned_data.get("recurrence_frequency")
        next_occurrence = cleaned_data.get("next_occurrence")

        if is_recurring and not recurrence_frequency:
            self.add_error("recurrence_frequency", "Selecciona una frecuencia para el gasto recurrente.")

        if not is_recurring:
            cleaned_data["recurrence_frequency"] = ""
            cleaned_data["next_occurrence"] = None
        elif not next_occurrence:
            cleaned_data["next_occurrence"] = None

        return cleaned_data


class ExpenseReportFilterForm(forms.Form):
    date_start = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}),
        label="Fecha inicio",
    )
    date_end = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}),
        label="Fecha fin",
    )
    category = forms.ChoiceField(
        required=False,
        choices=[("", "Todas las categorías")] + list(Expense.CATEGORY_CHOICES),
        widget=forms.Select(attrs={"class": "form-control"}),
        label="Categoría",
    )
    scope = forms.ChoiceField(
        required=False,
        choices=[("all", "Todos los gastos"), ("filtered", "Solo filtrados")],
        initial="filtered",
        widget=forms.Select(attrs={"class": "form-control"}),
        label="Alcance",
    )

class BudgetForm(ModelForm):
    class Meta:
        model = Budget
        fields = ["monthly_budget"]
        labels = {
            "monthly_budget": "Presupuesto mensual",
        }
        widgets = {
            "monthly_budget": forms.NumberInput(attrs={
                "class": "form-control",
                "step": "1",
                "min": "0",
                "placeholder": "Ingresa tu presupuesto mensual",
            }),
        }

    def __init__(self, *args, currency_meta=None, **kwargs):
        super().__init__(*args, **kwargs)
        meta = currency_meta or UserProfile.get_currency_meta(UserProfile.CURRENCY_CLP)
        decimals = meta.get("decimals", 0)
        self.fields["monthly_budget"].widget.attrs["step"] = meta.get("step", "1")
        self.fields["monthly_budget"].label = f"Presupuesto mensual ({meta['code']})"
        if self.instance and self.instance.pk and self.instance.monthly_budget is not None and not self.is_bound:
            self.initial["monthly_budget"] = _format_decimal_for_input(self.instance.monthly_budget, decimals)


class ProfileForm(forms.Form):
    first_name = forms.CharField(
        max_length=150,
        required=False,
        label="Nombre",
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Tu nombre"}),
    )
    last_name = forms.CharField(
        max_length=150,
        required=False,
        label="Apellido",
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Tu apellido"}),
    )
    email = forms.EmailField(
        required=False,
        label="Correo electrónico",
        widget=forms.EmailInput(attrs={"class": "form-control", "placeholder": "tu@correo.com"}),
    )
    age = forms.IntegerField(
        required=False,
        min_value=13,
        max_value=120,
        label="Edad",
        widget=forms.NumberInput(attrs={"class": "form-control", "min": "13", "max": "120", "placeholder": "Ej: 24"}),
    )
    currency = forms.ChoiceField(
        choices=UserProfile.CURRENCY_CHOICES,
        label="Moneda preferida",
        widget=forms.Select(attrs={"class": "form-control"}),
    )
    budget_alert_threshold = forms.ChoiceField(
        required=False,
        choices=UserProfile.BUDGET_ALERT_THRESHOLD_CHOICES,
        label="Avisarme al usar",
        widget=forms.RadioSelect(attrs={"class": "ef-budget-alert-radio"}),
    )
    monthly_budget = forms.DecimalField(
        required=False,
        min_value=0,
        max_digits=12,
        decimal_places=2,
        label="Presupuesto mensual",
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "1", "min": "0", "placeholder": "Ej: 550000"}),
    )
    monthly_income = forms.DecimalField(
        required=False,
        min_value=0,
        max_digits=12,
        decimal_places=2,
        label="Monto por pago / sueldo",
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "1", "min": "0", "placeholder": "Ej: 900000"}),
    )
    income_frequency = forms.ChoiceField(
        required=False,
        choices=UserProfile.INCOME_FREQUENCY_CHOICES,
        label="Frecuencia de pago",
        widget=forms.Select(attrs={"class": "form-control"}),
    )
    payday = forms.IntegerField(
        required=False,
        min_value=1,
        max_value=31,
        label="Día de pago (1–31)",
        widget=forms.NumberInput(attrs={"class": "form-control", "min": "1", "max": "31", "placeholder": "Ej: 28"}),
    )
    payday_second = forms.IntegerField(
        required=False,
        min_value=1,
        max_value=31,
        label="Segundo día de pago (1–31)",
        widget=forms.NumberInput(attrs={"class": "form-control", "min": "1", "max": "31", "placeholder": "Ej: 15"}),
    )
    auto_income = forms.BooleanField(
        required=False,
        label="Abonar sueldo automáticamente al presupuesto",
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    def __init__(self, *args, currency_meta=None, section="all", **kwargs):
        if "initial" in kwargs:
            kwargs["initial"] = dict(kwargs["initial"])
        super().__init__(*args, **kwargs)
        self.section = section
        section_fields = {
            "personal": {"first_name", "last_name", "email"},
            "budget": {
                "currency",
                "budget_alert_threshold",
                "monthly_budget",
                "monthly_income",
                "income_frequency",
                "payday",
                "payday_second",
                "auto_income",
            },
        }
        if section in section_fields:
            for field_name in set(self.fields) - section_fields[section]:
                del self.fields[field_name]

        meta = currency_meta or UserProfile.get_currency_meta(UserProfile.CURRENCY_CLP)
        step = meta.get("step", "1")
        decimals = meta.get("decimals", 0)
        if "monthly_budget" in self.fields:
            self.fields["monthly_budget"].widget.attrs["step"] = step
        if "monthly_income" in self.fields:
            self.fields["monthly_income"].widget.attrs["step"] = step
        if not self.is_bound:
            if "monthly_budget" in self.fields and self.initial.get("monthly_budget") is not None:
                self.initial["monthly_budget"] = _format_decimal_for_input(self.initial["monthly_budget"], decimals)
            if "monthly_income" in self.fields and self.initial.get("monthly_income") is not None:
                self.initial["monthly_income"] = _format_decimal_for_input(self.initial["monthly_income"], decimals)

    def clean_currency(self):
        value = self.cleaned_data.get("currency", UserProfile.CURRENCY_CLP)
        valid_codes = {code for code, _ in UserProfile.CURRENCY_CHOICES}
        if value not in valid_codes:
            raise forms.ValidationError("Selecciona una moneda válida.")
        return value

    def clean(self):
        cleaned = super().clean()
        if "budget_alert_threshold" in cleaned and not cleaned["budget_alert_threshold"]:
            cleaned["budget_alert_threshold"] = str(
                self.initial.get("budget_alert_threshold")
                or UserProfile.DEFAULT_BUDGET_ALERT_THRESHOLD
            )

        auto_income = cleaned.get("auto_income")
        if "income_frequency" in cleaned:
            freq = cleaned.get("income_frequency") or UserProfile.INCOME_FREQUENCY_MONTHLY
            cleaned["income_frequency"] = freq

        if auto_income:
            income = cleaned.get("monthly_income")
            payday = cleaned.get("payday")
            payday_second = cleaned.get("payday_second")
            if not income or income <= 0:
                self.add_error("monthly_income", "Ingresa un monto de sueldo mayor a 0 para activar el abono automático.")
            if not payday:
                self.add_error("payday", "Indica el día en que recibes tu pago.")
            if freq == UserProfile.INCOME_FREQUENCY_BIWEEKLY and not payday_second:
                self.add_error("payday_second", "Indica el segundo día de pago para la frecuencia quincenal.")
        return cleaned


class SavingGoalForm(ModelForm):
    class Meta:
        model = SavingGoal
        fields = [
            "title",
            "target_amount",
            "saved_amount",
            "deadline",
            "priority",
            "auto_contribute",
            "auto_amount",
            "auto_day",
            "deduct_from_budget",
        ]
        labels = {
            "title": "Nombre de la meta",
            "target_amount": "Monto objetivo",
            "saved_amount": "Monto ahorrado",
            "deadline": "Fecha límite",
            "priority": "Prioridad",
            "auto_contribute": "Programar abono mensual automático",
            "auto_amount": "Monto mensual automático",
            "auto_day": "Día del mes (1–31)",
            "deduct_from_budget": "Descontar automáticamente del presupuesto mensual",
        }
        widgets = {
            "title": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Ej: Comprar PC Gamer",
            }),
            "target_amount": forms.NumberInput(attrs={
                "class": "form-control",
                "step": "1",
                "min": "0",
                "placeholder": "Ej: 1200000",
            }),
            "saved_amount": forms.NumberInput(attrs={
                "class": "form-control",
                "step": "1",
                "min": "0",
                "placeholder": "Cantidad ya ahorrada",
            }),
            "deadline": forms.DateInput(attrs={
                "class": "form-control",
                "type": "date",
            }),
            "priority": forms.RadioSelect(),
            "auto_contribute": forms.CheckboxInput(attrs={
                "class": "form-check-input",
            }),
            "auto_amount": forms.NumberInput(attrs={
                "class": "form-control",
                "step": "1",
                "min": "0",
                "placeholder": "Ej: 50000",
            }),
            "auto_day": forms.NumberInput(attrs={
                "class": "form-control",
                "min": "1",
                "max": "31",
                "placeholder": "Ej: 5",
            }),
            "deduct_from_budget": forms.CheckboxInput(attrs={
                "class": "form-check-input",
            }),
        }

    def __init__(self, *args, currency_meta=None, **kwargs):
        super().__init__(*args, **kwargs)
        meta = currency_meta or UserProfile.get_currency_meta(UserProfile.CURRENCY_CLP)
        decimals = meta.get("decimals", 0)
        step = meta.get("step", "1")
        self.fields["target_amount"].widget.attrs["step"] = step
        self.fields["saved_amount"].widget.attrs["step"] = step
        self.fields["auto_amount"].widget.attrs["step"] = step
        self.fields["target_amount"].label = f"Monto objetivo ({meta['code']})"
        self.fields["saved_amount"].label = f"Monto ahorrado ({meta['code']})"
        self.fields["auto_amount"].label = f"Monto mensual automático ({meta['code']})"
        self.fields["auto_amount"].required = False
        self.fields["auto_day"].required = False
        if self.instance and self.instance.pk and not self.is_bound:
            self.initial["target_amount"] = _format_decimal_for_input(self.instance.target_amount, decimals)
            self.initial["saved_amount"] = _format_decimal_for_input(self.instance.saved_amount, decimals)
            if self.instance.auto_amount is not None:
                self.initial["auto_amount"] = _format_decimal_for_input(self.instance.auto_amount, decimals)

    def clean(self):
        cleaned = super().clean()
        auto_contribute = cleaned.get("auto_contribute")
        auto_amount = cleaned.get("auto_amount")
        auto_day = cleaned.get("auto_day")

        if auto_contribute:
            if not auto_amount or auto_amount <= 0:
                self.add_error("auto_amount", "Ingresa un monto mensual mayor a 0.")
            if not auto_day or not (1 <= auto_day <= 31):
                self.add_error("auto_day", "El día debe estar entre 1 y 31.")
        else:
            cleaned["auto_amount"] = None
            cleaned["auto_day"] = None
        return cleaned


class SavingGoalContributionForm(forms.Form):
    amount = forms.DecimalField(
        min_value=Decimal("0.01"),
        max_digits=12,
        decimal_places=2,
        label="Monto del abono",
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "1", "min": "1", "placeholder": "Monto"}),
    )
    note = forms.CharField(
        max_length=140,
        required=False,
        label="Nota opcional",
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Ej: Ahorro extra"}),
    )
    deduct_from_budget = forms.BooleanField(
        required=False,
        initial=True,
        label="Descontar del presupuesto mensual",
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    def __init__(self, *args, currency_meta=None, **kwargs):
        super().__init__(*args, **kwargs)
        meta = currency_meta or UserProfile.get_currency_meta(UserProfile.CURRENCY_CLP)
        self.fields["amount"].widget.attrs["step"] = meta.get("step", "1")
        self.fields["amount"].widget.attrs["min"] = meta.get("step", "1")

class CustomUserCreationForm(UserCreationForm):
    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "email", "password1", "password2"]
        labels = {
            "username": "Usuario",
            "first_name": "Nombre",
            "last_name": "Apellido",
            "email": "Correo electrónico",
            "password1": "Contraseña",
            "password2": "Confirmar contraseña",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"