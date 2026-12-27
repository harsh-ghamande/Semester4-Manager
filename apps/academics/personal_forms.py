from django import forms

from .forms import StyledModelForm
from .models import (
    GoalChecklistItem,
    Interest,
    LearningActivity,
    PersonalActivity,
    PersonalGoal,
    Skill,
)


class PersonalGoalForm(StyledModelForm):
    class Meta:
        model = PersonalGoal
        fields = ['name', 'description', 'category', 'target_date', 'status']
        labels = {'name': 'Goal name'}
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'What do you want to achieve?'}),
            'description': forms.Textarea(attrs={'rows': 4}),
            'target_date': forms.DateInput(attrs={'type': 'date'}),
        }


class GoalChecklistForm(StyledModelForm):
    class Meta:
        model = GoalChecklistItem
        fields = ['description']
        labels = {'description': 'Checklist item'}
        widgets = {
            'description': forms.TextInput(attrs={'placeholder': 'Add a goal step'}),
        }


class SkillForm(StyledModelForm):
    class Meta:
        model = Skill
        fields = [
            'name',
            'category',
            'current_proficiency',
            'target_proficiency',
            'notes',
            'status',
        ]
        labels = {
            'name': 'Skill name',
            'category': 'Category',
            'current_proficiency': 'Current proficiency',
            'target_proficiency': 'Target proficiency',
        }
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. Spanish'}),
            'category': forms.TextInput(attrs={'placeholder': 'e.g. Language'}),
            'notes': forms.Textarea(attrs={'rows': 4}),
        }


class LearningActivityForm(StyledModelForm):
    class Meta:
        model = LearningActivity
        fields = [
            'title',
            'category',
            'platform',
            'start_date',
            'target_completion_date',
            'status',
            'external_link',
        ]
        labels = {
            'title': 'Learning title',
            'platform': 'Platform or source',
            'external_link': 'External link',
        }
        widgets = {
            'title': forms.TextInput(attrs={'placeholder': 'e.g. Photography course'}),
            'category': forms.TextInput(attrs={'placeholder': 'e.g. Photography'}),
            'start_date': forms.DateInput(attrs={'type': 'date'}),
            'target_completion_date': forms.DateInput(attrs={'type': 'date'}),
            'external_link': forms.URLInput(attrs={'placeholder': 'https://example.com'}),
        }


class InterestForm(StyledModelForm):
    class Meta:
        model = Interest
        fields = ['name', 'category', 'description', 'notes', 'link']
        labels = {'name': 'Interest name', 'link': 'Optional link'}
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. 3D modelling'}),
            'category': forms.TextInput(attrs={'placeholder': 'e.g. Creative'}),
            'description': forms.Textarea(attrs={'rows': 3}),
            'notes': forms.Textarea(attrs={'rows': 3}),
            'link': forms.URLInput(attrs={'placeholder': 'https://example.com'}),
        }


class PersonalActivityForm(StyledModelForm):
    class Meta:
        model = PersonalActivity
        fields = ['name', 'category', 'date', 'description', 'role', 'related_link']
        labels = {
            'name': 'Activity name',
            'role': 'Role or participation details',
            'related_link': 'Related link',
        }
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. Volunteering workshop'}),
            'category': forms.TextInput(attrs={'placeholder': 'e.g. Volunteering'}),
            'date': forms.DateInput(attrs={'type': 'date'}),
            'description': forms.Textarea(attrs={'rows': 3}),
            'related_link': forms.URLInput(attrs={'placeholder': 'https://example.com'}),
        }
