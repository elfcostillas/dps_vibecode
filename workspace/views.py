import json
import logging
from datetime import date, datetime
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ObjectDoesNotExist
from django.db import connection
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    ListView,
    TemplateView,
    UpdateView,
)

from accounts.mixins import user_has_role
from accounts.models import UserProfile

from .forms import ProjectForm, TaskItemForm
from .models import Project, TaskItem


logger = logging.getLogger(__name__)


def _fetch_customer_credit_lines(cust_codes):
    """Read SAP OCRD credit/debt lines for the given customer codes.

    The lookup is read-only and fails soft: if SAP is unreachable the page
    still renders, with blank credit values.
    """
    codes = sorted({str(code).strip() for code in cust_codes if code})
    if not codes:
        return {}

    try:
        import pyodbc
    except ImportError:
        logger.warning('pyodbc is not installed; SAP credit lines are unavailable.')
        return {}

    connection_string = (
        f'DRIVER={{{settings.SAP_DB_DRIVER}}};'
        f'SERVER={settings.SAP_DB_HOST},{settings.SAP_DB_PORT};'
        f'DATABASE={settings.SAP_DB_NAME};'
        f'UID={settings.SAP_DB_USER};'
        f'PWD={settings.SAP_DB_PASSWORD};'
        'Encrypt=yes;TrustServerCertificate=yes;'
    )

    credits = {}
    sap_connection = None
    try:
        sap_connection = pyodbc.connect(connection_string, timeout=5)
        sap_cursor = sap_connection.cursor()
        # SQL Server allows at most 2100 parameters per statement.
        for start in range(0, len(codes), 500):
            chunk = codes[start:start + 500]
            placeholders = ', '.join('?' for _ in chunk)
            sap_cursor.execute(
                'SELECT OCRD.CardCode, OCRD.CreditLine, OCRD.DebtLine,'
                ' OCTG.PymntGroup FROM OCRD'
                ' LEFT JOIN OCTG ON OCRD.GroupNum = OCTG.GroupNum'
                f' WHERE OCRD.CardCode IN ({placeholders})',
                chunk,
            )
            for card_code, credit_line, debt_line, pymnt_group in (
                sap_cursor.fetchall()
            ):
                credits[card_code] = {
                    'credit_line': credit_line,
                    'debt_line': debt_line,
                    'pymnt_group': pymnt_group,
                }
    except Exception:
        logger.exception('Could not read customer credit lines from SAP OCRD.')
        return {}
    finally:
        if sap_connection is not None:
            sap_connection.close()

    return credits


class OwnerQuerysetMixin(LoginRequiredMixin):
    """Restrict queries to objects owned by the authenticated user."""

    def get_queryset(self):
        return super().get_queryset().filter(owner=self.request.user)


class HomeView(TemplateView):
    """Public landing page for the DPS full-stack application."""

    template_name = 'workspace/home.html'


class DashboardView(LoginRequiredMixin, TemplateView):
    """Authenticated overview showing task metrics, recent tasks, and projects."""

    template_name = 'workspace/dashboard.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user_tasks = TaskItem.objects.filter(owner=self.request.user).select_related('project')
        today = timezone.localdate()

        stats = user_tasks.aggregate(
            total=Count('id'),
            todo=Count('id', filter=Q(status=TaskItem.Status.TODO)),
            in_progress=Count('id', filter=Q(status=TaskItem.Status.IN_PROGRESS)),
            done=Count('id', filter=Q(status=TaskItem.Status.DONE)),
            overdue=Count(
                'id',
                filter=Q(due_date__lt=today) & ~Q(status=TaskItem.Status.DONE),
            ),
        )
        context['stats'] = stats
        context['recent_tasks'] = user_tasks[:6]
        context['projects'] = (
            Project.objects.filter(owner=self.request.user)
            .annotate(task_count=Count('tasks'))[:6]
        )
        return context


def _safe_identifier(value):
    """Allow only plain SQL identifiers so configured DB/table names are safe."""
    if not value or not all(char.isalnum() or char == '_' for char in value):
        raise ValueError(f'Unsafe SQL identifier: {value!r}')
    return value


def _changed_columns(before, after):
    """Return before/after values for the columns whose values changed."""
    changes = {}
    for column, new_value in after.items():
        old_value = before.get(column)
        if old_value != new_value:
            changes[column] = {'before': old_value, 'after': new_value}
    return changes


def _log_schedule_activity(
    cursor,
    *,
    user_id,
    timestamp,
    log_data,
    record_id,
    module='edit_pouring_schedule',
    action='update',
):
    """Insert one audit entry for a schedule change."""
    database = _safe_identifier(settings.ACTIVITY_LOG_DB)
    table = _safe_identifier(settings.ACTIVITY_LOG_TABLE)
    cursor.execute(
        f'INSERT INTO `{database}`.`{table}`'
        ' (`log_timestamp`, `log_module`, `log_user`, `log_action`,'
        ' `log_data`, `record_id`)'
        ' VALUES (%s, %s, %s, %s, %s, %s)',
        [
            timestamp,
            module,
            user_id,
            action,
            json.dumps(log_data, default=str),
            record_id,
        ],
    )


SCHEDULE_FIELDS = (
    'o202_id',
    'priority_no',
    'form_type',
    'form_no',
    'proj_code',
    'proj_name',
    'cust_name',
    'contract_no',
    'po_no',
    'act_vib_use',
    'acctg_remarks',
    'remarks',
    'structure',
    'service_engr',
    'qa_rep',
    'special_se',
    'pour_type',
    'sched_date',
    'sched_time',
    'batch_vol',
    'book_psi',
    'book_msa',
    'book_cd',
    'book_sp',
    'f_code1',
    'f_code2',
    'f_code3',
    'batching_plant',
    'design',
    'coor_status',
    'smd_status',
    'design_status',
    'manager_status',
    'archive_status',
    'sched_status',
    'modified_date',
    'modified_time',
)


def _group_schedules_by_plant(schedules):
    """Group schedules by batching plant and total their batch volumes."""
    groups = {}
    for schedule in schedules:
        plant = schedule['batching_plant'] or 'Unassigned'
        group = groups.setdefault(
            plant,
            {'plant': plant, 'schedules': [], 'total_volume': Decimal('0')},
        )
        group['schedules'].append(schedule)
        group['total_volume'] += schedule['batch_vol'] or Decimal('0')
    return list(groups.values())


EDIT_SCHEDULE_FIELDS = (
    'o202_id',
    'priority_no',
    'proj_code',
    'proj_name',
    'cust_name',
    'contract_no',
    'po_no',
    'pour_type',
    'structure',
    'sched_date',
    'sched_time',
    'batch_vol',
    'batching_plant',
    'coor_status',
    'acctg_remarks',
    'qa_rep',
    'qc_remarks',
    'smd_status',
    'manager_status',
    'design_status',
    'book_psi',
    'book_msa',
    'book_cd',
    'book_sp',
    'form_no',
    'act_vib_use',
    'act_vib_qc',
    'remarks',
    'add_pipes',
    'add_vibrator',
    'add_slumpcone',
    'add_beam',
    'add_others',
    'vibrator_no',
    'pumpcharge_no',
)

# Columns shown on the Finance approval page. Edit this tuple when the
# finance-specific column layout is finalised.
FINANCE_SCHEDULE_FIELDS = (
    'o202_id',
    'priority_no',
    'cust_name',
    'cust_code',
    'proj_name',
    'proj_code',
    'contract_no',
    'po_no',
    'sched_date',
    'sched_time',
    'pour_type',
    'structure',
    'batch_vol',
    'acctg_remarks',
    'coor_status',
    'batching_plant',
    'form_type',
    'form_no',
    'book_psi',
    'book_msa',
    'book_cd',
    'book_sp',
    'design_status',
)

APPROVAL_STEPS = (
    ('CC', 'Client Coordinator'),
    ('FIN', 'Finance'),
    ('QA', 'Quality Assurance'),
    ('SM', 'Sales Manager'),
    ('PLANT', 'Plant Manager'),
)

# Fields exposed by the editor. Order matches the UPDATE parameter order.
EDITABLE_SCHEDULE_FIELDS = (
    'pour_type',
    'structure',
    'act_vib_use',
    'act_vib_qc',
    'remarks',
    'design_status',
    'add_pipes',
    'add_vibrator',
    'add_slumpcone',
    'add_beam',
    'add_others',
    'vibrator_no',
    'pumpcharge_no',
)

EDITABLE_FIELD_LABELS = {
    'pour_type': 'Pouring',
    'structure': 'Structure',
    'act_vib_use': 'Vibrator',
    'act_vib_qc': 'Sampler',
    'remarks': 'Remarks',
    'design_status': 'Design Status',
    'add_pipes': 'Pipes',
    'add_vibrator': 'Vibrator (additional)',
    'add_slumpcone': 'Slump Cone',
    'add_beam': 'Beam Molds',
    'add_others': 'Other remarks',
    'vibrator_no': 'Vibrator No.',
    'pumpcharge_no': 'Pump Charge No.',
}

EDITABLE_FIELD_LIMITS = {
    'pour_type': 25,
    'structure': 250,
    'act_vib_use': 3,
    'act_vib_qc': 5,
    'remarks': 150,
    'add_pipes': 100,
    'add_vibrator': 20,
    'add_slumpcone': 5,
    'add_beam': 5,
    'add_others': 100,
}

DESIGN_STATUS_CHOICES = (
    'Okay',
    'Cancelled',
    'Insert',
    'Re-Sched',
    'Pending',
    'For Confirmation',
)
NUMBER_FIELDS = ('vibrator_no', 'pumpcharge_no')
MAX_NUMBER = 999999


def _schedule_editor_data(schedule):
    """Serialise one row's editable values for the shared editor dialog."""
    data = {
        field: '' if schedule[field] is None else str(schedule[field])
        for field in EDITABLE_SCHEDULE_FIELDS
    }
    data['cust_name'] = schedule['cust_name'] or ''
    data['proj_name'] = schedule['proj_name'] or ''
    return json.dumps(data)


def _clean_schedule_edit(post):
    """Validate an editor submission and return (values, errors)."""
    values = {}
    errors = []

    for field, max_length in EDITABLE_FIELD_LIMITS.items():
        value = post.get(field, '').strip()
        if len(value) > max_length:
            errors.append(
                f'{EDITABLE_FIELD_LABELS[field]} must be {max_length} characters or fewer.'
            )
        values[field] = value or None

    design_status = post.get('design_status', '').strip()
    if design_status and design_status not in DESIGN_STATUS_CHOICES:
        errors.append('Design Status is invalid.')
    values['design_status'] = design_status or None

    for field in NUMBER_FIELDS:
        raw_number = post.get(field, '').strip()
        if not raw_number:
            errors.append(f'{EDITABLE_FIELD_LABELS[field]} is required.')
            continue
        try:
            number = int(raw_number)
        except ValueError:
            errors.append(f'{EDITABLE_FIELD_LABELS[field]} must be a whole number.')
            continue
        if not 0 <= number <= MAX_NUMBER:
            errors.append(f'{EDITABLE_FIELD_LABELS[field]} is out of range.')
            continue
        values[field] = number

    return values, errors


def _has_value(value):
    """Return True when a legacy text field holds a real value."""
    return value is not None and str(value).strip().lower() not in ('', 'none')


def _is_approved(value):
    """Return True when a legacy status field reads as approved."""
    return _has_value(value) and str(value).strip().lower() == 'approved'


def _design_status_class(value):
    """Return the row colour class for a legacy design status."""
    status = str(value or '').strip().lower()
    if status == 'okay':
        return 'row-design-okay'
    if status == 'insert':
        return 'row-design-insert'
    return ''


def _approval_steps(schedule):
    """Describe the five approval steps for one schedule row."""
    qa_raw = f"{schedule['qa_rep'] or '—'} / {schedule['qc_remarks'] or '—'}"
    states = (
        _is_approved(schedule['coor_status']),
        _has_value(schedule['acctg_remarks'])
        and str(schedule['acctg_remarks']).strip().upper() == 'APPROVED',
        _has_value(schedule['qa_rep']) and _has_value(schedule['qc_remarks']),
        _is_approved(schedule['smd_status']),
        _is_approved(schedule['manager_status']),
    )
    raw_values = (
        schedule['coor_status'],
        schedule['acctg_remarks'],
        qa_raw,
        schedule['smd_status'],
        schedule['manager_status'],
    )
    return [
        {
            'code': code,
            'label': label,
            'approved': approved,
            'raw': raw if _has_value(raw) else '—',
        }
        for (code, label), approved, raw in zip(APPROVAL_STEPS, states, raw_values)
    ]


class ApprovedSchedulesView(LoginRequiredMixin, TemplateView):
    """Read-only list of schedules modified on the selected date."""

    template_name = 'workspace/approved_schedules.html'

    def get_selected_date(self):
        raw_date = self.request.GET.get('date', '').strip()
        if raw_date:
            try:
                return date.fromisoformat(raw_date)
            except ValueError:
                pass
        return timezone.localdate()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        selected_date = self.get_selected_date()
        database = _safe_identifier(settings.LEGACY_SCHEDULE_DB)
        table = _safe_identifier(settings.LEGACY_SCHEDULE_TABLE)
        columns = ', '.join(f'`{field}`' for field in SCHEDULE_FIELDS)
        query = (
            f'SELECT {columns} FROM `{database}`.`{table}`'
            ' WHERE `modified_date` = %s'
            " AND `acctg_remarks` = 'APPROVED'"
            " AND `coor_status` = 'Approved'"
            " AND `smd_status` = 'Approved'"
            " AND `manager_status` = 'Approved'"
            ' AND `qa_rep` IS NOT NULL'
            ' AND `qc_remarks` IS NOT NULL'
            ' ORDER BY `sched_time`, `o202_id`'
        )

        with connection.cursor() as cursor:
            cursor.execute(query, [selected_date])
            field_names = [column[0] for column in cursor.description]
            schedules = [dict(zip(field_names, row)) for row in cursor.fetchall()]

        for schedule in schedules:
            schedule['batching_plant'] = schedule['batching_plant'] or 'Unassigned'
        schedules.sort(
            key=lambda row: (
                row['batching_plant'],
                row['priority_no'] if row['priority_no'] is not None else 9999,
                row['sched_time'] or '',
                row['o202_id'],
            )
        )

        pour_totals = {}
        for schedule in schedules:
            pour_type = schedule['pour_type'] or 'Unassigned'
            volume = schedule['batch_vol'] or Decimal('0')
            pour_totals[pour_type] = pour_totals.get(pour_type, Decimal('0')) + volume

        context.update({
            'selected_date': selected_date,
            'schedules': schedules,
            'plant_groups': _group_schedules_by_plant(schedules),
            'schedule_count': len(schedules),
            'pour_totals': [
                {'pour_type': name, 'total_volume': total}
                for name, total in sorted(pour_totals.items())
            ],
            'overall_total': sum(pour_totals.values(), Decimal('0')),
        })
        return context


class EditPouringSchedulesView(LoginRequiredMixin, TemplateView):
    """Read-only list of schedules modified on the selected date.

    Finance users see the finance review layout on the same URL instead of
    the Client Coordinator editing layout.
    """

    template_name = 'workspace/edit_pouring_schedules.html'

    def get_template_names(self):
        if self._is_finance_user():
            return ['workspace/finance_schedules.html']
        return [self.template_name]

    def _is_finance_user(self):
        """Return True only when the user's assigned role is Finance."""
        try:
            return self.request.user.profile.role == UserProfile.Role.FINANCE
        except ObjectDoesNotExist:
            return False

    def get_selected_date(self):
        raw_date = self.request.GET.get('date', '').strip()
        if raw_date:
            try:
                return date.fromisoformat(raw_date)
            except ValueError:
                pass
        return timezone.localdate()

    def get_context_data(self, **kwargs):
        if self._is_finance_user():
            return self._get_finance_context(**kwargs)

        context = super().get_context_data(**kwargs)
        selected_date = self.get_selected_date()
        database = _safe_identifier(settings.LEGACY_SCHEDULE_DB)
        table = _safe_identifier(settings.LEGACY_SCHEDULE_TABLE)
        columns = ', '.join(f'`{field}`' for field in EDIT_SCHEDULE_FIELDS)
        query = (
            f'SELECT {columns} FROM `{database}`.`{table}`'
            ' WHERE `modified_date` = %s'
            ' ORDER BY `batching_plant`, `priority_no`, `sched_time`, `o202_id`'
        )

        with connection.cursor() as cursor:
            cursor.execute(query, [selected_date])
            field_names = [column[0] for column in cursor.description]
            schedules = [dict(zip(field_names, row)) for row in cursor.fetchall()]

        for schedule in schedules:
            schedule['batching_plant'] = schedule['batching_plant'] or 'Unassigned'

        schedules.sort(
            key=lambda row: (
                row['batching_plant'],
                row['priority_no'] if row['priority_no'] is not None else 9999,
                row['sched_time'] or '',
                row['o202_id'],
            )
        )

        for schedule in schedules:
            schedule['approvals'] = _approval_steps(schedule)
            schedule['design_row_class'] = _design_status_class(schedule['design_status'])

        pour_totals = {}
        for schedule in schedules:
            pour_type = schedule['pour_type'] or 'Unassigned'
            volume = schedule['batch_vol'] or Decimal('0')
            pour_totals[pour_type] = pour_totals.get(pour_type, Decimal('0')) + volume

        can_approve_coor = user_has_role(
            self.request.user,
            UserProfile.Role.CLIENT_COORDINATOR,
            UserProfile.Role.ADMINISTRATOR,
        )
        for schedule in schedules:
            schedule['can_approve_coor'] = (
                can_approve_coor
                and str(schedule['coor_status'] or '').strip().lower() == 'unapproved'
            )

        can_edit_schedule = user_has_role(
            self.request.user,
            UserProfile.Role.CLIENT_COORDINATOR,
            UserProfile.Role.ADMINISTRATOR,
        )
        for schedule in schedules:
            schedule['can_edit_schedule'] = can_edit_schedule
            if can_edit_schedule:
                schedule['editor_data'] = _schedule_editor_data(schedule)

        context.update({
            'selected_date': selected_date,
            'schedules': schedules,
            'plant_groups': _group_schedules_by_plant(schedules),
            'schedule_count': len(schedules),
            'approved_count': sum(
                1
                for schedule in schedules
                if all(step['approved'] for step in schedule['approvals'])
            ),
            'pour_totals': [
                {'pour_type': name, 'total_volume': total}
                for name, total in sorted(pour_totals.items())
            ],
            'overall_total': sum(pour_totals.values(), Decimal('0')),
        })
        return context

    def _get_finance_context(self, **kwargs):
        """All schedules for the selected date with Finance review actions."""
        context = super().get_context_data(**kwargs)
        selected_date = self.get_selected_date()
        database = _safe_identifier(settings.LEGACY_SCHEDULE_DB)
        table = _safe_identifier(settings.LEGACY_SCHEDULE_TABLE)
        columns = ', '.join(f'`{field}`' for field in FINANCE_SCHEDULE_FIELDS)
        query = (
            f'SELECT {columns} FROM `{database}`.`{table}`'
            ' WHERE `modified_date` = %s'
            ' ORDER BY `sched_date`, `sched_time`, `o202_id`'
        )

        with connection.cursor() as cursor:
            cursor.execute(query, [selected_date])
            field_names = [column[0] for column in cursor.description]
            schedules = [
                dict(zip(field_names, row)) for row in cursor.fetchall()
            ]

        for schedule in schedules:
            coor_approved = (
                str(schedule['coor_status'] or '').strip().lower() == 'approved'
            )
            finance_approved = (
                str(schedule['acctg_remarks'] or '').strip().upper() == 'APPROVED'
            )
            schedule['can_approve_finance'] = (
                coor_approved and not finance_approved
            )
            if finance_approved:
                schedule['finance_status_label'] = 'Approved'
            elif coor_approved:
                schedule['finance_status_label'] = 'Pending Finance'
            else:
                schedule['finance_status_label'] = 'Pending Client Coordinator'
            schedule['design_row_class'] = _design_status_class(
                schedule['design_status']
            )

        credits = _fetch_customer_credit_lines(
            schedule.get('cust_code') for schedule in schedules
        )
        for schedule in schedules:
            credit = credits.get(schedule.get('cust_code') or '', {})
            schedule['credit_line'] = credit.get('credit_line')
            schedule['debt_line'] = credit.get('debt_line')
            schedule['pymnt_group'] = credit.get('pymnt_group')

        pour_totals = {}
        for schedule in schedules:
            pour_type = schedule['pour_type'] or 'Unassigned'
            volume = schedule['batch_vol'] or Decimal('0')
            pour_totals[pour_type] = pour_totals.get(pour_type, Decimal('0')) + volume

        context.update({
            'selected_date': selected_date,
            'schedules': schedules,
            'plant_groups': _group_schedules_by_plant(schedules),
            'schedule_count': len(schedules),
            'pour_totals': [
                {'pour_type': name, 'total_volume': total}
                for name, total in sorted(pour_totals.items())
            ],
            'overall_total': sum(pour_totals.values(), Decimal('0')),
        })
        return context

    def post(self, request, *args, **kwargs):
        redirect_url = reverse('workspace:edit_pouring_schedules')
        raw_date = request.POST.get('date', '').strip()
        if raw_date:
            try:
                redirect_url = f'{redirect_url}?date={date.fromisoformat(raw_date).isoformat()}'
            except ValueError:
                pass

        if self._is_finance_user():
            return self._save_finance_approval(request, redirect_url)

        if request.POST.get('action', '').strip() == 'edit':
            return self._save_schedule_edit(request, redirect_url)

        if not user_has_role(
            request.user,
            UserProfile.Role.CLIENT_COORDINATOR,
            UserProfile.Role.ADMINISTRATOR,
        ):
            messages.error(
                request,
                'Only the Client Coordinator can approve schedules.',
            )
            return redirect(redirect_url)

        raw_id = request.POST.get('o202_id', '').strip()
        if not raw_id.isdigit():
            messages.error(request, 'Invalid schedule.')
            return redirect(redirect_url)

        database = _safe_identifier(settings.LEGACY_SCHEDULE_DB)
        table = _safe_identifier(settings.LEGACY_SCHEDULE_TABLE)
        query = (
            f'UPDATE `{database}`.`{table}`'
            " SET `coor_status` = 'Approved', `coor_approved_date` = %s"
            " WHERE `o202_id` = %s AND `coor_status` = 'Unapproved'"
        )

        schedule_id = int(raw_id)
        approved_at = datetime.now()

        with connection.cursor() as cursor:
            cursor.execute(
                f'SELECT `coor_status`, `coor_approved_date`'
                f' FROM `{database}`.`{table}` WHERE `o202_id` = %s',
                [schedule_id],
            )
            before_row = cursor.fetchone()

            cursor.execute(query, [approved_at, schedule_id])
            updated = cursor.rowcount

            if updated and before_row is not None:
                changes = _changed_columns(
                    {
                        'coor_status': before_row[0],
                        'coor_approved_date': before_row[1],
                    },
                    {
                        'coor_status': 'Approved',
                        'coor_approved_date': approved_at,
                    },
                )
                if changes:
                    _log_schedule_activity(
                        cursor,
                        user_id=request.user.pk,
                        timestamp=approved_at,
                        log_data=changes,
                        record_id=schedule_id,
                    )

        if updated:
            messages.success(request, 'Schedule approved by the Client Coordinator.')
        else:
            messages.info(request, 'Schedule was already approved or no longer exists.')

        return redirect(redirect_url)

    def _save_finance_approval(self, request, redirect_url):
        """Approve the Finance step for one schedule row."""
        raw_id = request.POST.get('o202_id', '').strip()
        if not raw_id.isdigit():
            messages.error(request, 'Invalid schedule.')
            return redirect(redirect_url)

        schedule_id = int(raw_id)
        approved_at = datetime.now()
        database = _safe_identifier(settings.LEGACY_SCHEDULE_DB)
        table = _safe_identifier(settings.LEGACY_SCHEDULE_TABLE)
        query = (
            f'UPDATE `{database}`.`{table}`'
            " SET `acctg_remarks` = 'APPROVED'"
            " WHERE `o202_id` = %s AND `coor_status` = 'Approved'"
            " AND (`acctg_remarks` IS NULL OR UPPER(`acctg_remarks`) <> 'APPROVED')"
        )

        with connection.cursor() as cursor:
            cursor.execute(
                f'SELECT `acctg_remarks`'
                f' FROM `{database}`.`{table}` WHERE `o202_id` = %s',
                [schedule_id],
            )
            before_row = cursor.fetchone()

            cursor.execute(query, [schedule_id])
            updated = cursor.rowcount

            if updated and before_row is not None:
                changes = _changed_columns(
                    {'acctg_remarks': before_row[0]},
                    {'acctg_remarks': 'APPROVED'},
                )
                if changes:
                    _log_schedule_activity(
                        cursor,
                        user_id=request.user.pk,
                        timestamp=approved_at,
                        log_data=changes,
                        record_id=schedule_id,
                        module='finance_schedule',
                    )

        if updated:
            messages.success(request, 'Schedule approved by Finance.')
        else:
            messages.info(
                request,
                'Schedule is no longer awaiting Finance approval.',
            )
        return redirect(redirect_url)

    def _save_schedule_edit(self, request, redirect_url):
        """Persist inline editor changes for one schedule row."""
        if not user_has_role(
            request.user,
            UserProfile.Role.CLIENT_COORDINATOR,
            UserProfile.Role.ADMINISTRATOR,
        ):
            messages.error(
                request,
                'Only the Client Coordinator can edit schedules.',
            )
            return redirect(redirect_url)

        raw_id = request.POST.get('o202_id', '').strip()
        if not raw_id.isdigit():
            messages.error(request, 'Invalid schedule.')
            return redirect(redirect_url)

        values, errors = _clean_schedule_edit(request.POST)
        if errors:
            for error in errors:
                messages.error(request, error)
            separator = '&' if '?' in redirect_url else '?'
            return redirect(f'{redirect_url}{separator}edit={raw_id}')

        database = _safe_identifier(settings.LEGACY_SCHEDULE_DB)
        table = _safe_identifier(settings.LEGACY_SCHEDULE_TABLE)
        assignments = ', '.join(
            f'`{field}` = %s' for field in EDITABLE_SCHEDULE_FIELDS
        )
        query = (
            f'UPDATE `{database}`.`{table}`'
            f' SET {assignments}'
            ' WHERE `o202_id` = %s'
        )
        params = [values[field] for field in EDITABLE_SCHEDULE_FIELDS]
        params.append(int(raw_id))

        with connection.cursor() as cursor:
            cursor.execute(query, params)
            updated = cursor.rowcount

        if updated:
            messages.success(request, 'Schedule updated.')
        else:
            messages.info(request, 'Schedule no longer exists.')

        return redirect(redirect_url)


class TaskListView(OwnerQuerysetMixin, ListView):
    """Filterable list of tasks owned by the current user."""

    model = TaskItem
    template_name = 'workspace/task_list.html'
    context_object_name = 'tasks'
    paginate_by = 15

    def get_queryset(self):
        queryset = super().get_queryset().select_related('project')
        query = self.request.GET.get('q', '').strip()
        status = self.request.GET.get('status', '').strip()
        priority = self.request.GET.get('priority', '').strip()
        project_id = self.request.GET.get('project', '').strip()

        if query:
            queryset = queryset.filter(
                Q(title__icontains=query) | Q(description__icontains=query)
            )
        if status in TaskItem.Status.values:
            queryset = queryset.filter(status=status)
        if priority in TaskItem.Priority.values:
            queryset = queryset.filter(priority=priority)
        if project_id.isdigit():
            queryset = queryset.filter(project_id=int(project_id))
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['status_choices'] = TaskItem.Status.choices
        context['priority_choices'] = TaskItem.Priority.choices
        context['projects'] = Project.objects.filter(owner=self.request.user)
        context['filters'] = {
            'q': self.request.GET.get('q', '').strip(),
            'status': self.request.GET.get('status', '').strip(),
            'priority': self.request.GET.get('priority', '').strip(),
            'project': self.request.GET.get('project', '').strip(),
        }
        return context


class TaskDetailView(OwnerQuerysetMixin, DetailView):
    """Detailed view of a single user-owned task."""

    model = TaskItem
    template_name = 'workspace/task_detail.html'
    context_object_name = 'task'

    def get_queryset(self):
        return super().get_queryset().select_related('project')


class TaskCreateView(LoginRequiredMixin, CreateView):
    """Create a new task owned by the current user."""

    model = TaskItem
    form_class = TaskItemForm
    template_name = 'workspace/task_form.html'

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def form_valid(self, form):
        form.instance.owner = self.request.user
        messages.success(self.request, 'Task created.')
        return super().form_valid(form)


class TaskUpdateView(OwnerQuerysetMixin, UpdateView):
    """Update an existing task owned by the current user."""

    model = TaskItem
    form_class = TaskItemForm
    template_name = 'workspace/task_form.html'

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def form_valid(self, form):
        messages.success(self.request, 'Task updated.')
        return super().form_valid(form)


class TaskDeleteView(OwnerQuerysetMixin, DeleteView):
    """Delete a task owned by the current user."""

    model = TaskItem
    template_name = 'workspace/task_confirm_delete.html'
    context_object_name = 'task'
    success_url = reverse_lazy('workspace:task_list')

    def form_valid(self, form):
        messages.success(self.request, 'Task deleted.')
        return super().form_valid(form)


class TaskToggleStatusView(LoginRequiredMixin, View):
    """Cycle a task's status between To Do, In Progress, and Done."""

    NEXT_STATUS = {
        TaskItem.Status.TODO: TaskItem.Status.IN_PROGRESS,
        TaskItem.Status.IN_PROGRESS: TaskItem.Status.DONE,
        TaskItem.Status.DONE: TaskItem.Status.TODO,
    }

    def post(self, request, pk):
        task = get_object_or_404(TaskItem, pk=pk, owner=request.user)
        task.status = self.NEXT_STATUS.get(task.status, TaskItem.Status.TODO)
        task.save(update_fields=['status', 'updated_at'])
        messages.info(request, f'"{task.title}" moved to {task.get_status_display()}.')
        next_url = request.POST.get('next', '')
        if not next_url or not url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            next_url = reverse_lazy('workspace:task_list')
        return redirect(next_url)


class ProjectListView(OwnerQuerysetMixin, ListView):
    """List projects owned by the current user with task counts."""

    model = Project
    template_name = 'workspace/project_list.html'
    context_object_name = 'projects'

    def get_queryset(self):
        return super().get_queryset().annotate(task_count=Count('tasks'))


class ProjectCreateView(LoginRequiredMixin, CreateView):
    """Create a new project owned by the current user."""

    model = Project
    form_class = ProjectForm
    template_name = 'workspace/project_form.html'

    def form_valid(self, form):
        form.instance.owner = self.request.user
        messages.success(self.request, 'Project created.')
        return super().form_valid(form)


class ProjectUpdateView(OwnerQuerysetMixin, UpdateView):
    """Update a project owned by the current user."""

    model = Project
    form_class = ProjectForm
    template_name = 'workspace/project_form.html'

    def form_valid(self, form):
        messages.success(self.request, 'Project updated.')
        return super().form_valid(form)


class ProjectDeleteView(OwnerQuerysetMixin, DeleteView):
    """Delete a project owned by the current user."""

    model = Project
    template_name = 'workspace/project_confirm_delete.html'
    context_object_name = 'project'
    success_url = reverse_lazy('workspace:project_list')

    def form_valid(self, form):
        messages.success(self.request, 'Project deleted.')
        return super().form_valid(form)
