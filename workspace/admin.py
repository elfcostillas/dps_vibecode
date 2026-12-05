from django.contrib import admin

from .models import MenuMain, MenuSub, MenuSubRole, Project, TaskItem


@admin.register(MenuMain)
class MenuMainAdmin(admin.ModelAdmin):
    list_display = ('description', 'href', 'icon', 'is_active')
    search_fields = ('description', 'href')


@admin.register(MenuSub)
class MenuSubAdmin(admin.ModelAdmin):
    list_display = ('description', 'main', 'href', 'icon')
    list_filter = ('main',)
    search_fields = ('description', 'href')


@admin.register(MenuSubRole)
class MenuSubRoleAdmin(admin.ModelAdmin):
    list_display = ('group', 'menu_sub')
    list_filter = ('group',)
    search_fields = ('group__name', 'menu_sub__description')


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ('name', 'owner', 'created_at', 'updated_at')
    search_fields = ('name', 'description', 'owner__username')
    list_filter = ('created_at',)


@admin.register(TaskItem)
class TaskItemAdmin(admin.ModelAdmin):
    list_display = ('title', 'owner', 'project', 'status', 'priority', 'due_date', 'updated_at')
    list_filter = ('status', 'priority', 'due_date')
    search_fields = ('title', 'description', 'owner__username', 'project__name')
