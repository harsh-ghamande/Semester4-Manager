import os

from django import forms
from django.core.exceptions import ValidationError

from .models import (
    Achievement,
    Assignment,
    Examination,
    NoteDocument,
    Project,
    ProjectTask,
    Subject,
    Task,
)
from apps.dashboard.models import ApplicationSettings


class StyledModelForm(forms.ModelForm):
    """Keeps the forms consistent without hiding Django's validation."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'


class SubjectForm(StyledModelForm):
    class Meta:
        model = Subject
        fields = ['name', 'credits', 'faculty_name']
        widgets = {'name': forms.TextInput(attrs={'placeholder': 'e.g. Data Structures'}), 'faculty_name': forms.TextInput(attrs={'placeholder': 'e.g. Dr. Sharma'})}


class TaskForm(StyledModelForm):
    class Meta:
        model = Task
        fields = ['description', 'priority', 'category']
        widgets = {'description': forms.TextInput(attrs={'placeholder': 'What do you need to do?'})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound and not self.instance.pk:
            preferences = ApplicationSettings.load()
            self.initial.setdefault('priority', preferences.default_task_priority)
            self.initial.setdefault('category', preferences.default_task_category)


class AssignmentForm(StyledModelForm):
    class Meta:
        model = Assignment
        fields = ['subject', 'description', 'deadline', 'difficulty']
        widgets = {
            'description': forms.TextInput(attrs={'placeholder': 'What needs to be submitted?'}),
            'deadline': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
        }


class NoteDocumentForm(StyledModelForm):
    class Meta:
        model = NoteDocument
        fields = ['subject', 'file']
        labels = {'file': 'PDF document'}
        widgets = {'file': forms.FileInput(attrs={'accept': '.pdf,application/pdf'})}


class NoteRenameForm(forms.Form):
    display_name = forms.CharField(
        max_length=255,
        label='Document name',
        widget=forms.TextInput(
            attrs={
                'class': 'form-control',
                'placeholder': 'Enter a document name',
                'autocomplete': 'off',
            }
        ),
    )

    def __init__(self, *args, document, **kwargs):
        self.document = document
        kwargs.setdefault('initial', {'display_name': document.display_name})
        super().__init__(*args, **kwargs)

    def clean_display_name(self):
        name = self.cleaned_data['display_name']
        extension = self.document.file_extension
        if extension:
            while name.lower().endswith(extension.lower()):
                name = name[:-len(extension)].rstrip()

        confusing_extensions = {
            '.pdf', '.doc', '.docx', '.md', '.odt', '.odp', '.ods',
            '.ppt', '.pptx', '.rtf', '.txt', '.xls', '.xlsx',
        }
        suffix = os.path.splitext(name)[1].lower()
        if suffix in confusing_extensions:
            raise ValidationError(
                f'Do not enter a file extension; {extension} is preserved automatically.'
            )
        if not name:
            raise ValidationError('Enter a document name without the file extension.')
        return name


class ExaminationForm(StyledModelForm):
    class Meta:
        model = Examination
        fields = [
            'name',
            'category',
            'subject',
            'exam_type',
            'exam_date',
            'start_time',
            'end_time',
            'total_marks',
            'passing_marks',
        ]
        widgets = {
            'exam_date': forms.DateInput(attrs={'type': 'date'}),
            'start_time': forms.TimeInput(attrs={'type': 'time'}),
            'end_time': forms.TimeInput(attrs={'type': 'time'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['subject'].required = False
        if self.instance and self.instance.pk and self.instance.completed:
            self.fields['marks_obtained'] = forms.IntegerField(
                required=False,
                min_value=0,
                widget=forms.NumberInput(attrs={'class': 'form-control'}),
            )
            self.fields['result_date'] = forms.DateField(
                required=False,
                widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            )
            self.initial['marks_obtained'] = self.instance.marks_obtained
            self.initial['result_date'] = self.instance.result_date

    def clean(self):
        cleaned_data = super().clean()
        total_marks = cleaned_data.get('total_marks')
        passing_marks = cleaned_data.get('passing_marks')
        marks_obtained = cleaned_data.get('marks_obtained')
        if total_marks is not None and total_marks < 1:
            self.add_error('total_marks', 'Total marks must be greater than zero.')
        if total_marks is not None and passing_marks is not None and passing_marks > total_marks:
            self.add_error('passing_marks', 'Passing marks cannot exceed total marks.')
        if total_marks is not None and marks_obtained is not None and marks_obtained > total_marks:
            self.add_error('marks_obtained', 'Marks obtained cannot exceed total marks.')
        return cleaned_data

    def save(self, commit=True):
        examination = super().save(commit=False)
        if 'marks_obtained' in self.fields:
            examination.marks_obtained = self.cleaned_data.get('marks_obtained')
            examination.result_date = self.cleaned_data.get('result_date')
        if commit:
            examination.save()
        return examination


class AchievementForm(StyledModelForm):
    class Meta:
        model = Achievement
        fields = ['title', 'description', 'category', 'achievement_date']
        widgets = {'achievement_date': forms.DateInput(attrs={'type': 'date'})}


class ProjectForm(StyledModelForm):
    class Meta:
        model = Project
        fields = ['name', 'description', 'difficulty', 'status', 'project_url']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. Study planner app'}),
            'description': forms.Textarea(
                attrs={'rows': 4, 'placeholder': 'What is this project about?'}
            ),
            'project_url': forms.URLInput(
                attrs={'placeholder': 'https://example.com/project'}
            ),
        }

class ProjectStatusForm(StyledModelForm):
    class Meta:
        model = Project
        fields = ['status']


class ProjectTaskForm(StyledModelForm):
    class Meta:
        model = ProjectTask
        fields = ['description']
        labels = {'description': 'Checklist item'}
        widgets = {
            'description': forms.TextInput(
                attrs={'placeholder': 'What needs to be done?'}
            )
        }
