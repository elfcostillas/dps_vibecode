from django.db import migrations

ROLE_GROUPS = (
    'Administrator',
    'Sales Executive',
    'Sales Manager',
    'Client Coordinator',
    'Finance',
    'Quality Assurance',
    'Plant Engineer',
    'Guests',
)


def add_approved_schedules(apps, schema_editor):
    MenuMain = apps.get_model('workspace', 'MenuMain')
    MenuSub = apps.get_model('workspace', 'MenuSub')
    MenuSubRole = apps.get_model('workspace', 'MenuSubRole')
    Group = apps.get_model('auth', 'Group')

    main = MenuMain.objects.filter(description='Pouring Schedules').order_by('id').first()
    if main is None:
        return

    sub_menu = MenuSub.objects.filter(href='/approved-schedules').order_by('id').first()
    if sub_menu is None:
        sub_menu = MenuSub.objects.create(
            main=main,
            description='Approved Schedules',
            href='/approved-schedules',
            icon='fa-solid fa-circle-check',
        )
    else:
        sub_menu.main = main
        sub_menu.description = 'Approved Schedules'
        sub_menu.icon = 'fa-solid fa-circle-check'
        sub_menu.save(update_fields=['main', 'description', 'icon'])

    groups = Group.objects.filter(name__in=ROLE_GROUPS)
    for group in groups:
        MenuSubRole.objects.get_or_create(group=group, menu_sub=sub_menu)


class Migration(migrations.Migration):

    dependencies = [
        ('workspace', '0005_fontawesome_menu_icons'),
    ]

    operations = [
        migrations.RunPython(
            add_approved_schedules,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
