from django.core.exceptions import ObjectDoesNotExist

from .models import MenuMain, MenuSub, MenuSubRole

# Sub menus every signed-in user can access, regardless of role.
ALWAYS_VISIBLE_MENU_HREFS = (
    '/edit-pouring-schedules',
    '/pending-schedules',
    '/rescheduled-pourings',
    '/approved-schedules',
)


def navigation(request):
    """Build the main/sub navigation visible to the current user's role."""
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return {'menu_navigation': []}

    always_visible_ids = set(
        MenuSub.objects.filter(
            href__in=ALWAYS_VISIBLE_MENU_HREFS,
        ).values_list('id', flat=True)
    )

    if user.is_superuser:
        allowed_sub_ids = None
    else:
        try:
            role_name = user.profile.get_role_display()
        except ObjectDoesNotExist:
            allowed_sub_ids = set()
        else:
            allowed_sub_ids = set(
                MenuSubRole.objects.filter(group__name=role_name).values_list(
                    'menu_sub_id',
                    flat=True,
                )
            )
        # The pouring schedule links stay visible for every signed-in user,
        # including users without a profile.
        allowed_sub_ids |= always_visible_ids

    menu_navigation = []
    for main_menu in MenuMain.objects.prefetch_related('subs'):
        sub_menus = list(main_menu.subs.all())
        if allowed_sub_ids is not None:
            sub_menus = [sub for sub in sub_menus if sub.pk in allowed_sub_ids]
        if sub_menus:
            menu_navigation.append({'main': main_menu, 'subs': sub_menus})

    return {'menu_navigation': menu_navigation}
