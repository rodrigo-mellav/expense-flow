from django.contrib import admin
from .models import Expense, Budget, SavingGoal, SavingGoalContribution, UserProfile, IncomeCreditLog

# Register your models here.

@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ["title", "amount", "category", "date", "user"]
    list_filter = ["category", "date"]
    search_fields = ["title", "description", "user__username"]
    list_per_page = 25

@admin.register(Budget)
class BudgetAdmin(admin.ModelAdmin):
    list_display = ["user", "monthly_budget", "updated_at"]
    search_fields = ["user__username"]
    list_per_page = 25

@admin.register(SavingGoal)
class SavingGoalAdmin(admin.ModelAdmin):
    list_display = ["emoji", "title", "priority", "is_pinned", "target_amount", "saved_amount", "auto_contribute", "auto_amount", "auto_day", "user", "deadline"]
    list_filter = ["priority", "is_pinned", "auto_contribute", "deadline", "created_at"]
    search_fields = ["title", "user__username"]
    list_per_page = 25

@admin.register(SavingGoalContribution)
class SavingGoalContributionAdmin(admin.ModelAdmin):
    list_display = ["goal", "amount", "date", "source", "deducted_from_budget"]
    list_filter = ["source", "deducted_from_budget", "date"]
    search_fields = ["goal__title", "note"]
    list_per_page = 25

@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ["user", "currency", "age", "monthly_income", "income_frequency", "payday", "payday_second", "auto_income", "updated_at"]
    list_filter = ["currency", "income_frequency", "auto_income"]
    search_fields = ["user__username"]
    list_per_page = 25

@admin.register(IncomeCreditLog)
class IncomeCreditLogAdmin(admin.ModelAdmin):
    list_display = ["user", "amount", "date", "note", "created_at"]
    list_filter = ["date"]
    search_fields = ["user__username", "note"]
    list_per_page = 25