from django.conf import settings
from django.contrib.auth.models import Group
from django.db import models
from django.urls import reverse
from django.utils import timezone


class MenuMain(models.Model):
    """Read-only mirror of the existing `menu_main` navigation table."""

    id = models.AutoField(primary_key=True)
    description = models.CharField(max_length=64, null=True, blank=True)
    href = models.CharField(max_length=128, null=True, blank=True)
    icon = models.CharField(max_length=32, null=True, blank=True)
    is_active = models.CharField(
        max_length=12,
        db_column='isActive',
        null=True,
        blank=True,
        default='false',
    )

    class Meta:
        managed = False
        db_table = 'menu_main'
        ordering = ['id']
        verbose_name = 'Main menu'
        verbose_name_plural = 'Main menus'

    def __str__(self):
        return self.description or f'Menu {self.pk}'


class MenuSub(models.Model):
    """Read-only mirror of the existing `menu_sub` navigation table."""

    id = models.AutoField(primary_key=True)
    main = models.ForeignKey(
        MenuMain,
        db_column='main_id',
        null=True,
        blank=True,
        on_delete=models.DO_NOTHING,
        related_name='subs',
    )
    description = models.CharField(max_length=64, null=True, blank=True)
    href = models.CharField(max_length=128, null=True, blank=True)
    icon = models.CharField(max_length=32, null=True, blank=True)

    class Meta:
        managed = False
        db_table = 'menu_sub'
        ordering = ['id']
        verbose_name = 'Sub menu'
        verbose_name_plural = 'Sub menus'

    def __str__(self):
        return self.description or f'Sub menu {self.pk}'


class MenuSubRole(models.Model):
    """Which role (Django auth group) can see a given sub menu."""

    group = models.ForeignKey(
        Group,
        on_delete=models.CASCADE,
        related_name='menu_sub_roles',
    )
    menu_sub = models.ForeignKey(
        MenuSub,
        on_delete=models.CASCADE,
        related_name='role_links',
    )

    class Meta:
        db_table = 'menu_sub_roles'
        ordering = ['group__name', 'menu_sub__id']
        constraints = [
            models.UniqueConstraint(
                fields=['group', 'menu_sub'],
                name='unique_menu_sub_role',
            ),
        ]
        verbose_name = 'Menu role access'
        verbose_name_plural = 'Menu role access'

    def __str__(self):
        return f'{self.group.name} -> {self.menu_sub.description}'


class Project(models.Model):
    """Logical grouping for user tasks."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='projects',
    )
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse('workspace:project_list')


class TaskItem(models.Model):
    """User-owned task tracked inside the DPS workspace."""

    class Status(models.TextChoices):
        TODO = 'todo', 'To Do'
        IN_PROGRESS = 'in_progress', 'In Progress'
        DONE = 'done', 'Done'

    class Priority(models.TextChoices):
        LOW = 'low', 'Low'
        MEDIUM = 'medium', 'Medium'
        HIGH = 'high', 'High'

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='tasks',
    )
    project = models.ForeignKey(
        Project,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='tasks',
    )
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.TODO,
    )
    priority = models.CharField(
        max_length=10,
        choices=Priority.choices,
        default=Priority.MEDIUM,
    )
    due_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse('workspace:task_detail', kwargs={'pk': self.pk})

    @property
    def is_overdue(self):
        """Return True when an unfinished task is past its due date."""
        return bool(
            self.due_date
            and self.status != self.Status.DONE
            and self.due_date < timezone.localdate()
        )
