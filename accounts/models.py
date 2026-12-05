from django.conf import settings
from django.contrib.auth.models import Group
from django.db import models


class UserProfile(models.Model):
    """Stores the application role assigned to each user."""

    class Role(models.TextChoices):
        SALES_EXECUTIVE = 'sales_executive', 'Sales Executive'
        FINANCE = 'finance', 'Finance'
        QUALITY_ASSURANCE = 'quality_assurance', 'Quality Assurance'
        PLANT_ENGINEER = 'plant_engineer', 'Plant Engineer'
        SALES_MANAGER = 'sales_manager', 'Sales Manager'
        CLIENT_COORDINATOR = 'client_coordinator', 'Client Coordinator'
        ADMINISTRATOR = 'administrator', 'Administrator'
        GUESTS = 'guests', 'Guests'

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='profile',
    )
    role = models.CharField(
        max_length=32,
        choices=Role.choices,
        default=Role.SALES_EXECUTIVE,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'{self.user.username} ({self.get_role_display()})'

    def sync_group(self):
        """Ensure the user's Django auth Group matches their assigned role."""
        role_group_names = list(self.Role.labels)
        target_group, _ = Group.objects.get_or_create(name=self.get_role_display())
        stale_groups = Group.objects.filter(name__in=role_group_names).exclude(pk=target_group.pk)
        if stale_groups.exists():
            self.user.groups.remove(*stale_groups)
        self.user.groups.add(target_group)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self.sync_group()


def assign_user_role(user, role):
    """Create or update a user's profile role and sync its Django Group."""
    profile, _ = UserProfile.objects.update_or_create(
        user=user,
        defaults={'role': role},
    )
    # Keep an already-loaded User instance's reverse OneToOne cache fresh.
    UserProfile.user.field.remote_field.set_cached_value(user, profile)
    return profile
