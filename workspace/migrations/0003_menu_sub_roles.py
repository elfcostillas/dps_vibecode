from django.db import migrations, models


ROLE_MENU_ACCESS = {
    'Administrator': None,
    'Sales Executive': None,
    'Sales Manager': None,
    'Client Coordinator': None,
    'Finance': ('Pouring Schedules',),
    'Quality Assurance': ('Pouring Schedules',),
    'Plant Engineer': ('Pouring Schedules',),
    'Guests': ('Pouring Schedules',),
}


def seed_role_menu_access(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    MenuSub = apps.get_model('workspace', 'MenuSub')
    MenuSubRole = apps.get_model('workspace', 'MenuSubRole')

    sub_menus = list(MenuSub.objects.all())
    if not sub_menus:
        return

    by_description = {sub.description: sub for sub in sub_menus}
    for group_name, descriptions in ROLE_MENU_ACCESS.items():
        group, _ = Group.objects.get_or_create(name=group_name)
        allowed = (
            sub_menus
            if descriptions is None
            else [by_description[name] for name in descriptions if name in by_description]
        )
        for sub_menu in allowed:
            MenuSubRole.objects.get_or_create(group=group, menu_sub=sub_menu)


def remove_role_menu_access(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    MenuSubRole = apps.get_model('workspace', 'MenuSubRole')
    groups = Group.objects.filter(name__in=ROLE_MENU_ACCESS)
    MenuSubRole.objects.filter(group__in=groups).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('workspace', '0002_menu_tables'),
        ('accounts', '0003_alter_userprofile_role'),
        ('auth', '0012_alter_user_first_name_max_length'),
    ]

    operations = [
        migrations.CreateModel(
            name='MenuSubRole',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('group', models.ForeignKey(on_delete=models.CASCADE, related_name='menu_sub_roles', to='auth.group')),
                ('menu_sub', models.ForeignKey(on_delete=models.CASCADE, related_name='role_links', to='workspace.menusub')),
            ],
            options={
                'verbose_name': 'Menu role access',
                'verbose_name_plural': 'Menu role access',
                'db_table': 'menu_sub_roles',
                'ordering': ['group__name', 'menu_sub__id'],
            },
        ),
        migrations.AddConstraint(
            model_name='menusubrole',
            constraint=models.UniqueConstraint(fields=('group', 'menu_sub'), name='unique_menu_sub_role'),
        ),
        migrations.RunPython(seed_role_menu_access, reverse_code=remove_role_menu_access),
    ]
