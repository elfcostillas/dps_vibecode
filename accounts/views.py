from django.contrib import messages
from django.contrib.auth import get_user_model, login, update_session_auth_hash
from django.contrib.auth.views import LoginView
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.views.generic import CreateView, ListView, UpdateView

from .forms import AdminUserEditForm, SignUpForm
from .mixins import RoleRequiredMixin
from .models import UserProfile, assign_user_role

User = get_user_model()


class AuthVueContextMixin:
    """Provide plain JSON-serializable initial values and errors for Vue auth forms."""

    initial_fields = ()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        form = context.get('form')
        initial_data = {}
        server_errors = {}

        if form is not None:
            for field_name in self.initial_fields:
                if field_name in form.fields:
                    initial_data[field_name] = form[field_name].value() or ''
            server_errors = {
                field: [str(err) for err in errors]
                for field, errors in form.errors.items()
            }

        context['auth_initial_data'] = initial_data
        context['auth_server_errors'] = server_errors
        return context


class CustomLoginView(AuthVueContextMixin, LoginView):
    """Login view that redirects already-authenticated users to the dashboard."""

    template_name = 'accounts/login.html'
    redirect_authenticated_user = True
    initial_fields = ('username',)


class SignUpView(AuthVueContextMixin, CreateView):
    """Register a new user account and sign them in immediately."""

    form_class = SignUpForm
    template_name = 'accounts/register.html'
    success_url = reverse_lazy('workspace:dashboard')
    initial_fields = ('username', 'email', 'first_name', 'last_name', 'role')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['auth_role_choices'] = [
            {'value': value, 'label': label}
            for value, label in UserProfile.Role.choices
        ]
        return context

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect('workspace:dashboard')
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        response = super().form_valid(form)
        login(self.request, self.object)
        messages.success(self.request, f'Welcome to DPS, {self.object.username}!')
        return response


class ManageUserRolesView(RoleRequiredMixin, ListView):
    """Administrator page for viewing users and changing their assigned roles."""

    model = User
    template_name = 'accounts/manage_user_roles.html'
    context_object_name = 'managed_users'
    paginate_by = 25
    allowed_roles = (UserProfile.Role.ADMINISTRATOR,)

    def get_queryset(self):
        return User.objects.select_related('profile').order_by('username')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['role_choices'] = UserProfile.Role.choices
        return context

    def post(self, request, *args, **kwargs):
        redirect_url = reverse('accounts:manage_user_roles')
        user_id = request.POST.get('user_id', '').strip()
        role = request.POST.get('role', '').strip()

        if not user_id.isdigit():
            messages.error(request, 'Please choose a valid user.')
            return redirect(redirect_url)

        target_user = get_object_or_404(User, pk=int(user_id))

        if target_user.pk == request.user.pk:
            messages.error(request, 'You cannot change your own role.')
        elif target_user.is_superuser and not request.user.is_superuser:
            messages.error(request, 'Only a superuser can change a superuser role.')
        elif role not in UserProfile.Role.values:
            messages.error(request, 'Please choose a valid role.')
        else:
            assign_user_role(target_user, role)
            messages.success(
                request,
                f'{target_user.username} is now {target_user.profile.get_role_display()}.',
            )

        return redirect(redirect_url)


class AdminUserEditView(RoleRequiredMixin, UpdateView):
    """Administrator form for editing another user's account details and role."""

    model = User
    form_class = AdminUserEditForm
    template_name = 'accounts/edit_user.html'
    context_object_name = 'managed_user'
    allowed_roles = (UserProfile.Role.ADMINISTRATOR,)

    def get_object(self, queryset=None):
        target_user = super().get_object(queryset)
        if target_user.is_superuser and not self.request.user.is_superuser:
            raise PermissionDenied('Only a superuser can edit a superuser account.')
        return target_user

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['actor'] = self.request.user
        return kwargs

    def get_success_url(self):
        return reverse('accounts:manage_user_roles')

    def form_valid(self, form):
        response = super().form_valid(form)
        if form.password_changed and form.instance.pk == self.request.user.pk:
            update_session_auth_hash(self.request, form.instance)
        messages.success(
            self.request,
            f'Account for {form.instance.username} updated.',
        )
        return response
