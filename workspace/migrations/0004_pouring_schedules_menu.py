from django.db import migrations

POURING_LINKS = (
    ('Edit Pouring Schedules', '/edit-pouring-schedules'),
    ('Pending Schedules', '/pending-schedules'),
    ('Rescheduled Pourings', '/rescheduled-pourings'),
)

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


def seed_pouring_menu(apps, schema_editor):
    """Turn the schedule menu into a 'Pouring Schedules' group with sub links."""
    MenuMain = apps.get_model('workspace', 'MenuMain')
    MenuSub = apps.get_model('workspace', 'MenuSub')
    MenuSubRole = apps.get_model('workspace', 'MenuSubRole')
    Group = apps.get_model('auth', 'Group')

    main = MenuMain.objects.filter(
        description__in=('Edit Schedules', 'Pouring Schedules'),
    ).order_by('id').first()
    if main is None:
        main = MenuMain.objects.create(
            description='Pouring Schedules',
            href='#',
            icon='pi pi-file-edit',
        )
    elif main.description != 'Pouring Schedules':
        main.description = 'Pouring Schedules'
        main.save(update_fields=['description'])

    sub_menus = []
    for description, href in POURING_LINKS:
        sub_menu = MenuSub.objects.filter(href=href).order_by('id').first()
        if sub_menu is None:
            sub_menu = MenuSub.objects.create(
                main=main,
                description=description,
                href=href,
            )
        else:
            sub_menu.main = main
            sub_menu.description = description
            sub_menu.save(update_fields=['main', 'description'])
        sub_menus.append(sub_menu)

    groups = Group.objects.filter(name__in=ROLE_GROUPS)
    for group in groups:
        for sub_menu in sub_menus:
            MenuSubRole.objects.get_or_create(group=group, menu_sub=sub_menu)


class Migration(migrations.Migration):

    dependencies = [
        ('workspace', '0003_menu_sub_roles'),
    ]

    operations = [
        migrations.RunPython(seed_pouring_menu, reverse_code=migrations.RunPython.noop),
    ]
