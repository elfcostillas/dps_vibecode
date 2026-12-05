from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import ObjectDoesNotExist


def user_has_role(user, *roles):
    """Return True if an authenticated user holds any of the allowed roles (or is superuser)."""
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    try:
        return user.profile.role in roles
    except ObjectDoesNotExist:
        return False


class RoleRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Restrict class-based views to users with one of `allowed_roles`."""

    allowed_roles = ()

    def test_func(self):
        return user_has_role(self.request.user, *self.allowed_roles)
