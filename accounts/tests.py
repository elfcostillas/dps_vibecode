import json
import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from .mixins import user_has_role
from .models import UserProfile, assign_user_role

User = get_user_model()

EXPECTED_ROLE_LABELS = [
    'Sales Executive',
    'Finance',
    'Quality Assurance',
    'Plant Engineer',
    'Sales Manager',
    'Client Coordinator',
    'Administrator',
    'Guests',
]


def _extract_json_script(content, element_id):
    pattern = rf'<script id="{re.escape(element_id)}" type="application/json">(.*?)</script>'
    match = re.search(pattern, content, re.DOTALL)
    assert match is not None, f'Missing json_script #{element_id}'
    return json.loads(match.group(1))


class AccountsTests(TestCase):
    def test_compiled_offline_assets_exist(self):
        dist_dir = Path(settings.BASE_DIR) / 'static' / 'dist'
        self.assertTrue((dist_dir / 'auth.css').is_file())
        self.assertTrue((dist_dir / 'auth.js').is_file())

    def test_role_groups_seeded_by_migration(self):
        existing = set(Group.objects.values_list('name', flat=True))
        for label in EXPECTED_ROLE_LABELS:
            self.assertIn(label, existing)

    def test_login_page_uses_local_vue_and_tailwind_bundle(self):
        response = self.client.get(reverse('accounts:login'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode('utf-8')
        self.assertIn('id="login-app"', html)
        self.assertIn('dist/auth.css', html)
        self.assertIn('dist/auth.js', html)
        self.assertNotIn('cdn.tailwindcss.com', html)
        self.assertNotIn('unpkg.com', html)

    def test_register_page_uses_local_vue_bundle_and_exposes_roles(self):
        response = self.client.get(reverse('accounts:register'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode('utf-8')
        self.assertIn('id="register-app"', html)
        self.assertIn('dist/auth.css', html)
        self.assertIn('dist/auth.js', html)
        self.assertNotIn('cdn.tailwindcss.com', html)
        self.assertNotIn('unpkg.com', html)
        role_choices = _extract_json_script(html, 'auth-role-choices')
        self.assertEqual([item['label'] for item in role_choices], EXPECTED_ROLE_LABELS)

    def test_invalid_login_serializes_initial_data_and_errors(self):
        response = self.client.post(
            reverse('accounts:login'),
            {'username': 'unknown_user', 'password': 'wrongpassword'},
        )
        self.assertEqual(response.status_code, 200)
        html = response.content.decode('utf-8')
        initial = _extract_json_script(html, 'auth-initial-data')
        errors = _extract_json_script(html, 'auth-server-errors')
        self.assertEqual(initial['username'], 'unknown_user')
        self.assertIn('__all__', errors)

    def test_invalid_register_serializes_errors_and_preserves_fields(self):
        response = self.client.post(
            reverse('accounts:register'),
            {
                'username': 'charlie',
                'email': 'charlie@example.com',
                'first_name': 'Charlie',
                'last_name': 'Dev',
                'role': UserProfile.Role.FINANCE,
                'password1': 'Str0ngPass!123',
                'password2': 'Mismatch!123',
            },
        )
        self.assertEqual(response.status_code, 200)
        html = response.content.decode('utf-8')
        initial = _extract_json_script(html, 'auth-initial-data')
        errors = _extract_json_script(html, 'auth-server-errors')
        self.assertEqual(initial['username'], 'charlie')
        self.assertEqual(initial['email'], 'charlie@example.com')
        self.assertEqual(initial['role'], UserProfile.Role.FINANCE)
        self.assertIn('password2', errors)

    def test_register_requires_valid_role(self):
        response = self.client.post(
            reverse('accounts:register'),
            {
                'username': 'no_role_user',
                'email': 'norole@example.com',
                'role': 'invalid_role',
                'password1': 'Str0ngPass!123',
                'password2': 'Str0ngPass!123',
            },
        )
        self.assertEqual(response.status_code, 200)
        errors = _extract_json_script(response.content.decode('utf-8'), 'auth-server-errors')
        self.assertIn('role', errors)
        self.assertFalse(User.objects.filter(username='no_role_user').exists())

    def test_register_creates_user_profile_and_syncs_group(self):
        response = self.client.post(
            reverse('accounts:register'),
            {
                'username': 'alice',
                'email': 'alice@example.com',
                'first_name': 'Alice',
                'last_name': 'Tester',
                'role': UserProfile.Role.PLANT_ENGINEER,
                'password1': 'Str0ngPass!123',
                'password2': 'Str0ngPass!123',
            },
        )
        self.assertRedirects(response, reverse('workspace:dashboard'))
        user = User.objects.get(username='alice')
        self.assertEqual(user.profile.role, UserProfile.Role.PLANT_ENGINEER)
        self.assertTrue(user.groups.filter(name='Plant Engineer').exists())
        self.assertIn('_auth_user_id', self.client.session)

    def test_assign_user_role_updates_group_and_preserves_custom_groups(self):
        user = User.objects.create_user(username='dana', password='Str0ngPass!123')
        custom_group, _ = Group.objects.get_or_create(name='Custom Reviewers')
        user.groups.add(custom_group)

        assign_user_role(user, UserProfile.Role.SALES_EXECUTIVE)
        self.assertTrue(user.groups.filter(name='Sales Executive').exists())
        self.assertTrue(user.groups.filter(name='Custom Reviewers').exists())

        assign_user_role(user, UserProfile.Role.SALES_MANAGER)
        self.assertFalse(user.groups.filter(name='Sales Executive').exists())
        self.assertTrue(user.groups.filter(name='Sales Manager').exists())
        self.assertTrue(user.groups.filter(name='Custom Reviewers').exists())
        self.assertTrue(user_has_role(user, UserProfile.Role.SALES_MANAGER))
        self.assertFalse(user_has_role(user, UserProfile.Role.FINANCE))

    def test_admin_navbar_link_only_visible_to_administrators(self):
        admin = User.objects.create_user(username='admin_user', password='Str0ngPass!123')
        assign_user_role(admin, UserProfile.Role.ADMINISTRATOR)
        self.client.force_login(admin)
        response = self.client.get(reverse('workspace:dashboard'))
        self.assertContains(response, reverse('accounts:manage_user_roles'))

        regular = User.objects.create_user(username='regular_user', password='Str0ngPass!123')
        assign_user_role(regular, UserProfile.Role.FINANCE)
        self.client.force_login(regular)
        response = self.client.get(reverse('workspace:dashboard'))
        self.assertNotContains(response, reverse('accounts:manage_user_roles'))

    def test_login_and_logout_flow(self):
        User.objects.create_user(username='bob', password='Str0ngPass!123')
        login_response = self.client.post(
            reverse('accounts:login'),
            {'username': 'bob', 'password': 'Str0ngPass!123'},
        )
        self.assertRedirects(login_response, reverse('workspace:dashboard'))

        logout_response = self.client.post(reverse('accounts:logout'))
        self.assertRedirects(logout_response, reverse('workspace:home'))
        self.assertNotIn('_auth_user_id', self.client.session)


class ManageUserRolesTests(TestCase):
    """Administrator-only page for changing user roles."""

    def setUp(self):
        self.admin = User.objects.create_user(
            username='role_admin',
            password='Str0ngPass!123',
        )
        assign_user_role(self.admin, UserProfile.Role.ADMINISTRATOR)
        self.target = User.objects.create_user(
            username='role_target',
            password='Str0ngPass!123',
        )
        assign_user_role(self.target, UserProfile.Role.SALES_EXECUTIVE)
        self.url = reverse('accounts:manage_user_roles')

    def test_administrator_can_open_role_page(self):
        self.client.force_login(self.admin)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Manage Users')
        self.assertContains(response, self.target.username)

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={self.url}")

    def test_non_administrator_gets_forbidden(self):
        self.client.force_login(self.target)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_administrator_can_change_another_users_role(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            self.url,
            {'user_id': self.target.pk, 'role': UserProfile.Role.FINANCE},
        )
        self.assertRedirects(response, self.url)
        self.target.refresh_from_db()
        self.assertEqual(self.target.profile.role, UserProfile.Role.FINANCE)
        self.assertTrue(self.target.groups.filter(name='Finance').exists())
        self.assertFalse(self.target.groups.filter(name='Sales Executive').exists())

    def test_administrator_cannot_change_own_role(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            self.url,
            {'user_id': self.admin.pk, 'role': UserProfile.Role.GUESTS},
            follow=True,
        )
        self.assertContains(response, 'You cannot change your own role.')
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.profile.role, UserProfile.Role.ADMINISTRATOR)

    def test_invalid_role_is_rejected(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            self.url,
            {'user_id': self.target.pk, 'role': 'not_a_real_role'},
            follow=True,
        )
        self.assertContains(response, 'Please choose a valid role.')
        self.target.refresh_from_db()
        self.assertEqual(self.target.profile.role, UserProfile.Role.SALES_EXECUTIVE)

    def test_administrator_can_edit_another_users_account(self):
        self.client.force_login(self.admin)
        edit_url = reverse('accounts:user_edit', args=[self.target.pk])
        response = self.client.get(edit_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Edit Account')
        self.assertContains(response, self.target.username)

        response = self.client.post(
            edit_url,
            {
                'username': 'renamed_target',
                'email': 'renamed@example.com',
                'first_name': 'Renamed',
                'last_name': 'User',
                'is_active': 'on',
                'role': UserProfile.Role.QUALITY_ASSURANCE,
            },
        )
        self.assertRedirects(response, self.url)

        self.target.refresh_from_db()
        self.assertEqual(self.target.username, 'renamed_target')
        self.assertEqual(self.target.email, 'renamed@example.com')
        self.assertEqual(self.target.first_name, 'Renamed')
        self.assertEqual(self.target.last_name, 'User')
        self.assertTrue(self.target.is_active)
        self.assertEqual(
            UserProfile.objects.get(user=self.target).role,
            UserProfile.Role.QUALITY_ASSURANCE,
        )
        self.assertTrue(self.target.groups.filter(name='Quality Assurance').exists())

    def test_administrator_can_deactivate_another_user(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse('accounts:user_edit', args=[self.target.pk]),
            {
                'username': self.target.username,
                'email': self.target.email or 'target@example.com',
                'first_name': self.target.first_name,
                'last_name': self.target.last_name,
                'role': UserProfile.Role.SALES_EXECUTIVE,
            },
        )
        self.assertRedirects(response, self.url)
        self.target.refresh_from_db()
        self.assertFalse(self.target.is_active)

    def test_non_administrator_cannot_edit_users(self):
        self.client.force_login(self.target)
        response = self.client.get(reverse('accounts:user_edit', args=[self.admin.pk]))
        self.assertEqual(response.status_code, 403)

    def test_administrator_can_reset_another_users_password(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse('accounts:user_edit', args=[self.target.pk]),
            {
                'username': self.target.username,
                'email': 'target@example.com',
                'first_name': self.target.first_name,
                'last_name': self.target.last_name,
                'is_active': 'on',
                'role': UserProfile.Role.SALES_EXECUTIVE,
                'password1': 'NewStr0ng!456',
                'password2': 'NewStr0ng!456',
            },
        )
        self.assertRedirects(response, self.url)
        self.target.refresh_from_db()
        self.assertTrue(self.target.check_password('NewStr0ng!456'))
        self.assertFalse(self.target.check_password('Str0ngPass!123'))

    def test_password_mismatch_is_rejected(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse('accounts:user_edit', args=[self.target.pk]),
            {
                'username': self.target.username,
                'email': 'target@example.com',
                'role': UserProfile.Role.SALES_EXECUTIVE,
                'password1': 'NewStr0ng!456',
                'password2': 'Different!456',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'The two password fields did not match.')
        self.target.refresh_from_db()
        self.assertTrue(self.target.check_password('Str0ngPass!123'))

    def test_weak_password_is_rejected(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse('accounts:user_edit', args=[self.target.pk]),
            {
                'username': self.target.username,
                'email': 'target@example.com',
                'role': UserProfile.Role.SALES_EXECUTIVE,
                'password1': '123',
                'password2': '123',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'too short')
        self.target.refresh_from_db()
        self.assertTrue(self.target.check_password('Str0ngPass!123'))

    def test_blank_password_keeps_existing_password(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse('accounts:user_edit', args=[self.target.pk]),
            {
                'username': self.target.username,
                'email': 'target@example.com',
                'role': UserProfile.Role.SALES_EXECUTIVE,
            },
        )
        self.assertRedirects(response, self.url)
        self.target.refresh_from_db()
        self.assertTrue(self.target.check_password('Str0ngPass!123'))

    def test_self_password_change_keeps_session_active(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse('accounts:user_edit', args=[self.admin.pk]),
            {
                'username': self.admin.username,
                'email': 'admin@example.com',
                'role': UserProfile.Role.ADMINISTRATOR,
                'password1': 'NewStr0ng!456',
                'password2': 'NewStr0ng!456',
            },
        )
        self.assertRedirects(response, self.url)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password('NewStr0ng!456'))
        self.assertIn('_auth_user_id', self.client.session)
        self.assertEqual(
            self.client.get(reverse('workspace:dashboard')).status_code,
            200,
        )

    def test_administrator_cannot_edit_superuser(self):
        superuser = User.objects.create_superuser(
            username='edit_superuser',
            email='super@example.com',
            password='Str0ngPass!123',
        )
        self.client.force_login(self.admin)
        response = self.client.get(reverse('accounts:user_edit', args=[superuser.pk]))
        self.assertEqual(response.status_code, 403)

    def test_administrator_cannot_change_own_role_or_active_status(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse('accounts:user_edit', args=[self.admin.pk]),
            {
                'username': self.admin.username,
                'email': 'admin@example.com',
                'first_name': '',
                'last_name': '',
                'role': UserProfile.Role.GUESTS,
            },
        )
        self.assertRedirects(response, self.url)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.assertEqual(
            UserProfile.objects.get(user=self.admin).role,
            UserProfile.Role.ADMINISTRATOR,
        )

    def test_administrator_cannot_change_superuser_role(self):
        superuser = User.objects.create_superuser(
            username='role_superuser',
            email='super@example.com',
            password='Str0ngPass!123',
        )
        self.client.force_login(self.admin)
        response = self.client.post(
            self.url,
            {'user_id': superuser.pk, 'role': UserProfile.Role.GUESTS},
            follow=True,
        )
        self.assertContains(response, 'Only a superuser can change a superuser role.')
        self.assertFalse(
            UserProfile.objects.filter(
                user=superuser,
                role=UserProfile.Role.GUESTS,
            ).exists()
        )
