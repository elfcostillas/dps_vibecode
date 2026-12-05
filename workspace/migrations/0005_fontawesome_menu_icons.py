from django.db import migrations

# PrimeIcons class names used by the legacy menu -> Font Awesome 6 Free equivalents.
ICON_MAP = {
    'pi pi-file-edit': 'fa-solid fa-file-pen',
    'pi pi-sitemap': 'fa-solid fa-sitemap',
    'pi pi-address-book': 'fa-solid fa-address-book',
    'pi pi-file': 'fa-solid fa-file',
    'pi pi-file-pdf': 'fa-solid fa-file-pdf',
    'pi pi-building-columns': 'fa-solid fa-building-columns',
    # 'fa-regular fa-truck' is a Pro-only glyph in the free regular set.
    'fa-regular fa-truck': 'fa-solid fa-truck',
}

# Sub menus that had no icon yet.
EXTRA_ICONS = {
    '/pending-schedules': 'fa-solid fa-clock',
    '/rescheduled-pourings': 'fa-solid fa-rotate',
}


def replace_primeicons_with_fontawesome(apps, schema_editor):
    MenuMain = apps.get_model('workspace', 'MenuMain')
    MenuSub = apps.get_model('workspace', 'MenuSub')

    for model in (MenuMain, MenuSub):
        for old_icon, new_icon in ICON_MAP.items():
            model.objects.filter(icon=old_icon).update(icon=new_icon)

    for href, icon in EXTRA_ICONS.items():
        MenuSub.objects.filter(href=href).update(icon=icon)


class Migration(migrations.Migration):

    dependencies = [
        ('workspace', '0004_pouring_schedules_menu'),
    ]

    operations = [
        migrations.RunPython(
            replace_primeicons_with_fontawesome,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
