from django import forms
from django.core.exceptions import ValidationError

from .backups import MAX_BACKUP_UPLOAD_SIZE
from .models import ApplicationSettings


class ApplicationSettingsForm(forms.ModelForm):
    class Meta:
        model = ApplicationSettings
        fields = [
            'full_name',
            'profile_picture',
            'email',
            'bio',
            'theme',
            'interface_density',
            'university_name',
            'course_name',
            'current_semester',
            'academic_year',
            'semester_start_date',
            'semester_end_date',
            'date_format',
            'time_format',
            'first_day_of_week',
            'default_task_priority',
            'default_task_category',
        ]
        widgets = {
            'full_name': forms.TextInput(attrs={'autocomplete': 'name'}),
            'profile_picture': forms.FileInput(
                attrs={'accept': '.jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp'}
            ),
            'email': forms.EmailInput(attrs={'autocomplete': 'email'}),
            'bio': forms.Textarea(attrs={'rows': 3}),
            'semester_start_date': forms.DateInput(attrs={'type': 'date'}),
            'semester_end_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'
        self.fields['profile_picture'].help_text = (
            'JPG, PNG, or WebP image; 5 MB maximum.'
        )


class BackupImportForm(forms.Form):
    backup_file = forms.FileField(
        label='Backup archive',
        widget=forms.FileInput(attrs={'accept': '.zip,application/zip'}),
    )
    confirm_replace = forms.BooleanField(
        label='I understand this replaces the current database and uploaded media.',
        required=True,
    )

    def clean_backup_file(self):
        backup_file = self.cleaned_data['backup_file']
        if backup_file.size > MAX_BACKUP_UPLOAD_SIZE:
            raise ValidationError('Backup archives must be 512 MB or smaller.')
        if not backup_file.name.lower().endswith('.zip'):
            raise ValidationError('Select a Semester4-Manager .zip backup.')
        return backup_file


class ConfirmationPhraseForm(forms.Form):
    confirmation = forms.CharField(
        label='Type the confirmation phrase',
        widget=forms.TextInput(attrs={'autocomplete': 'off', 'class': 'form-control'}),
    )

    def __init__(self, *args, expected_phrase, **kwargs):
        self.expected_phrase = expected_phrase
        super().__init__(*args, **kwargs)

    def clean_confirmation(self):
        confirmation = self.cleaned_data['confirmation'].strip()
        if confirmation != self.expected_phrase:
            raise ValidationError(f'Type "{self.expected_phrase}" to confirm.')
        return confirmation
