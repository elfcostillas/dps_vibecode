from django import forms

from .models import Project, TaskItem


class ProjectForm(forms.ModelForm):
    """Form for creating and updating user projects."""

    class Meta:
        model = Project
        fields = ('name', 'description')
        widgets = {
            'description': forms.Textarea(attrs={'rows': 4}),
        }


class TaskItemForm(forms.ModelForm):
    """Form for creating and updating tasks scoped to the owner's projects."""

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields['project'].queryset = Project.objects.filter(owner=user)

    class Meta:
        model = TaskItem
        fields = ('title', 'project', 'status', 'priority', 'due_date', 'description')
        widgets = {
            'due_date': forms.DateInput(attrs={'type': 'date'}),
            'description': forms.Textarea(attrs={'rows': 4}),
        }
