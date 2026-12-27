import csv
import mimetypes
import platform
import shutil
import sqlite3
import tempfile
from datetime import datetime, time, timedelta
from pathlib import Path

from django import get_version
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from apps.academics.models import (
    Achievement,
    Assignment,
    CalendarEvent,
    Examination,
    Lecture,
    NoteDocument,
    Project,
    GoalChecklistItem,
    Interest,
    LearningActivity,
    PersonalActivity,
    PersonalGoal,
    Skill,
    Subject,
    Task,
)
from apps.academics.calendar_data import calendar_items_for_range
from .backups import (
    install_validated_backup,
    save_safety_backup,
    validate_backup_archive,
    write_backup_archive,
)
from .forms import (
    ApplicationSettingsForm,
    BackupImportForm,
    ConfirmationPhraseForm,
)
from .models import ApplicationSettings


def dashboard(request):
    now = timezone.localtime()
    today = now.date()
    upcoming_examinations = Examination.objects.filter(
        completed=False, exam_date__gte=today
    ).select_related('subject')
    upcoming_assignments = Assignment.objects.filter(completed=False, deadline__gte=now)
    active_project_statuses = [Project.Status.PLANNING, Project.Status.WORKING]
    upcoming_projects = Project.objects.filter(
        status__in=active_project_statuses, deadline__gte=now
    )
    calendar_items = calendar_items_for_range(today, today + timedelta(days=30))
    upcoming_calendar_items = [
        item
        for item in calendar_items
        if not item.completed
        and (
            item.start_at is None
            or item.start_at >= now
        )
    ]
    upcoming_calendar_items.sort(
        key=lambda item: item.start_at
        or timezone.make_aware(
            datetime.combine(item.event_date, time(9)),
            timezone.get_current_timezone(),
        )
    )
    upcoming_lectures = [
        item for item in upcoming_calendar_items if item.kind == 'lecture'
    ][:4]
    upcoming_calendar_events = [
        item for item in upcoming_calendar_items if item.kind == 'event'
    ][:3]
    deadlines = sorted(
        list(upcoming_assignments.select_related('subject')) + list(upcoming_projects),
        key=lambda item: item.deadline,
    )[:5]
    context = {
        'now': now,
        'stats': {
            'pending_tasks': Task.objects.filter(completed=False).count(),
            'pending_assignments': Assignment.objects.filter(completed=False).count(),
            'subjects': Subject.objects.count(),
            'projects': Project.objects.filter(
                status__in=active_project_statuses
            ).count(),
            'deadlines': len(deadlines),
            'completed_tasks': Task.objects.filter(completed=True).count(),
            'upcoming_examinations': upcoming_examinations.count(),
        },
        'lectures': upcoming_lectures,
        'upcoming_calendar_events': upcoming_calendar_events,
        'nearest_activity': next(iter(upcoming_calendar_items), None),
        'deadlines': deadlines,
        'tasks': Task.objects.filter(completed=False)[:5],
        'nearest_examination': upcoming_examinations.order_by(
            'exam_date', 'start_time', 'name'
        ).first(),
    }
    return render(request, 'dashboard/dashboard.html', context)


def _settings_context(preferences, settings_form=None, backup_form=None):
    settings_form = settings_form or ApplicationSettingsForm(instance=preferences)
    backup_form = backup_form or BackupImportForm()
    fields = settings_form
    return {
        'settings_form': settings_form,
        'backup_form': backup_form,
        'field_groups': (
            ('profile', (fields['full_name'], fields['profile_picture'], fields['email'], fields['bio'])),
            ('appearance', (fields['theme'], fields['interface_density'])),
            ('academic', (
                fields['university_name'],
                fields['course_name'],
                fields['current_semester'],
                fields['academic_year'],
                fields['semester_start_date'],
                fields['semester_end_date'],
            )),
            ('general', (
                fields['date_format'],
                fields['time_format'],
                fields['first_day_of_week'],
                fields['default_task_priority'],
                fields['default_task_category'],
            )),
        ),
        'storage_usage': _storage_usage(),
        'app_version': getattr(settings, 'APP_VERSION', '1.0.0'),
        'django_version': get_version(),
        'python_version': platform.python_version(),
        'sqlite_version': sqlite3.sqlite_version,
    }


def _storage_usage():
    media_root = Path(settings.MEDIA_ROOT)
    if not media_root.exists():
        return 0
    return sum(
        item.stat().st_size
        for item in media_root.rglob('*')
        if item.is_file() and not item.is_symlink()
    )


def settings_page(request):
    preferences = ApplicationSettings.load()
    form = ApplicationSettingsForm(
        request.POST or None,
        request.FILES or None,
        instance=preferences,
    )
    if request.method == 'POST' and form.is_valid():
        old_picture_name = preferences.profile_picture.name
        old_picture_storage = preferences.profile_picture.storage
        preferences = form.save()
        if (
            old_picture_name
            and old_picture_name != preferences.profile_picture.name
        ):
            old_picture_storage.delete(old_picture_name)
        messages.success(request, 'Settings saved.')
        return redirect('settings')
    return render(
        request,
        'dashboard/settings.html',
        _settings_context(preferences, settings_form=form),
    )


def settings_profile_picture(request):
    preferences = ApplicationSettings.load()
    if not preferences.profile_picture:
        raise Http404
    content_type = mimetypes.guess_type(preferences.profile_picture.name)[0]
    response = FileResponse(
        preferences.profile_picture.open('rb'),
        content_type=content_type or 'application/octet-stream',
    )
    response['X-Content-Type-Options'] = 'nosniff'
    return response


def settings_backup_download(request):
    archive = tempfile.NamedTemporaryFile(suffix='.zip', delete=True)
    write_backup_archive(archive)
    archive.seek(0)
    response = FileResponse(
        archive,
        as_attachment=True,
        filename='semester4-manager-backup.zip',
        content_type='application/zip',
    )
    return response


def settings_backup_import(request):
    preferences = ApplicationSettings.load()
    form = BackupImportForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        Path(settings.BASE_DIR).mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=settings.BASE_DIR) as staging_directory:
            try:
                database_file, staged_media = validate_backup_archive(
                    form.cleaned_data['backup_file'],
                    staging_directory,
                )
                safety_backup = save_safety_backup()
                install_validated_backup(database_file, staged_media)
            except ValidationError as error:
                form.add_error('backup_file', error)
            else:
                messages.success(
                    request,
                    'Backup imported. A full safety backup was saved as '
                    f'{safety_backup.name}.',
                )
                return redirect('settings')
    return render(
        request,
        'dashboard/settings.html',
        _settings_context(preferences, backup_form=form),
    )


def settings_data_export(request, dataset):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{dataset}.csv"'
    response.write('\ufeff')
    writer = csv.writer(response)

    def safe_cell(value):
        if isinstance(value, str) and value.lstrip(' \t\r\n\x00').startswith(
            ('=', '+', '-', '@')
        ):
            return "'" + value
        return value

    if dataset == 'tasks':
        writer.writerow(
            ['Description', 'Category', 'Priority', 'Completed', 'Created', 'Completed at']
        )
        for task in Task.objects.all():
            writer.writerow(
                [
                    safe_cell(task.description),
                    task.get_category_display(),
                    task.get_priority_display(),
                    task.completed,
                    task.created_at.isoformat(),
                    task.completed_at.isoformat() if task.completed_at else '',
                ]
            )
    elif dataset == 'assignments':
        writer.writerow(
            ['Description', 'Subject', 'Deadline', 'Difficulty', 'Completed']
        )
        for assignment in Assignment.objects.select_related('subject'):
            writer.writerow(
                [
                    safe_cell(assignment.description),
                    safe_cell(assignment.subject.name),
                    assignment.deadline.isoformat(),
                    assignment.get_difficulty_display(),
                    assignment.completed,
                ]
            )
    else:
        raise Http404
    return response


def _confirmation_page(request, phrase, title, description, action_url, cancel_url):
    form = ConfirmationPhraseForm(
        request.POST or None,
        expected_phrase=phrase,
    )
    if request.method == 'POST' and form.is_valid():
        return True, form
    return False, render(
        request,
        'dashboard/data_action_confirm.html',
        {
            'title': title,
            'description': description,
            'expected_phrase': phrase,
            'form': form,
            'action_url': action_url,
            'cancel_url': cancel_url,
        },
    )


def settings_clear_completed(request):
    confirmed, result = _confirmation_page(
        request,
        'CLEAR COMPLETED',
        'Clear completed tasks?',
        'This permanently deletes only tasks already marked complete. Pending tasks, '
        'assignments, subjects, notes, and settings are not changed.',
        'settings_clear_completed',
        'settings',
    )
    if confirmed:
        deleted_count, _ = Task.objects.filter(completed=True).delete()
        messages.success(request, f'{deleted_count} completed task(s) deleted.')
        return redirect('settings')
    return result


def settings_reset_data(request):
    confirmed, result = _confirmation_page(
        request,
        'RESET ALL APP DATA',
        'Reset application data?',
        'This permanently deletes subjects, tasks, assignments, notes and their uploaded '
        'files, calendar events, examinations, achievements, projects, lectures, and '
        'Personal Development records. It preserves your '
        'profile, preferences, user accounts, and Django administration data. A complete '
        'database and media backup is created before deletion.',
        'settings_reset_data',
        'settings',
    )
    if confirmed:
        safety_backup = save_safety_backup()
        with transaction.atomic():
            NoteDocument.objects.all().delete()
            CalendarEvent.objects.all().delete()
            Assignment.objects.all().delete()
            Examination.objects.all().delete()
            Achievement.objects.all().delete()
            GoalChecklistItem.objects.all().delete()
            PersonalGoal.objects.all().delete()
            Skill.objects.all().delete()
            LearningActivity.objects.all().delete()
            Interest.objects.all().delete()
            PersonalActivity.objects.all().delete()
            Project.objects.all().delete()
            Lecture.objects.all().delete()
            Task.objects.all().delete()
            Subject.objects.all().delete()
            transaction.on_commit(_clear_notes_media)
        messages.success(
            request,
            'Application records reset. A complete safety backup was saved as '
            f'{safety_backup.name}.',
        )
        return redirect('settings')
    return result


def _clear_notes_media():
    notes_directory = Path(settings.MEDIA_ROOT) / 'notes'
    if notes_directory.is_dir() and not notes_directory.is_symlink():
        shutil.rmtree(notes_directory)
