import io
import json
import sqlite3
import tempfile
import zipfile
from datetime import date, datetime, time, timedelta
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import (
    Achievement,
    Assignment,
    CalendarEvent,
    Examination,
    GoalChecklistItem,
    Interest,
    LearningActivity,
    Lecture,
    NoteDocument,
    NotificationPreference,
    PersonalActivity,
    PersonalGoal,
    Project,
    Skill,
    Subject,
    Task,
)
from .backups import install_validated_backup, validate_backup_archive
from .models import ApplicationSettings


class SettingsModuleTests(TransactionTestCase):
    def setUp(self):
        self.temp_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_directory.cleanup)
        self.media_root = Path(self.temp_directory.name) / 'media'
        self.backup_root = Path(self.temp_directory.name) / 'project'
        self.settings_override = override_settings(
            MEDIA_ROOT=self.media_root,
            BASE_DIR=self.backup_root,
        )
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)

    def complete_settings_data(self, **overrides):
        data = {
            'full_name': 'Asha Rao',
            'email': 'asha@example.com',
            'bio': 'Academic planner',
            'theme': ApplicationSettings.Theme.LIGHT,
            'interface_density': ApplicationSettings.Density.COMFORTABLE,
            'university_name': '',
            'course_name': '',
            'current_semester': '',
            'academic_year': '',
            'semester_start_date': '',
            'semester_end_date': '',
            'date_format': 'd/m/Y',
            'time_format': 'g:i A',
            'first_day_of_week': '0',
            'default_task_priority': Task.Priority.MEDIUM,
            'default_task_category': Task.Category.OTHER,
        }
        data.update(overrides)
        return data

    def profile_png(self, name='profile.png', data=b'\x89PNG\r\n\x1a\n' + b'\x00' * 8):
        return SimpleUploadedFile(name, data, content_type='image/png')

    def test_profile_updates_dashboard_greeting_and_picture_is_validated(self):
        response = self.client.post(
            reverse('settings'),
            self.complete_settings_data(),
        )
        self.assertRedirects(response, reverse('settings'))
        preferences = ApplicationSettings.objects.get(pk=1)
        self.assertEqual(preferences.full_name, 'Asha Rao')
        self.assertEqual(preferences.email, 'asha@example.com')
        self.assertContains(self.client.get(reverse('dashboard')), 'Good morning</span>, Asha Rao.')

        response = self.client.post(
            reverse('settings'),
            {
                **self.complete_settings_data(full_name='Asha Rao'),
                'profile_picture': self.profile_png(),
            },
        )
        self.assertRedirects(response, reverse('settings'))
        preferences.refresh_from_db()
        self.assertTrue(preferences.profile_picture.name.startswith('profile/'))
        picture = self.client.get(reverse('settings_profile_picture'))
        self.assertEqual(picture.status_code, 200)
        self.assertEqual(picture['Content-Type'], 'image/png')
        self.assertEqual(picture['X-Content-Type-Options'], 'nosniff')
        self.assertIn(b'\x89PNG', b''.join(picture.streaming_content))

        oversized_picture = SimpleUploadedFile(
            'large.png',
            b'\x89PNG\r\n\x1a\n' + b'x' * (5 * 1024 * 1024),
            content_type='image/png',
        )
        invalid = self.client.post(
            reverse('settings'),
            {
                **self.complete_settings_data(),
                'profile_picture': self.profile_png('avatar.svg', b'<svg/>'),
            },
        )
        self.assertEqual(invalid.status_code, 200)
        self.assertTrue(invalid.context['settings_form'].errors.get('profile_picture'))
        invalid_size = self.client.post(
            reverse('settings'),
            {
                **self.complete_settings_data(),
                'profile_picture': oversized_picture,
            },
        )
        self.assertTrue(
            invalid_size.context['settings_form'].errors.get('profile_picture')
        )

    def test_appearance_and_academic_preferences_persist_and_bound_semester_progress(self):
        response = self.client.post(
            reverse('settings'),
            self.complete_settings_data(
                theme=ApplicationSettings.Theme.DARK,
                interface_density=ApplicationSettings.Density.COMPACT,
                university_name='North University',
                course_name='Computer Science',
                current_semester='Semester 4',
                academic_year='2026-2027',
                semester_start_date='2026-12-01',
                semester_end_date='2026-12-31',
                date_format='m/d/Y',
                time_format='H:i',
                first_day_of_week='6',
                default_task_priority=Task.Priority.HIGH,
                default_task_category=Task.Category.ACADEMIC,
            ),
        )
        self.assertRedirects(response, reverse('settings'))
        response = self.client.get(reverse('settings'))
        preferences = response.context['user_preferences']
        self.assertEqual(preferences.theme, ApplicationSettings.Theme.DARK)
        self.assertEqual(preferences.interface_density, ApplicationSettings.Density.COMPACT)
        self.assertEqual(preferences.university_name, 'North University')
        self.assertEqual(preferences.course_name, 'Computer Science')
        self.assertEqual(preferences.current_semester, 'Semester 4')
        self.assertEqual(preferences.academic_year, '2026-2027')
        self.assertEqual(preferences.semester_start_date, date(2026, 12, 1))
        self.assertEqual(preferences.semester_end_date, date(2026, 12, 31))
        self.assertEqual(Subject.objects.count(), 0)
        self.assertContains(response, 'data-theme="dark"')
        self.assertContains(response, 'data-density="compact"')
        self.assertContains(response, 'css/personal-development.css')
        self.assertNotContains(response, 'style="--accent')
        self.assertNotContains(response, 'Accent color')
        self.assertNotContains(response, 'type="color"')
        self.assertNotIn('accent_color', [field.name for field in ApplicationSettings._meta.fields])

        progress = self.client.get(reverse('progress') + '?period=semester')
        self.assertEqual(
            progress.context['date_range'],
            (date(2026, 12, 1), date(2026, 12, 31)),
        )
        self.assertContains(progress, '12/01/2026 – 12/31/2026')
        dashboard = self.client.get(reverse('dashboard'))
        self.assertContains(
            dashboard,
            timezone.localdate().strftime('%m/%d/%Y'),
        )
        self.assertContains(dashboard, 'hour12:false')
        subject = Subject.objects.create(
            name='Discrete Mathematics',
            credits=4,
            faculty_name='Dr Rao',
        )
        deadline = timezone.localtime().replace(
            hour=16,
            minute=5,
            second=0,
            microsecond=0,
        )
        Assignment.objects.create(
            description='Preference formatting',
            subject=subject,
            deadline=deadline,
        )
        assignments = self.client.get(reverse('assignment_list'))
        self.assertContains(assignments, deadline.strftime('%m/%d/%Y'))
        self.assertContains(assignments, '16:05')

        invalid = self.client.post(
            reverse('settings'),
            self.complete_settings_data(
                semester_start_date='2026-12-31',
                semester_end_date='2026-12-01',
            ),
        )
        self.assertEqual(invalid.status_code, 200)
        self.assertTrue(
            invalid.context['settings_form'].errors.get('semester_end_date')
        )
        preferences.refresh_from_db()
        self.assertEqual(preferences.university_name, 'North University')

    def test_general_preferences_change_task_defaults_and_week_start(self):
        response = self.client.post(
            reverse('settings'),
            self.complete_settings_data(
                default_task_priority=Task.Priority.HIGH,
                default_task_category=Task.Category.CASUAL,
                first_day_of_week='6',
            ),
        )
        self.assertRedirects(response, reverse('settings'))
        task_form = self.client.get(reverse('task_create')).context['form']
        self.assertEqual(task_form['priority'].value(), Task.Priority.HIGH)
        self.assertEqual(task_form['category'].value(), Task.Category.CASUAL)

        today = timezone.localdate()
        sunday = today - timedelta(days=(today.weekday() + 1) % 7)
        inside = Task.objects.create(description='Inside week')
        outside = Task.objects.create(description='Before Sunday')
        Task.objects.filter(pk=inside.pk).update(
            created_at=timezone.make_aware(datetime.combine(sunday, time.min))
        )
        Task.objects.filter(pk=outside.pk).update(
            created_at=timezone.make_aware(
                datetime.combine(sunday - timedelta(days=1), time.min)
            )
        )
        progress = self.client.get(reverse('progress') + '?period=week')
        self.assertEqual(progress.context['stats']['total_tasks'], 1)
        self.assertEqual(progress.context['date_range'][0], sunday)

        dashboard = self.client.get(reverse('dashboard'))
        self.assertContains(dashboard, today.strftime('%d/%m/%Y'))

    def test_settings_page_has_all_sections_and_about_information(self):
        response = self.client.get(reverse('settings'))
        self.assertEqual(response.status_code, 200)
        for section in ('profile', 'appearance', 'academic', 'general', 'data', 'about'):
            self.assertContains(response, f'id="{section}"')
        self.assertContains(response, 'Semester4-Manager')
        self.assertContains(response, 'Django')
        self.assertContains(response, 'SQLite')
        self.assertContains(response, 'Credits')
        self.assertContains(response, 'currently used in media storage')
        self.assertNotContains(response, 'Accent color')
        self.assertNotContains(response, 'type="color"')

    def test_database_backup_download_contains_database_and_media_and_validates(self):
        Task.objects.create(description='Existing record in backup')
        self.media_root.mkdir(parents=True)
        media_file = self.media_root / 'notes' / 'course.pdf'
        media_file.parent.mkdir()
        media_file.write_bytes(b'%PDF-1.7\nbackup media\n%%EOF')

        response = self.client.get(reverse('settings_backup_download'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/zip')
        archive_bytes = b''.join(response.streaming_content)
        response.close()
        with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
            self.assertEqual(
                set(archive.namelist()),
                {'backup.json', 'database.sqlite3', 'media/notes/course.pdf'},
            )

        upload = SimpleUploadedFile(
            'semester4-manager-backup.zip',
            archive_bytes,
            content_type='application/zip',
        )
        with tempfile.TemporaryDirectory() as stage:
            database_file, staged_media = validate_backup_archive(upload, stage)
            self.assertTrue(database_file.is_file())
            self.assertEqual(
                (staged_media / 'notes' / 'course.pdf').read_bytes(),
                b'%PDF-1.7\nbackup media\n%%EOF',
            )
            database = sqlite3.connect(str(database_file))
            self.assertEqual(
                database.execute(
                    'SELECT description FROM academics_task'
                ).fetchall(),
                [('Existing record in backup',)],
            )
            database.close()

            restore_root = Path(stage) / 'restore'
            restore_root.mkdir()
            restore_database = restore_root / 'db.sqlite3'
            existing = sqlite3.connect(str(restore_database))
            existing.execute('CREATE TABLE old_data (value TEXT)')
            existing.commit()
            existing.close()
            restore_media = restore_root / 'media'
            restore_media.mkdir()
            (restore_media / 'old.txt').write_text('old media', encoding='utf-8')

            install_validated_backup(
                database_file,
                staged_media,
                database_path=restore_database,
                media_root=restore_media,
                close_connections=False,
            )
            restored = sqlite3.connect(str(restore_database))
            self.assertIsNotNone(
                restored.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type='table' AND name='dashboard_applicationsettings'"
                ).fetchone()
            )
            restored.close()
            self.assertFalse((restore_media / 'old.txt').exists())
            self.assertTrue((restore_media / 'notes' / 'course.pdf').exists())

    def test_backup_import_rejects_invalid_archives_without_replacing_records(self):
        task = Task.objects.create(description='Preserve this task')
        payload = b'not a zip archive'
        upload = SimpleUploadedFile(
            'bad-backup.zip',
            payload,
            content_type='application/zip',
        )
        response = self.client.post(
            reverse('settings_backup_import'),
            {'backup_file': upload, 'confirm_replace': 'on'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['backup_form'].errors.get('backup_file'))
        self.assertTrue(Task.objects.filter(pk=task.pk).exists())

        incompatible = io.BytesIO()
        with zipfile.ZipFile(incompatible, 'w') as archive:
            archive.writestr(
                'backup.json',
                json.dumps(
                    {
                        'format': 'semester4-manager-backup',
                        'version': 1,
                        'application_version': '99.0.0',
                        'database_sha256': '0' * 64,
                        'media_files': [],
                    }
                ),
            )
            archive.writestr('database.sqlite3', b'invalid')
        upload = SimpleUploadedFile(
            'incompatible.zip',
            incompatible.getvalue(),
            content_type='application/zip',
        )
        response = self.client.post(
            reverse('settings_backup_import'),
            {'backup_file': upload, 'confirm_replace': 'on'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['backup_form'].errors.get('backup_file'))
        self.assertTrue(Task.objects.filter(pk=task.pk).exists())

        malicious_archive = io.BytesIO()
        with zipfile.ZipFile(malicious_archive, 'w') as archive:
            archive.writestr('backup.json', '{}')
            archive.writestr('database.sqlite3', b'invalid')
            archive.writestr('media/../../outside.txt', b'unsafe')
        upload = SimpleUploadedFile(
            'malicious.zip',
            malicious_archive.getvalue(),
            content_type='application/zip',
        )
        response = self.client.post(
            reverse('settings_backup_import'),
            {'backup_file': upload, 'confirm_replace': 'on'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['backup_form'].errors.get('backup_file'))
        self.assertTrue(Task.objects.filter(pk=task.pk).exists())

    def test_csv_exports_tasks_and_assignments_without_spreadsheet_formulas(self):
        subject = Subject.objects.create(
            name='Networks', credits=4, faculty_name='Dr Shah'
        )
        Task.objects.create(description='=1+1', category='academic', priority='high')
        Assignment.objects.create(
            description='Report',
            subject=subject,
            deadline=timezone.now(),
            difficulty='hard',
        )

        tasks = self.client.get(
            reverse('settings_data_export', args=['tasks'])
        )
        assignments = self.client.get(
            reverse('settings_data_export', args=['assignments'])
        )
        self.assertEqual(tasks.status_code, 200)
        self.assertEqual(assignments.status_code, 200)
        self.assertIn(b"'=1+1", tasks.content)
        self.assertIn(b'Created', tasks.content)
        self.assertIn(b'Networks', assignments.content)
        self.assertIn(b'Deadline', assignments.content)
        self.assertEqual(
            self.client.get(
                reverse('settings_data_export', args=['subjects'])
            ).status_code,
            404,
        )

    def test_clear_completed_tasks_requires_phrase_and_preserves_pending_items(self):
        Task.objects.create(description='Done', completed=True)
        Task.objects.create(description='Still pending')
        url = reverse('settings_clear_completed')
        self.client.get(url)
        self.assertEqual(Task.objects.count(), 2)

        invalid = self.client.post(url, {'confirmation': 'yes'})
        self.assertEqual(invalid.status_code, 200)
        self.assertEqual(Task.objects.count(), 2)

        response = self.client.post(url, {'confirmation': 'CLEAR COMPLETED'})
        self.assertRedirects(response, reverse('settings'))
        self.assertEqual(
            list(Task.objects.values_list('description', flat=True)),
            ['Still pending'],
        )

    def test_reset_requires_phrase_backs_up_and_preserves_preferences_and_users(self):
        preferences = ApplicationSettings.load()
        preferences.full_name = 'Keep this profile'
        preferences.save()
        user = get_user_model().objects.create_user(
            username='keep-user',
            password='test-password',
        )
        subject = Subject.objects.create(
            name='Physics', credits=4, faculty_name='Dr Rao'
        )
        Task.objects.create(description='Task to remove')
        Assignment.objects.create(
            description='Assignment to remove',
            subject=subject,
            deadline=timezone.now(),
        )
        Examination.objects.create(
            name='Exam to remove',
            category=Examination.Category.UNIVERSITY,
            subject=subject,
            exam_type=Examination.ExamType.THEORY,
            exam_date=timezone.localdate(),
            total_marks=100,
            passing_marks=40,
        )
        Achievement.objects.create(
            title='Achievement to remove',
            achievement_date=timezone.localdate(),
        )
        goal = PersonalGoal.objects.create(
            name='Goal to remove',
            category=PersonalGoal.Category.PERSONAL,
        )
        GoalChecklistItem.objects.create(
            goal=goal,
            description='Goal step to remove',
        )
        Skill.objects.create(name='Skill to remove', category='Language')
        LearningActivity.objects.create(
            title='Learning record to remove',
            category='Technology',
            start_date=timezone.localdate(),
        )
        Interest.objects.create(name='Interest to remove', category='Creative')
        PersonalActivity.objects.create(
            name='Activity to remove',
            category='Extracurricular',
            date=timezone.localdate(),
        )
        Project.objects.create(name='Project to remove')
        CalendarEvent.objects.create(
            name='Event to remove',
            date=timezone.localdate(),
        )
        NotificationPreference.load()
        Lecture.objects.create(
            subject=subject,
            lecture_number=1,
            day_of_week=Lecture.DayOfWeek.MONDAY,
            start_time=time(9, 0),
            end_time=time(10, 0),
        )
        note = NoteDocument.objects.create(
            subject=subject,
            file=SimpleUploadedFile(
                'notes.pdf',
                b'%PDF-1.7\nreset media\n%%EOF',
                content_type='application/pdf',
            ),
        )
        stored_note = note.file.name
        url = reverse('settings_reset_data')
        self.client.get(url)
        self.assertEqual(Subject.objects.count(), 1)
        self.client.post(url, {'confirmation': 'RESET'})
        self.assertEqual(Subject.objects.count(), 1)

        safety_backup = self.backup_root / 'backups' / 'safe.zip'
        with patch(
            'apps.dashboard.views.save_safety_backup',
            return_value=safety_backup,
        ) as backup_creator:
            response = self.client.post(
                url,
                {'confirmation': 'RESET ALL APP DATA'},
            )
        backup_creator.assert_called_once_with()
        self.assertRedirects(response, reverse('settings'))
        self.assertEqual(Subject.objects.count(), 0)
        self.assertEqual(Task.objects.count(), 0)
        self.assertEqual(Assignment.objects.count(), 0)
        self.assertEqual(NoteDocument.objects.count(), 0)
        self.assertFalse(note.file.storage.exists(stored_note))
        self.assertEqual(Examination.objects.count(), 0)
        self.assertEqual(Achievement.objects.count(), 0)
        self.assertEqual(PersonalGoal.objects.count(), 0)
        self.assertEqual(GoalChecklistItem.objects.count(), 0)
        self.assertEqual(Skill.objects.count(), 0)
        self.assertEqual(LearningActivity.objects.count(), 0)
        self.assertEqual(Interest.objects.count(), 0)
        self.assertEqual(PersonalActivity.objects.count(), 0)
        self.assertEqual(Project.objects.count(), 0)
        self.assertEqual(Lecture.objects.count(), 0)
        self.assertEqual(CalendarEvent.objects.count(), 0)
        self.assertTrue(NotificationPreference.objects.filter(pk=1).exists())
        preferences.refresh_from_db()
        self.assertEqual(preferences.full_name, 'Keep this profile')
        self.assertTrue(get_user_model().objects.filter(pk=user.pk).exists())

    def test_removed_navigation_and_placeholder_routes(self):
        dashboard = self.client.get(reverse('dashboard'))
        self.assertNotContains(dashboard, 'data-tooltip="Examinations"')
        self.assertNotContains(dashboard, 'data-tooltip="Resources"')
        for label in (
            'Dashboard',
            'Subjects',
            'Notes',
            'Tasks',
            'Assignments',
            'Calendar',
            'Projects',
            'Progress',
            'Personal Development',
            'Settings',
        ):
            self.assertContains(dashboard, f'data-tooltip="{label}"')
        self.assertEqual(self.client.get('/resources/').status_code, 404)
        self.assertEqual(self.client.get('/study-planner/').status_code, 404)
        self.assertEqual(self.client.get(reverse('calendar')).status_code, 200)
        self.assertEqual(self.client.get(reverse('projects')).status_code, 200)
        self.assertEqual(self.client.get(reverse('examination_dashboard')).status_code, 200)
