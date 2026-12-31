from django.conf import settings
from django.utils import timezone

from .models import UserProfile


class UserTimezoneMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        time_zone = settings.TIME_ZONE
        if request.user.is_authenticated:
            time_zone = (
                UserProfile.objects.filter(user_id=request.user.pk)
                .values_list("time_zone", flat=True)
                .first()
                or settings.TIME_ZONE
            )

        with timezone.override(time_zone):
            return self.get_response(request)
