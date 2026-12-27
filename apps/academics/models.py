import os
from urllib.parse import urlparse

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models
from django.db.models import Count, Q
from django.utils import timezone


MAX_NOTE_FILE_SIZE = 10 * 1024 * 1024


def validate_note_pdf(upload):
    if upload.size > MAX_NOTE_FILE_SIZE:
        raise ValidationError('PDF files must be 10 MB or smaller.')

    position = upload.tell()
    upload.seek(0)
    header = upload.read(1024)
    upload.seek(max(0, upload.size - 1024))
    trailer = upload.read(1024)
    upload.seek(position)
    if b'%PDF-' not in header or b'%%EOF' not in trailer:
        raise ValidationError('Upload a valid PDF file.')


class Subject(models.Model):
    name = models.CharField(max_length=120, unique=True)
    credits = models.PositiveSmallIntegerField(choices=((2, '2 credits'), (4, '4 credits')))
    faculty_name = models.CharField(max_length=120)

    def __str__(self):
        return self.name


class NoteDocument(models.Model):
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='documents')
    file = models.FileField(
        upload_to='notes/%Y/%m/',
        validators=[FileExtensionValidator(allowed_extensions=['pdf']), validate_note_pdf],
    )
    original_name = models.CharField(max_length=255, editable=False)
    display_name = models.CharField(max_length=255, blank=True, default='', editable=False)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-uploaded_at', 'original_name']

    def save(self, *args, **kwargs):
        if not self.original_name and self.file:
            self.original_name = self.file.name
        if not self.display_name:
            source_name = self.original_name or (self.file.name if self.file else '')
            self.display_name = os.path.splitext(source_name)[0] or 'Document'
        super().save(*args, **kwargs)

    @property
    def file_type(self):
        return 'PDF'

    @property
    def file_extension(self):
        return os.path.splitext(self.original_name)[1]

    @property
    def display_filename(self):
        return f'{self.display_name}{self.file_extension}'

    def __str__(self):
        return self.original_name


class Task(models.Model):
    class Priority(models.TextChoices):
        LOW = 'low', 'Low'
        MEDIUM = 'medium', 'Medium'
        HIGH = 'high', 'High'

    class Category(models.TextChoices):
        ACADEMIC = 'academic', 'Academic'
        CASUAL = 'casual', 'Casual'
        OTHER = 'other', 'Other'

    description = models.CharField(max_length=200)
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.MEDIUM)
    category = models.CharField(max_length=12, choices=Category.choices, default=Category.OTHER)
    completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['completed', '-created_at']

    def __str__(self):
        return self.description


class Assignment(models.Model):
    description = models.CharField(max_length=200)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='assignments')
    deadline = models.DateTimeField()
    difficulty = models.CharField(max_length=10, choices=(('easy', 'Easy'), ('medium', 'Medium'), ('hard', 'Hard')), default='medium')
    completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['completed', 'deadline']

    def __str__(self):
        return self.description


class Examination(models.Model):
    class Category(models.TextChoices):
        UNIVERSITY = 'university', 'University'
        EXTERNAL = 'external', 'External'

    class ExamType(models.TextChoices):
        THEORY = 'theory', 'Theory'
        PRACTICAL = 'practical', 'Practical'
        VIVA = 'viva', 'Viva'
        OTHER = 'other', 'Other'

    name = models.CharField(max_length=200)
    category = models.CharField(max_length=12, choices=Category.choices)
    subject = models.ForeignKey(
        Subject,
        on_delete=models.SET_NULL,
        related_name='examinations',
        null=True,
        blank=True,
    )
    exam_type = models.CharField(max_length=12, choices=ExamType.choices)
    exam_date = models.DateField()
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    total_marks = models.PositiveIntegerField()
    passing_marks = models.PositiveIntegerField()
    completed = models.BooleanField(default=False)
    marks_obtained = models.PositiveIntegerField(null=True, blank=True)
    result_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['exam_date', 'start_time', 'name']

    def clean(self):
        super().clean()
        errors = {}
        if self.total_marks is not None and self.total_marks < 1:
            errors['total_marks'] = 'Total marks must be greater than zero.'
        if (
            self.total_marks is not None
            and self.passing_marks is not None
            and self.passing_marks > self.total_marks
        ):
            errors['passing_marks'] = 'Passing marks cannot exceed total marks.'
        if (
            self.total_marks is not None
            and self.marks_obtained is not None
            and self.marks_obtained > self.total_marks
        ):
            errors['marks_obtained'] = 'Marks obtained cannot exceed total marks.'
        if (
            self.start_time is not None
            and self.end_time is not None
            and self.end_time <= self.start_time
        ):
            errors['end_time'] = 'End time must be later than start time.'
        if self.marks_obtained is not None and not self.completed:
            errors['marks_obtained'] = 'Mark the examination completed before entering results.'
        if errors:
            raise ValidationError(errors)

    @property
    def status(self):
        if self.marks_obtained is not None:
            return 'Result Declared'
        if self.completed:
            return 'Completed — Awaiting Results'
        return 'Upcoming'

    @property
    def result_declared(self):
        return self.marks_obtained is not None

    @property
    def days_until(self):
        return (self.exam_date - timezone.localdate()).days

    @property
    def percentage(self):
        if self.marks_obtained is None or not self.total_marks:
            return None
        return (Decimal(self.marks_obtained) * Decimal('100') / Decimal(self.total_marks)).quantize(Decimal('0.1'))

    @property
    def passed(self):
        if self.marks_obtained is None:
            return None
        return self.marks_obtained >= self.passing_marks

    @property
    def outcome(self):
        if self.passed is None:
            return None
        return 'Pass' if self.passed else 'Fail'

    def __str__(self):
        return self.name


class Achievement(models.Model):
    class Category(models.TextChoices):
        ACADEMIC = 'academic', 'Academic'
        PERSONAL = 'personal', 'Personal'
        SKILLS = 'skills', 'Skills'
        EXTRACURRICULAR = 'extracurricular', 'Extracurricular'
        OTHER = 'other', 'Other'

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.OTHER)
    achievement_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-achievement_date', '-created_at']

    def __str__(self):
        return self.title


class PersonalGoal(models.Model):
    class Category(models.TextChoices):
        PERSONAL = 'personal', 'Personal'
        ACADEMIC = 'academic', 'Academic'
        CAREER = 'career', 'Career'
        HEALTH = 'health', 'Health'
        OTHER = 'other', 'Other'

    class Status(models.TextChoices):
        NOT_STARTED = 'not_started', 'Not Started'
        IN_PROGRESS = 'in_progress', 'In Progress'
        COMPLETED = 'completed', 'Completed'

    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=12, choices=Category.choices)
    target_date = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.NOT_STARTED,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['target_date', 'name', 'pk']

    def _checklist_counts(self):
        if (
            '_checklist_total' in self.__dict__
            and '_checklist_completed' in self.__dict__
        ):
            return self._checklist_total, self._checklist_completed
        counts = self.checklist_items.aggregate(
            total=Count('pk'),
            completed=Count('pk', filter=Q(completed=True)),
        )
        return counts['total'], counts['completed']

    @property
    def checklist_total(self):
        return self._checklist_counts()[0]

    @property
    def checklist_completed(self):
        return self._checklist_counts()[1]

    @property
    def checklist_pending(self):
        total, completed = self._checklist_counts()
        return total - completed

    @property
    def checklist_percentage(self):
        total, completed = self._checklist_counts()
        return round(completed * 100 / total) if total else 0

    def __str__(self):
        return self.name


class GoalChecklistItem(models.Model):
    goal = models.ForeignKey(
        PersonalGoal,
        on_delete=models.CASCADE,
        related_name='checklist_items',
    )
    description = models.CharField(max_length=200)
    completed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['completed', 'created_at', 'pk']

    def __str__(self):
        return self.description


class Skill(models.Model):
    class Proficiency(models.TextChoices):
        BEGINNER = 'beginner', 'Beginner'
        INTERMEDIATE = 'intermediate', 'Intermediate'
        ADVANCED = 'advanced', 'Advanced'

    class Status(models.TextChoices):
        NOT_STARTED = 'not_started', 'Not Started'
        IN_PROGRESS = 'in_progress', 'In Progress'
        COMPLETED = 'completed', 'Completed'

    name = models.CharField(max_length=120)
    category = models.CharField(max_length=100)
    current_proficiency = models.CharField(
        max_length=12,
        choices=Proficiency.choices,
        default=Proficiency.BEGINNER,
    )
    target_proficiency = models.CharField(
        max_length=12,
        choices=Proficiency.choices,
        default=Proficiency.INTERMEDIATE,
    )
    notes = models.TextField(blank=True)
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.IN_PROGRESS,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name', 'pk']

    def __str__(self):
        return self.name


def _validate_http_link(value, field_name):
    if value and urlparse(value).scheme.lower() not in {'http', 'https'}:
        raise ValidationError(
            {field_name: 'Enter a link beginning with http:// or https://.'}
        )


class LearningActivity(models.Model):
    class Status(models.TextChoices):
        NOT_STARTED = 'not_started', 'Not Started'
        IN_PROGRESS = 'in_progress', 'In Progress'
        COMPLETED = 'completed', 'Completed'

    title = models.CharField(max_length=200)
    category = models.CharField(max_length=100)
    platform = models.CharField(max_length=160, blank=True)
    start_date = models.DateField()
    target_completion_date = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.NOT_STARTED,
    )
    external_link = models.URLField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-start_date', 'title', 'pk']

    def clean(self):
        super().clean()
        errors = {}
        if (
            self.start_date
            and self.target_completion_date
            and self.target_completion_date < self.start_date
        ):
            errors['target_completion_date'] = (
                'Target completion date cannot be before the start date.'
            )
        if self.external_link:
            try:
                _validate_http_link(self.external_link, 'external_link')
            except ValidationError as error:
                errors.update(error.message_dict)
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return self.title


class Interest(models.Model):
    name = models.CharField(max_length=160)
    category = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    link = models.URLField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name', 'pk']

    def clean(self):
        super().clean()
        _validate_http_link(self.link, 'link')

    def __str__(self):
        return self.name


class PersonalActivity(models.Model):
    name = models.CharField(max_length=200)
    category = models.CharField(max_length=100)
    date = models.DateField()
    description = models.TextField(blank=True)
    role = models.CharField(max_length=160, blank=True)
    related_link = models.URLField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date', 'name', 'pk']

    def clean(self):
        super().clean()
        _validate_http_link(self.related_link, 'related_link')

    def __str__(self):
        return self.name


class Project(models.Model):
    class Difficulty(models.TextChoices):
        EASY = 'easy', 'Easy'
        MEDIUM = 'medium', 'Medium'
        HARD = 'hard', 'Hard'

    class Status(models.TextChoices):
        PLANNING = 'planning', 'Planning'
        WORKING = 'working', 'Working'
        COMPLETED = 'completed', 'Completed'

    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    difficulty = models.CharField(
        max_length=10, choices=Difficulty.choices, default=Difficulty.MEDIUM
    )
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.PLANNING
    )
    project_url = models.URLField(max_length=500, blank=True)
    deadline = models.DateTimeField(null=True, blank=True)
    priority = models.CharField(max_length=10, choices=Task.Priority.choices, default=Task.Priority.MEDIUM)

    class Meta:
        ordering = ['name', 'pk']

    def clean(self):
        super().clean()
        if self.project_url and urlparse(self.project_url).scheme.lower() not in {
            'http',
            'https',
        }:
            raise ValidationError(
                {'project_url': 'Enter a link beginning with http:// or https://.'}
            )

    @property
    def active(self):
        return self.status != self.Status.COMPLETED

    def _checklist_counts(self):
        if hasattr(self, 'project_task_total'):
            return self.project_task_total, self.project_task_completed
        counts = self.checklist_items.aggregate(
            total=Count('pk'),
            completed=Count('pk', filter=Q(completed=True)),
        )
        return counts['total'], counts['completed']

    @property
    def total_tasks(self):
        return self._checklist_counts()[0]

    @property
    def completed_tasks(self):
        return self._checklist_counts()[1]

    @property
    def pending_tasks(self):
        total, completed = self._checklist_counts()
        return total - completed

    @property
    def progress_percentage(self):
        total, completed = self._checklist_counts()
        return round(completed * 100 / total) if total else 0

    def __str__(self):
        return self.name


class ProjectTask(models.Model):
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name='checklist_items'
    )
    description = models.CharField(max_length=200)
    completed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['completed', 'created_at', 'pk']

    def __str__(self):
        return self.description


class CalendarEvent(models.Model):
    class Category(models.TextChoices):
        ACADEMIC = 'academic', 'Academic'
        PERSONAL = 'personal', 'Personal'
        PROJECT = 'project', 'Project'
        OTHER = 'other', 'Other'

    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    category = models.CharField(
        max_length=10, choices=Category.choices, default=Category.OTHER
    )
    date = models.DateField()
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    all_day = models.BooleanField(default=False)
    location = models.CharField(max_length=200, blank=True)
    link = models.URLField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['date', 'all_day', 'start_time', 'name']

    def clean(self):
        super().clean()
        errors = {}
        if self.all_day and (self.start_time or self.end_time):
            errors['all_day'] = 'All-day events do not use start or end times.'
        elif self.end_time and not self.start_time:
            errors['start_time'] = 'Add a start time before setting an end time.'
        elif (
            self.start_time
            and self.end_time
            and self.end_time <= self.start_time
        ):
            errors['end_time'] = 'End time must be later than start time.'
        if self.link and urlparse(self.link).scheme.lower() not in {'http', 'https'}:
            errors['link'] = 'Enter a link beginning with http:// or https://.'
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return self.name


class NotificationPreference(models.Model):
    class ReminderTiming(models.IntegerChoices):
        AT_EVENT = 0, 'At event time'
        FIVE_MINUTES = 5, '5 minutes before'
        FIFTEEN_MINUTES = 15, '15 minutes before'
        THIRTY_MINUTES = 30, '30 minutes before'
        ONE_HOUR = 60, '1 hour before'
        ONE_DAY = 1440, '1 day before'

    enabled = models.BooleanField(default=False)
    reminder_minutes = models.PositiveSmallIntegerField(
        choices=ReminderTiming.choices,
        default=ReminderTiming.FIFTEEN_MINUTES,
    )

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        instance, _ = cls.objects.get_or_create(pk=1)
        return instance

    def __str__(self):
        return 'Calendar notification preferences'


class Lecture(models.Model):
    class DayOfWeek(models.IntegerChoices):
        MONDAY = 0, 'Monday'
        TUESDAY = 1, 'Tuesday'
        WEDNESDAY = 2, 'Wednesday'
        THURSDAY = 3, 'Thursday'
        FRIDAY = 4, 'Friday'
        SATURDAY = 5, 'Saturday'
        SUNDAY = 6, 'Sunday'

    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='lectures')
    lecture_number = models.PositiveIntegerField()
    day_of_week = models.PositiveSmallIntegerField(choices=DayOfWeek.choices)
    start_time = models.TimeField()
    end_time = models.TimeField()
    room = models.CharField(max_length=100, blank=True)
    starts_at = models.DateTimeField(null=True, blank=True, editable=False)
    ends_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ['day_of_week', 'start_time', 'lecture_number']

    def clean(self):
        super().clean()
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValidationError(
                {'end_time': 'End time must be later than start time.'}
            )

    def __str__(self):
        return f'{self.subject} · Lecture {self.lecture_number}'

# Create your models here.
