from django import forms

from .forms import StyledModelForm
from .models import CalendarEvent, Lecture, NotificationPreference, Subject


class CalendarEventForm(StyledModelForm):
    class Meta:
        model = CalendarEvent
        fields = [
            'name',
            'description',
            'category',
            'date',
            'start_time',
            'end_time',
            'all_day',
            'location',
            'link',
        ]
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. Study group'}),
            'description': forms.Textarea(
                attrs={'rows': 4, 'placeholder': 'Optional event details'}
            ),
            'date': forms.DateInput(attrs={'type': 'date'}),
            'start_time': forms.TimeInput(attrs={'type': 'time'}),
            'end_time': forms.TimeInput(attrs={'type': 'time'}),
            'all_day': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'location': forms.TextInput(attrs={'placeholder': 'Optional location'}),
            'link': forms.URLInput(attrs={'placeholder': 'https://example.com'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['all_day'].widget.attrs['class'] = 'form-check-input'

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('all_day'):
            cleaned_data['start_time'] = None
            cleaned_data['end_time'] = None
        else:
            start_time = cleaned_data.get('start_time')
            end_time = cleaned_data.get('end_time')
            if end_time and not start_time:
                self.add_error(
                    'start_time',
                    'Add a start time before setting an end time.',
                )
            elif start_time and end_time and end_time <= start_time:
                self.add_error(
                    'end_time', 'End time must be later than start time.'
                )
        return cleaned_data


class LectureForm(StyledModelForm):
    class Meta:
        model = Lecture
        fields = [
            'subject',
            'day_of_week',
            'lecture_number',
            'start_time',
            'end_time',
            'room',
        ]
        widgets = {
            'start_time': forms.TimeInput(attrs={'type': 'time'}),
            'end_time': forms.TimeInput(attrs={'type': 'time'}),
            'room': forms.TextInput(attrs={'placeholder': 'Optional room'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['subject'].queryset = Subject.objects.order_by('name')


class NotificationPreferenceForm(StyledModelForm):
    class Meta:
        model = NotificationPreference
        fields = ['enabled', 'reminder_minutes']
        labels = {
            'enabled': 'Enable browser notifications',
            'reminder_minutes': 'Remind me',
        }
        widgets = {
            'enabled': forms.CheckboxInput(
                attrs={'class': 'form-check-input'}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['enabled'].widget.attrs['class'] = 'form-check-input'
