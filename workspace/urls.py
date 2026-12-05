from django.urls import path

from . import views

app_name = 'workspace'

urlpatterns = [
    path('', views.HomeView.as_view(), name='home'),
    path('dashboard/', views.DashboardView.as_view(), name='dashboard'),
    path('approved-schedules', views.ApprovedSchedulesView.as_view(), name='approved_schedules'),
    path('approved-schedules/', views.ApprovedSchedulesView.as_view()),
    path('edit-pouring-schedules', views.EditPouringSchedulesView.as_view(), name='edit_pouring_schedules'),
    path('edit-pouring-schedules/', views.EditPouringSchedulesView.as_view()),
    path('tasks/', views.TaskListView.as_view(), name='task_list'),
    path('tasks/new/', views.TaskCreateView.as_view(), name='task_create'),
    path('tasks/<int:pk>/', views.TaskDetailView.as_view(), name='task_detail'),
    path('tasks/<int:pk>/edit/', views.TaskUpdateView.as_view(), name='task_edit'),
    path('tasks/<int:pk>/delete/', views.TaskDeleteView.as_view(), name='task_delete'),
    path('tasks/<int:pk>/toggle/', views.TaskToggleStatusView.as_view(), name='task_toggle'),
    path('projects/', views.ProjectListView.as_view(), name='project_list'),
    path('projects/new/', views.ProjectCreateView.as_view(), name='project_create'),
    path('projects/<int:pk>/edit/', views.ProjectUpdateView.as_view(), name='project_edit'),
    path('projects/<int:pk>/delete/', views.ProjectDeleteView.as_view(), name='project_delete'),
]
