from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from .models import UserProfile, assign_user_role


class AdminUserEditForm(forms.ModelForm):
    """Administrator form for editing another user's account details and role."""

    email = forms.EmailField(required=True)
    role = forms.ChoiceField(choices=UserProfile.Role.choices, required=True)
    password1 = forms.CharField(
        label='New password',
        required=False,
        widget=forms.PasswordInput,
        help_text='Leave blank to keep the current password.',
    )
    password2 = forms.CharField(
        label='Confirm new password',
        required=False,
        widget=forms.PasswordInput,
    )

    class Meta:
        model = User
        fields = ('username', 'email', 'first_name', 'last_name', 'is_active')

    def __init__(self, *args, actor=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.actor = actor
        self.password_changed = False

        try:
            self.fields['role'].initial = self.instance.profile.role
        except UserProfile.DoesNotExist:
            self.fields['role'].initial = UserProfile.Role.SALES_EXECUTIVE

        # Prevent administrators from locking themselves out.
        if self.actor and self.instance.pk == self.actor.pk:
            self.fields['role'].disabled = True
            self.fields['is_active'].disabled = True

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get('password1')
        password2 = cleaned_data.get('password2')

        if password1 or password2:
            if password1 != password2:
                self.add_error('password2', 'The two password fields did not match.')
            elif password1:
                try:
                    validate_password(password1, self.instance)
                except ValidationError as error:
                    self.add_error('password1', error)

        return cleaned_data

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            password = self.cleaned_data.get('password1')
            if password:
                user.set_password(password)
                user.save(update_fields=['password'])
                self.password_changed = True
            assign_user_role(user, self.cleaned_data['role'])
        return user


class SignUpForm(UserCreationForm):
    """Registration form capturing email, optional names, and user role."""

    email = forms.EmailField(required=True)
    first_name = forms.CharField(max_length=150, required=False)
    last_name = forms.CharField(max_length=150, required=False)
    role = forms.ChoiceField(choices=UserProfile.Role.choices, required=True)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ('username', 'email', 'first_name', 'last_name')

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            assign_user_role(user, self.cleaned_data['role'])
        return user
