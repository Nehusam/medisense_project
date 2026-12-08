from django.shortcuts import redirect
from django.urls import reverse

from .models import Patient


class PatientFirstLoginPasswordMiddleware:
    """Keep provisioned patients on the mandatory first-login password flow."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            request.user.is_authenticated
            and not request.path_info.startswith(('/static/', '/media/'))
        ):
            allowed_paths = {
                reverse('initial_password_change'),
                reverse('logout'),
            }
            if (
                request.path_info not in allowed_paths
                and Patient.objects.filter(
                    user_id=request.user.pk,
                    must_change_password=True,
                ).exists()
            ):
                return redirect('initial_password_change')

        return self.get_response(request)
