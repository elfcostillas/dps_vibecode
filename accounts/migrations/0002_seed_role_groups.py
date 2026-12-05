from django.db import migrations

ROLE_GROUP_NAMES = (
    'Sales Executive',
    'Finance',
    'Quality Assurance',
    'Plant Engineer',
    'Sales Manager',
    'Client Coordinator',
)


def seed_role_groups(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    for name in ROLE_GROUP_NAMES:
        Group.objects.get_or_create(name=name)


def remove_role_groups(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    Group.objects.filter(name__in=ROLE_GROUP_NAMES).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0001_initial'),
        ('auth', '0012_alter_user_first_name_max_length'),
    ]

    operations = [
        migrations.RunPython(seed_role_groups, reverse_code=remove_role_groups),
    ]
