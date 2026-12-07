import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.messages.storage.cookie import CookieStorage
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import UserProfile, assign_user_role

from .models import MenuMain, MenuSub, MenuSubRole, Project, TaskItem
from .views import (
    ApprovedSchedulesView,
    EDITABLE_SCHEDULE_FIELDS,
    EDIT_SCHEDULE_FIELDS,
    EditPouringSchedulesView,
    FINANCE_SCHEDULE_FIELDS,
    _approval_steps,
    _design_status_class,
    _group_schedules_by_plant,
)

User = get_user_model()


class WorkspaceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='owner', password='Str0ngPass!123')
        self.other = User.objects.create_user(username='other', password='Str0ngPass!123')
        self.project = Project.objects.create(owner=self.user, name='Launch')
        self.task = TaskItem.objects.create(
            owner=self.user,
            project=self.project,
            title='Write docs',
            status=TaskItem.Status.TODO,
            priority=TaskItem.Priority.HIGH,
            due_date=timezone.localdate() - timedelta(days=1),
        )

    def test_dashboard_requires_login(self):
        response = self.client.get(reverse('workspace:dashboard'))
        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={reverse('workspace:dashboard')}",
        )

    def test_dashboard_shows_metrics_for_owner(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('workspace:dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['stats']['total'], 1)
        self.assertEqual(response.context['stats']['overdue'], 1)

    def test_task_crud_and_toggle(self):
        self.client.force_login(self.user)
        create_resp = self.client.post(
            reverse('workspace:task_create'),
            {
                'title': 'Deploy app',
                'project': self.project.pk,
                'status': TaskItem.Status.TODO,
                'priority': TaskItem.Priority.MEDIUM,
                'description': 'Prepare release checklist',
            },
        )
        created = TaskItem.objects.get(title='Deploy app')
        self.assertRedirects(create_resp, reverse('workspace:task_detail', kwargs={'pk': created.pk}))

        toggle_resp = self.client.post(
            reverse('workspace:task_toggle', kwargs={'pk': created.pk}),
            {'next': reverse('workspace:task_list')},
        )
        self.assertRedirects(toggle_resp, reverse('workspace:task_list'))
        created.refresh_from_db()
        self.assertEqual(created.status, TaskItem.Status.IN_PROGRESS)

        delete_resp = self.client.post(
            reverse('workspace:task_delete', kwargs={'pk': created.pk})
        )
        self.assertRedirects(delete_resp, reverse('workspace:task_list'))
        self.assertFalse(TaskItem.objects.filter(pk=created.pk).exists())

    def test_user_cannot_access_other_users_task(self):
        self.client.force_login(self.other)
        detail_resp = self.client.get(
            reverse('workspace:task_detail', kwargs={'pk': self.task.pk})
        )
        self.assertEqual(detail_resp.status_code, 404)

        edit_resp = self.client.post(
            reverse('workspace:task_edit', kwargs={'pk': self.task.pk}),
            {'title': 'Hacked', 'status': TaskItem.Status.DONE, 'priority': TaskItem.Priority.LOW},
        )
        self.assertEqual(edit_resp.status_code, 404)
        self.task.refresh_from_db()
        self.assertEqual(self.task.title, 'Write docs')

    def test_toggle_ignores_external_redirect(self):
        self.client.force_login(self.user)
        resp = self.client.post(
            reverse('workspace:task_toggle', kwargs={'pk': self.task.pk}),
            {'next': 'https://evil.example.com/phish'},
        )
        self.assertRedirects(resp, reverse('workspace:task_list'))

    def test_task_filter_by_query_and_status(self):
        TaskItem.objects.create(
            owner=self.user,
            title='Review PR',
            status=TaskItem.Status.DONE,
            priority=TaskItem.Priority.LOW,
        )
        self.client.force_login(self.user)
        resp = self.client.get(
            reverse('workspace:task_list'),
            {'q': 'docs', 'status': TaskItem.Status.TODO},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(list(resp.context['tasks']), [self.task])


class NavigationTests(TestCase):
    """Role-filtered navigation built from the menu_main/menu_sub tables."""

    @classmethod
    def setUpTestData(cls):
        # The menu tables may already be seeded by the data migration.
        MenuSubRole.objects.all().delete()
        MenuSub.objects.all().delete()
        MenuMain.objects.all().delete()

        cls.schedule_main = MenuMain.objects.create(
            description='Pouring Schedules',
            href='#',
            icon='pi pi-file-edit',
        )
        cls.sales_main = MenuMain.objects.create(
            description='Sales Pipeline',
            href='#',
            icon='pi pi-sitemap',
        )
        cls.pouring_edit = MenuSub.objects.create(
            main=cls.schedule_main,
            description='Edit Pouring Schedules',
            href='/edit-pouring-schedules',
        )
        cls.pending_schedules = MenuSub.objects.create(
            main=cls.schedule_main,
            description='Pending Schedules',
            href='/pending-schedules',
        )
        cls.rescheduled_pourings = MenuSub.objects.create(
            main=cls.schedule_main,
            description='Rescheduled Pourings',
            href='/rescheduled-pourings',
        )
        cls.sales_lead = MenuSub.objects.create(
            main=cls.sales_main,
            description='Sales Lead',
            href='/sales-lead',
        )
        cls.sales_quote = MenuSub.objects.create(
            main=cls.sales_main,
            description='Sales Quotation',
            href='/sales-quotation',
        )

        cls.finance_group = Group.objects.get(name='Finance')
        cls.sales_group = Group.objects.get(name='Sales Executive')
        MenuSubRole.objects.create(group=cls.finance_group, menu_sub=cls.pouring_edit)
        MenuSubRole.objects.create(group=cls.sales_group, menu_sub=cls.pouring_edit)
        MenuSubRole.objects.create(group=cls.sales_group, menu_sub=cls.sales_lead)
        MenuSubRole.objects.create(group=cls.sales_group, menu_sub=cls.sales_quote)

    def _schedule_sub_ids(self, response):
        for item in response.context['menu_navigation']:
            if item['main'].pk == self.schedule_main.pk:
                return [sub.pk for sub in item['subs']]
        return []

    def _expected_schedule_sub_ids(self):
        return [
            self.pouring_edit.pk,
            self.pending_schedules.pk,
            self.rescheduled_pourings.pk,
        ]

    def test_role_only_sees_its_allowed_sub_menus(self):
        finance_user = User.objects.create_user(
            username='finance_nav',
            password='Str0ngPass!123',
        )
        assign_user_role(finance_user, UserProfile.Role.FINANCE)
        self.client.force_login(finance_user)

        response = self.client.get(reverse('workspace:dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Pouring Schedules')
        self.assertContains(response, 'Edit Pouring Schedules')
        self.assertContains(response, 'Pending Schedules')
        self.assertContains(response, 'Rescheduled Pourings')
        self.assertNotContains(response, 'Sales Pipeline')
        self.assertNotContains(response, 'Sales Lead')

        self.assertEqual(
            [item['main'].pk for item in response.context['menu_navigation']],
            [self.schedule_main.pk],
        )
        self.assertEqual(
            self._schedule_sub_ids(response),
            self._expected_schedule_sub_ids(),
        )

    def test_sales_role_sees_sales_pipeline_sub_menus(self):
        sales_user = User.objects.create_user(
            username='sales_nav',
            password='Str0ngPass!123',
        )
        assign_user_role(sales_user, UserProfile.Role.SALES_EXECUTIVE)
        self.client.force_login(sales_user)

        response = self.client.get(reverse('workspace:dashboard'))
        self.assertContains(response, 'Sales Pipeline')
        self.assertContains(response, 'Sales Lead')
        self.assertContains(response, 'Sales Quotation')
        self.assertContains(response, 'Edit Pouring Schedules')
        self.assertContains(response, 'Pending Schedules')
        self.assertContains(response, 'Rescheduled Pourings')
        self.assertEqual(
            [item['main'].pk for item in response.context['menu_navigation']],
            [self.schedule_main.pk, self.sales_main.pk],
        )

    def test_superuser_sees_all_sub_menus(self):
        superuser = User.objects.create_superuser(
            username='nav_superuser',
            email='nav@example.com',
            password='Str0ngPass!123',
        )
        self.client.force_login(superuser)

        response = self.client.get(reverse('workspace:dashboard'))
        self.assertContains(response, 'Edit Pouring Schedules')
        self.assertContains(response, 'Pending Schedules')
        self.assertContains(response, 'Rescheduled Pourings')
        self.assertContains(response, 'Sales Lead')
        self.assertContains(response, 'Sales Quotation')

    def test_pouring_schedules_is_visible_for_every_role(self):
        for index, role in enumerate(UserProfile.Role.values):
            user = User.objects.create_user(
                username=f'pour_nav_{index}',
                password='Str0ngPass!123',
            )
            assign_user_role(user, role)
            self.client.force_login(user)

            response = self.client.get(reverse('workspace:dashboard'))
            self.assertContains(response, 'Edit Pouring Schedules')
            self.assertContains(response, 'Pending Schedules')
            self.assertContains(response, 'Rescheduled Pourings')
            self.assertEqual(
                self._schedule_sub_ids(response),
                self._expected_schedule_sub_ids(),
            )

    def test_user_without_profile_still_sees_pouring_schedules(self):
        user = User.objects.create_user(
            username='no_profile_nav',
            password='Str0ngPass!123',
        )
        self.client.force_login(user)

        response = self.client.get(reverse('workspace:dashboard'))
        self.assertEqual(
            [item['main'].pk for item in response.context['menu_navigation']],
            [self.schedule_main.pk],
        )
        self.assertEqual(
            self._schedule_sub_ids(response),
            self._expected_schedule_sub_ids(),
        )
        self.assertContains(response, 'Edit Pouring Schedules')

    def test_anonymous_user_gets_empty_navigation(self):
        response = self.client.get(reverse('workspace:home'))
        self.assertEqual(response.context['menu_navigation'], [])


class ApprovedScheduleGroupingTests(SimpleTestCase):
    """Grouping and per-plant batch volume totals for Approved Schedules."""

    def test_groups_schedules_by_plant_and_totals_batch_volume(self):
        schedules = [
            {'batching_plant': 'Plant 3', 'batch_vol': Decimal('1.50')},
            {'batching_plant': 'Plant 3', 'batch_vol': Decimal('2.25')},
            {'batching_plant': 'Plant 4', 'batch_vol': None},
            {'batching_plant': None, 'batch_vol': Decimal('3.00')},
        ]

        groups = _group_schedules_by_plant(schedules)

        self.assertEqual(
            [group['plant'] for group in groups],
            ['Plant 3', 'Plant 4', 'Unassigned'],
        )
        self.assertEqual(groups[0]['total_volume'], Decimal('3.75'))
        self.assertEqual(len(groups[0]['schedules']), 2)
        self.assertEqual(groups[1]['total_volume'], Decimal('0'))
        self.assertEqual(groups[2]['total_volume'], Decimal('3.00'))


class ApprovedSchedulesQueryTests(TestCase):
    """The Approved Schedules query only returns fully approved schedules."""

    def setUp(self):
        self.user = User.objects.create_user(username='viewer', password='secret123')

    def test_query_requires_all_approvals(self):
        cursor = MagicMock()
        cursor.description = [('o202_id',), ('batching_plant',), ('batch_vol',)]
        cursor.fetchall.return_value = []

        request = RequestFactory().get('/approved-schedules')
        request.user = self.user

        with patch('workspace.views.connection') as connection_mock:
            connection_mock.cursor.return_value.__enter__.return_value = cursor
            response = ApprovedSchedulesView.as_view()(request)

        self.assertEqual(response.status_code, 200)
        sql = cursor.execute.call_args[0][0]
        self.assertIn("`modified_date` = %s", sql)
        self.assertIn("`acctg_remarks` = 'APPROVED'", sql)
        self.assertIn("`coor_status` = 'Approved'", sql)
        self.assertIn("`smd_status` = 'Approved'", sql)
        self.assertIn("`manager_status` = 'Approved'", sql)
        self.assertIn('`qa_rep` IS NOT NULL', sql)
        self.assertIn('`qc_remarks` IS NOT NULL', sql)


class ApprovalStepsTests(SimpleTestCase):
    """Approval state derived from the legacy status columns."""

    @staticmethod
    def _schedule(**overrides):
        schedule = {
            'coor_status': 'Approved',
            'acctg_remarks': 'APPROVED',
            'qa_rep': 'QC 7',
            'qc_remarks': 'Okay',
            'smd_status': 'Approved',
            'manager_status': 'Approved',
        }
        schedule.update(overrides)
        return schedule

    def test_all_five_steps_approved(self):
        steps = _approval_steps(self._schedule())
        self.assertEqual([step['approved'] for step in steps], [True] * 5)
        self.assertEqual(
            [step['code'] for step in steps],
            ['CC', 'FIN', 'QA', 'SM', 'PLANT'],
        )

    def test_unapproved_and_placeholder_values(self):
        steps = _approval_steps(
            self._schedule(
                coor_status='Unapproved',
                acctg_remarks='HOLD-NP',
                qa_rep='None',
                qc_remarks='None',
                smd_status=None,
                manager_status='',
            )
        )
        self.assertEqual([step['approved'] for step in steps], [False] * 5)

    def test_qa_requires_both_fields(self):
        steps = _approval_steps(self._schedule(qa_rep='QC 7', qc_remarks=''))
        qa = next(step for step in steps if step['code'] == 'QA')
        self.assertFalse(qa['approved'])


class EditPouringSchedulesTests(TestCase):
    """Read-only Edit Pouring Schedules list."""

    def setUp(self):
        self.user = User.objects.create_user(username='viewer', password='secret123')

    def test_url_resolves(self):
        self.assertEqual(
            reverse('workspace:edit_pouring_schedules'),
            '/edit-pouring-schedules',
        )

    def _get_response(self, rows=(), path='/edit-pouring-schedules'):
        cursor = MagicMock()
        cursor.description = [(field,) for field in EDIT_SCHEDULE_FIELDS]
        cursor.fetchall.return_value = list(rows)

        request = RequestFactory().get(path)
        request.user = self.user

        with patch('workspace.views.connection') as connection_mock:
            connection_mock.cursor.return_value.__enter__.return_value = cursor
            response = EditPouringSchedulesView.as_view()(request)

        return response, cursor

    def test_query_filters_only_by_modified_date(self):
        response, cursor = self._get_response()

        self.assertEqual(response.status_code, 200)
        sql = cursor.execute.call_args[0][0]
        self.assertIn('`modified_date` = %s', sql)
        self.assertNotIn('`acctg_remarks` =', sql)
        self.assertNotIn('`coor_status` =', sql)
        self.assertNotIn('`archive_status`', sql)

    def test_context_builds_plant_groups_and_approval_chips(self):
        row = (
            123, 1, 'P-001', 'Project A', 'Customer A', 'C-1', 'PO-1',
            'Structural', 'Beam', date(2026, 12, 3), '08:30',
            Decimal('12.5'), 'Plant 3', 'Approved', 'APPROVED',
            'QC 7', 'Okay', 'Approved', 'Unapproved',
            'Okay', '4000', '3/4', '28D', 'S6', 10041674,
            'Yes', 'OK', 'Test remarks', '2', '1', '1', '2', 'None', 3, 1,
        )
        response, _ = self._get_response(rows=[row])

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context_data['schedule_count'], 1)
        self.assertEqual(response.context_data['approved_count'], 0)

        groups = response.context_data['plant_groups']
        self.assertEqual([group['plant'] for group in groups], ['Plant 3'])
        self.assertEqual(groups[0]['total_volume'], Decimal('12.5'))

        steps = response.context_data['schedules'][0]['approvals']
        self.assertEqual(
            [step['code'] for step in steps],
            ['CC', 'FIN', 'QA', 'SM', 'PLANT'],
        )
        self.assertEqual(
            [step['approved'] for step in steps],
            [True, True, True, True, False],
        )
        self.assertEqual(
            response.context_data['schedules'][0]['design_row_class'],
            'row-design-okay',
        )
        self.assertEqual(
            response.context_data['pour_totals'],
            [{'pour_type': 'Structural', 'total_volume': Decimal('12.5')}],
        )
        self.assertEqual(
            response.context_data['overall_total'],
            Decimal('12.5'),
        )

    def test_pour_totals_group_volumes(self):
        def make_row(volume, pour_type, plant='Plant 3'):
            return (
                1, 1, 'P', 'Project', 'Customer', 'C', 'PO',
                pour_type, 'Beam', date(2026, 12, 3), '08:30',
                Decimal(volume), plant, 'Unapproved', 'APPROVED',
                'QC', 'Okay', 'Approved', 'Unapproved',
                'Okay', '4000', '3/4', '28D', 'S6', 100,
                'Yes', 'OK', 'Test remarks', '2', '1', '1', '2', 'None', 3, 1,
            )

        response, _ = self._get_response(rows=[
            make_row('4.0', 'Structural'),
            make_row('2.5', None, 'Plant 4'),
        ])

        totals = [
            (item['pour_type'], item['total_volume'])
            for item in response.context_data['pour_totals']
        ]
        self.assertEqual(
            totals,
            [('Structural', Decimal('4.0')), ('Unassigned', Decimal('2.5'))],
        )
        self.assertEqual(
            response.context_data['overall_total'],
            Decimal('6.5'),
        )


class DesignRowClassTests(SimpleTestCase):
    """Row colour classes for the design status."""

    def test_okay_rows_are_green(self):
        self.assertEqual(_design_status_class('Okay'), 'row-design-okay')

    def test_insert_rows_are_yellow(self):
        self.assertEqual(_design_status_class('Insert'), 'row-design-insert')

    def test_other_statuses_have_no_class(self):
        self.assertEqual(_design_status_class('Pending'), '')
        self.assertEqual(_design_status_class(None), '')


class CoordinatorApprovalTests(TestCase):
    """Client Coordinator approval button and POST handling."""

    @staticmethod
    def _row(coor_status='Unapproved'):
        return (
            123, 1, 'P-001', 'Project A', 'Customer A', 'C-1', 'PO-1',
            'Structural', 'Beam', date(2026, 12, 3), '08:30',
            Decimal('12.5'), 'Plant 3', coor_status, 'APPROVED',
            'QC 7', 'Okay', 'Approved', 'Unapproved',
            'Okay', '4000', '3/4', '28D', 'S6', 10041674,
            'Yes', 'OK', 'Test remarks', '2', '1', '1', '2', 'None', 3, 1,
        )

    def setUp(self):
        self.coordinator = User.objects.create_user(
            username='coordinator', password='secret123',
        )
        assign_user_role(self.coordinator, UserProfile.Role.CLIENT_COORDINATOR)

        self.other = User.objects.create_user(username='other-role', password='secret123')
        assign_user_role(self.other, UserProfile.Role.QUALITY_ASSURANCE)

        self.admin = User.objects.create_user(username='admin', password='secret123')
        assign_user_role(self.admin, UserProfile.Role.ADMINISTRATOR)

    def _get_context(self, user, row):
        cursor = MagicMock()
        cursor.description = [(field,) for field in EDIT_SCHEDULE_FIELDS]
        cursor.fetchall.return_value = [row]

        request = RequestFactory().get('/edit-pouring-schedules')
        request.user = user

        with patch('workspace.views.connection') as connection_mock:
            connection_mock.cursor.return_value.__enter__.return_value = cursor
            response = EditPouringSchedulesView.as_view()(request)

        return response

    def _post(self, user, data, rowcount=1, before=('Unapproved', None)):
        request = RequestFactory().post('/edit-pouring-schedules', data)
        request.user = user
        request._messages = CookieStorage(request)

        cursor = MagicMock()
        cursor.rowcount = rowcount
        cursor.fetchone.return_value = before

        with patch('workspace.views.connection') as connection_mock:
            connection_mock.cursor.return_value.__enter__.return_value = cursor
            response = EditPouringSchedulesView.as_view()(request)

        return response, cursor, request

    @staticmethod
    def _execute_call(cursor, keyword):
        for call in cursor.execute.call_args_list:
            sql, params = call[0]
            if sql.lstrip().upper().startswith(keyword):
                return sql, params
        raise AssertionError(f'No {keyword} query was executed.')

    def test_coordinator_sees_approve_for_unapproved(self):
        response = self._get_context(self.coordinator, self._row())
        self.assertTrue(response.context_data['schedules'][0]['can_approve_coor'])

    def test_administrator_sees_approve_for_unapproved(self):
        response = self._get_context(self.admin, self._row())
        self.assertTrue(response.context_data['schedules'][0]['can_approve_coor'])

    def test_other_roles_do_not_see_approve(self):
        response = self._get_context(self.other, self._row())
        self.assertFalse(response.context_data['schedules'][0]['can_approve_coor'])

    def test_no_approve_button_when_already_approved(self):
        response = self._get_context(self.coordinator, self._row(coor_status='Approved'))
        self.assertFalse(response.context_data['schedules'][0]['can_approve_coor'])

    def test_coordinator_approval_updates_legacy_row(self):
        response, cursor, _ = self._post(
            self.coordinator,
            {'o202_id': '123', 'date': '2026-12-03'},
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn('date=2026-12-03', response.url)

        sql, params = self._execute_call(cursor, 'UPDATE')
        self.assertIn("`coor_status` = 'Approved'", sql)
        self.assertIn('`coor_approved_date` = %s', sql)
        self.assertIn("`coor_status` = 'Unapproved'", sql)
        self.assertEqual(params[1], 123)
        self.assertIsInstance(params[0], datetime)

    def test_coordinator_approval_writes_activity_log(self):
        response, cursor, _ = self._post(
            self.coordinator,
            {'o202_id': '123', 'date': '2026-12-03'},
        )

        self.assertEqual(response.status_code, 302)

        sql, params = self._execute_call(cursor, 'INSERT')
        self.assertIn('`dps`.`activity_log`', sql)
        self.assertEqual(params[1], 'edit_pouring_schedule')
        self.assertEqual(params[2], self.coordinator.pk)
        self.assertEqual(params[3], 'update')
        self.assertEqual(params[5], 123)

        log_data = json.loads(params[4])
        self.assertEqual(
            log_data['coor_status'],
            {'before': 'Unapproved', 'after': 'Approved'},
        )
        self.assertEqual(log_data['coor_approved_date']['before'], None)
        self.assertEqual(
            log_data['coor_approved_date']['after'],
            str(params[0]),
        )

    def test_non_coordinator_cannot_approve(self):
        response, cursor, _ = self._post(
            self.other,
            {'o202_id': '123', 'date': '2026-12-03'},
        )

        self.assertEqual(response.status_code, 302)
        cursor.execute.assert_not_called()

    def test_invalid_schedule_id_is_rejected(self):
        response, cursor, _ = self._post(self.coordinator, {'o202_id': 'abc'})

        self.assertEqual(response.status_code, 302)
        cursor.execute.assert_not_called()

    def test_already_approved_row_reports_no_change(self):
        response, _, request = self._post(
            self.coordinator,
            {'o202_id': '123'},
            rowcount=0,
        )

        self.assertEqual(response.status_code, 302)
        stored = [str(message) for message in request._messages]
        self.assertTrue(any('already approved' in message for message in stored))


class ScheduleEditorTests(TestCase):
    """Inline schedule editor for Client Coordinators and Administrators."""

    @staticmethod
    def _row():
        return (
            123, 1, 'P-001', 'Project A', 'Customer A', 'C-1', 'PO-1',
            'Structural', 'Beam', date(2026, 12, 3), '08:30',
            Decimal('12.5'), 'Plant 3', 'Unapproved', 'APPROVED',
            'QC 7', 'Okay', 'Approved', 'Unapproved',
            'Okay', '4000', '3/4', '28D', 'S6', 10041674,
            'Yes', 'OK', 'Test remarks', '2', '1', '1', '2', 'None', 3, 1,
        )

    @staticmethod
    def _form(**overrides):
        data = {
            'action': 'edit',
            'o202_id': '123',
            'date': '2026-12-03',
            'pour_type': 'PUMP 5',
            'structure': 'Beam',
            'act_vib_use': 'Yes',
            'act_vib_qc': 'OK',
            'remarks': 'Updated remarks',
            'design_status': 'Insert',
            'add_pipes': '2',
            'add_vibrator': '1',
            'add_slumpcone': '1',
            'add_beam': '2',
            'add_others': 'None',
            'vibrator_no': '3',
            'pumpcharge_no': '1',
        }
        data.update(overrides)
        return data

    def setUp(self):
        self.coordinator = User.objects.create_user(
            username='editor-coordinator', password='secret123',
        )
        assign_user_role(self.coordinator, UserProfile.Role.CLIENT_COORDINATOR)

        self.other = User.objects.create_user(
            username='editor-other', password='secret123',
        )
        assign_user_role(self.other, UserProfile.Role.QUALITY_ASSURANCE)

        self.admin = User.objects.create_user(
            username='editor-admin', password='secret123',
        )
        assign_user_role(self.admin, UserProfile.Role.ADMINISTRATOR)

    def _get_context(self, user):
        cursor = MagicMock()
        cursor.description = [(field,) for field in EDIT_SCHEDULE_FIELDS]
        cursor.fetchall.return_value = [self._row()]

        request = RequestFactory().get('/edit-pouring-schedules')
        request.user = user

        with patch('workspace.views.connection') as connection_mock:
            connection_mock.cursor.return_value.__enter__.return_value = cursor
            response = EditPouringSchedulesView.as_view()(request)

        return response

    def _post(self, user, data, rowcount=1):
        request = RequestFactory().post('/edit-pouring-schedules', data)
        request.user = user
        request._messages = CookieStorage(request)

        cursor = MagicMock()
        cursor.rowcount = rowcount

        with patch('workspace.views.connection') as connection_mock:
            connection_mock.cursor.return_value.__enter__.return_value = cursor
            response = EditPouringSchedulesView.as_view()(request)

        return response, cursor, request

    @staticmethod
    def _execute_call(cursor, keyword):
        for call in cursor.execute.call_args_list:
            sql, params = call[0]
            if sql.lstrip().upper().startswith(keyword):
                return sql, params
        raise AssertionError(f'No {keyword} query was executed.')

    def test_coordinator_and_administrator_can_edit(self):
        for user in (self.coordinator, self.admin):
            response = self._get_context(user)
            self.assertTrue(
                response.context_data['schedules'][0]['can_edit_schedule'],
            )

    def test_other_roles_cannot_edit(self):
        response = self._get_context(self.other)
        self.assertFalse(
            response.context_data['schedules'][0]['can_edit_schedule'],
        )

    def test_editor_save_updates_schedule(self):
        response, cursor, _ = self._post(self.coordinator, self._form())

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.url,
            '/edit-pouring-schedules?date=2026-12-03',
        )

        sql, params = cursor.execute.call_args[0]
        self.assertIn('SET `pour_type` = %s', sql)
        self.assertIn('`vibrator_no` = %s', sql)
        self.assertIn('`design_status` = %s', sql)
        self.assertNotIn('modified_date', sql)

        index = {
            field: position
            for position, field in enumerate(EDITABLE_SCHEDULE_FIELDS)
        }
        self.assertEqual(params[index['pour_type']], 'PUMP 5')
        self.assertEqual(params[index['remarks']], 'Updated remarks')
        self.assertEqual(params[index['design_status']], 'Insert')
        self.assertEqual(params[index['vibrator_no']], 3)
        self.assertEqual(params[index['pumpcharge_no']], 1)
        self.assertEqual(params[-1], 123)

    def test_blank_optional_fields_become_null(self):
        response, cursor, _ = self._post(
            self.coordinator,
            self._form(
                pour_type='',
                structure='',
                remarks='',
                add_pipes='',
                add_others='',
            ),
        )

        self.assertEqual(response.status_code, 302)
        _, params = cursor.execute.call_args[0]
        index = {
            field: position
            for position, field in enumerate(EDITABLE_SCHEDULE_FIELDS)
        }
        self.assertIsNone(params[index['pour_type']])
        self.assertIsNone(params[index['structure']])
        self.assertIsNone(params[index['remarks']])
        self.assertIsNone(params[index['add_pipes']])
        self.assertIsNone(params[index['add_others']])

    def test_non_permitted_role_cannot_save(self):
        response, cursor, _ = self._post(self.other, self._form())

        self.assertEqual(response.status_code, 302)
        cursor.execute.assert_not_called()

    def test_invalid_number_reopens_editor(self):
        response, cursor, request = self._post(
            self.coordinator,
            self._form(vibrator_no='abc'),
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn('edit=123', response.url)
        cursor.execute.assert_not_called()
        stored = [str(message) for message in request._messages]
        self.assertTrue(
            any('Vibrator No. must be a whole number.' in message for message in stored)
        )

    def test_invalid_design_status_is_rejected(self):
        response, cursor, _ = self._post(
            self.coordinator,
            self._form(design_status='Bogus'),
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn('edit=123', response.url)
        cursor.execute.assert_not_called()

    def test_required_numbers_are_enforced(self):
        response, cursor, _ = self._post(
            self.coordinator,
            self._form(vibrator_no=''),
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn('edit=123', response.url)
        cursor.execute.assert_not_called()

    def test_approve_action_still_uses_approval_flow(self):
        response, cursor, _ = self._post(
            self.coordinator,
            {'action': 'approve', 'o202_id': '123', 'date': '2026-12-03'},
        )

        self.assertEqual(response.status_code, 302)
        sql, _ = self._execute_call(cursor, 'UPDATE')
        self.assertIn("`coor_status` = 'Approved'", sql)


class FinanceEditViewTests(TestCase):
    """Finance role gets a finance-specific layout on the edit URL."""

    @staticmethod
    def _finance_row(acctg_remarks='Unapproved', coor_status='Approved'):
        return (
            123, 1, 'Customer A', 'CUST-001', 'Project A', 'P-001', 'C-1',
            'PO-1', date(2026, 12, 7), '08:30', 'Structural', 'Beam',
            Decimal('12.5'), acctg_remarks, coor_status, 'Plant 3',
            'B', 101, '4000', '3/4', '28D', 'S6', 'Okay',
        )

    @staticmethod
    def _edit_row():
        return (
            123, 1, 'P-001', 'Project A', 'Customer A', 'C-1', 'PO-1',
            'Structural', 'Beam', date(2026, 12, 3), '08:30',
            Decimal('12.5'), 'Plant 3', 'Unapproved', 'APPROVED',
            'QC 7', 'Okay', 'Approved', 'Unapproved',
            'Okay', '4000', '3/4', '28D', 'S6', 10041674,
            'Yes', 'OK', 'Test remarks', '2', '1', '1', '2', 'None', 3, 1,
        )

    def setUp(self):
        self.finance = User.objects.create_user(
            username='finance-user', password='secret123',
        )
        assign_user_role(self.finance, UserProfile.Role.FINANCE)

        self.coordinator = User.objects.create_user(
            username='finance-coordinator', password='secret123',
        )
        assign_user_role(
            self.coordinator,
            UserProfile.Role.CLIENT_COORDINATOR,
        )

        self.admin = User.objects.create_user(
            username='finance-admin', password='secret123',
        )
        assign_user_role(self.admin, UserProfile.Role.ADMINISTRATOR)

    def _get_context(self, user, row=None):
        is_finance = user == self.finance
        fields = (
            FINANCE_SCHEDULE_FIELDS if is_finance else EDIT_SCHEDULE_FIELDS
        )
        if row is None:
            row = self._finance_row() if is_finance else self._edit_row()
        cursor = MagicMock()
        cursor.description = [(field,) for field in fields]
        cursor.fetchall.return_value = [row]

        request = RequestFactory().get('/edit-pouring-schedules?date=2026-12-07')
        request.user = user

        credit_lines = {
            'CUST-001': {
                'credit_line': Decimal('5000000'),
                'debt_line': Decimal('250000'),
            },
        }
        with patch(
            'workspace.views._fetch_customer_credit_lines',
            return_value=credit_lines,
        ), patch('workspace.views.connection') as connection_mock:
            connection_mock.cursor.return_value.__enter__.return_value = cursor
            response = EditPouringSchedulesView.as_view()(request)

        return response, cursor

    def _post(self, user, data, rowcount=1, before=('Unapproved',)):
        request = RequestFactory().post('/edit-pouring-schedules', data)
        request.user = user
        request._messages = CookieStorage(request)

        cursor = MagicMock()
        cursor.rowcount = rowcount
        cursor.fetchone.return_value = before

        with patch('workspace.views.connection') as connection_mock:
            connection_mock.cursor.return_value.__enter__.return_value = cursor
            response = EditPouringSchedulesView.as_view()(request)

        return response, cursor, request

    @staticmethod
    def _execute_call(cursor, keyword):
        for call in cursor.execute.call_args_list:
            sql, params = call[0]
            if sql.lstrip().upper().startswith(keyword):
                return sql, params
        raise AssertionError(f'No {keyword} query was executed.')

    def test_finance_uses_finance_layout_on_edit_url(self):
        response, cursor = self._get_context(self.finance)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Finance view')
        self.assertContains(response, 'Modified date')
        self.assertEqual(
            response.context_data['schedules'][0]['o202_id'],
            123,
        )

        sql, params = cursor.execute.call_args[0]
        where = sql.split('WHERE', 1)[1]
        self.assertIn('`modified_date` = %s', sql)
        self.assertNotIn("`coor_status` = 'Approved'", where)
        self.assertNotIn('acctg_remarks', where)
        self.assertEqual(params, [date(2026, 12, 7)])
        self.assertTrue(
            response.context_data['schedules'][0]['can_approve_finance']
        )
        self.assertEqual(
            [group['plant'] for group in response.context_data['plant_groups']],
            ['Plant 3'],
        )
        self.assertEqual(
            response.context_data['plant_groups'][0]['total_volume'],
            Decimal('12.5'),
        )
        self.assertContains(response, 'Plant 3')
        self.assertContains(response, 'Schedule details')
        self.assertContains(response, 'Finance Approval')
        self.assertContains(response, 'Credit Line')
        self.assertContains(response, 'Debt Line')
        self.assertContains(response, '5,000,000.00')
        self.assertContains(response, '250,000.00')
        self.assertContains(response, 'Design Mix')
        self.assertContains(response, '4000')
        self.assertEqual(
            response.context_data['schedules'][0]['credit_line'],
            Decimal('5000000'),
        )
        self.assertEqual(
            response.context_data['schedules'][0]['debt_line'],
            Decimal('250000'),
        )
        self.assertEqual(
            response.context_data['schedules'][0]['design_row_class'],
            'row-design-okay',
        )

    def test_finance_review_flags_pending_client_coordinator(self):
        response, _ = self._get_context(
            self.finance,
            row=self._finance_row(coor_status='Unapproved'),
        )
        schedule = response.context_data['schedules'][0]

        self.assertFalse(schedule['can_approve_finance'])
        self.assertEqual(
            schedule['finance_status_label'],
            'Pending Client Coordinator',
        )

    def test_finance_review_flags_already_approved(self):
        response, _ = self._get_context(
            self.finance,
            row=self._finance_row(acctg_remarks='APPROVED'),
        )
        schedule = response.context_data['schedules'][0]

        self.assertFalse(schedule['can_approve_finance'])
        self.assertEqual(schedule['finance_status_label'], 'Approved')

    def test_administrator_keeps_edit_layout(self):
        response, cursor = self._get_context(self.admin)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Schedules modified on the selected date.')
        sql = cursor.execute.call_args[0][0]
        self.assertIn('`modified_date` = %s', sql)

    def test_finance_approval_updates_row_and_writes_log(self):
        response, cursor, _ = self._post(
            self.finance,
            {'o202_id': '123', 'date': '2026-12-07'},
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn('date=2026-12-07', response.url)

        update_sql, update_params = self._execute_call(cursor, 'UPDATE')
        self.assertIn("SET `acctg_remarks` = 'APPROVED'", update_sql)
        self.assertEqual(update_params, [123])

        insert_sql, insert_params = self._execute_call(cursor, 'INSERT')
        self.assertIn('`dps`.`activity_log`', insert_sql)
        self.assertEqual(insert_params[1], 'finance_schedule')
        self.assertEqual(insert_params[2], self.finance.pk)
        self.assertEqual(insert_params[3], 'update')
        self.assertEqual(insert_params[5], 123)

        log_data = json.loads(insert_params[4])
        self.assertEqual(
            log_data['acctg_remarks'],
            {'before': 'Unapproved', 'after': 'APPROVED'},
        )

    def test_finance_already_approved_row_reports_no_change(self):
        response, cursor, request = self._post(
            self.finance,
            {'o202_id': '123'},
            rowcount=0,
            before=('APPROVED',),
        )

        self.assertEqual(response.status_code, 302)
        stored = [str(message) for message in request._messages]
        self.assertTrue(
            any('no longer awaiting Finance approval' in message for message in stored)
        )
        self.assertFalse(
            any(
                call[0][0].lstrip().upper().startswith('INSERT')
                for call in cursor.execute.call_args_list
            )
        )

    def test_finance_invalid_schedule_id_is_rejected(self):
        response, cursor, _ = self._post(self.finance, {'o202_id': 'abc'})

        self.assertEqual(response.status_code, 302)
        cursor.execute.assert_not_called()
