from django.contrib.auth.views import LogoutView
from django.urls import path

from .views import (
    AdminUserEditView,
    CustomLoginView,
    ManageUserRolesView,
    SignUpView,
)

app_name = 'accounts'

urlpatterns = [
    path('login/', CustomLoginView.as_view(), name='login'),
    path('logout/', LogoutView.as_view(), name='logout'),
    path('register/', SignUpView.as_view(), name='register'),
    path('users/', ManageUserRolesView.as_view(), name='manage_user_roles'),
    path('users/<int:pk>/edit/', AdminUserEditView.as_view(), name='user_edit'),
]
