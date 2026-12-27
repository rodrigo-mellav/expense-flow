from .models import UserProfile


def user_preferences(request):
    """Expose the authenticated user's currency metadata to all templates."""
    if request.user.is_authenticated:
        profile = UserProfile.objects.filter(user=request.user).only("currency").first()
        code = profile.currency if profile else UserProfile.CURRENCY_CLP
    else:
        code = UserProfile.CURRENCY_CLP

    return {
        "user_currency": UserProfile.get_currency_meta(code),
    }
