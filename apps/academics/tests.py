from datetime import date, datetime, time, timedelta
import tempfile
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.test.utils import override_settings
from django.urls import reverse
from django.utils import timezone

from .models import (
    MAX_NOTE_FILE_SIZE,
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
    ProjectTask,
    Skill,
    Subject,
    Task,
)


class AcademicManagementTests(TestCase):
    def test_subject_crud_and_duplicate_protection(self):
        response = self.client.post(reverse('subject_create'), {'name': 'Algorithms', 'credits': 4, 'faculty_name': 'Dr Rao'})
        self.assertRedirects(response, reverse('subject_list'))
        subject = Subject.objects.get(name='Algorithms')
        response = self.client.post(reverse('subject_create'), {'name': 'Algorithms', 'credits': 2, 'faculty_name': 'Other'})
        self.assertContains(response, 'Subject with this Name already exists')
        response = self.client.post(reverse('subject_create'), {'name': 'Invalid credits', 'credits': 3, 'faculty_name': 'Dr Rao'})
        self.assertIn('credits', response.context['form'].errors)
        self.assertFalse(Subject.objects.filter(name='Invalid credits').exists())
        self.client.post(reverse('subject_edit', args=[subject.pk]), {'name': 'Algorithms II', 'credits': 2, 'faculty_name': 'Dr Rao'})
        self.assertTrue(Subject.objects.filter(name='Algorithms II').exists())
        self.client.post(reverse('subject_delete', args=[subject.pk]))
        self.assertFalse(Subject.objects.exists())

    def test_tasks_support_categories_priorities_and_completion_without_deadline(self):
        for category, priority in [('academic', 'high'), ('casual', 'medium'), ('other', 'low')]:
            self.client.post(reverse('task_create'), {'description': f'{category} item', 'category': category, 'priority': priority})
        self.assertEqual(Task.objects.count(), 3)
        task_fields = [field.name for field in Task._meta.fields]
        self.assertNotIn('deadline', task_fields)
        self.assertNotIn('due_date', task_fields)
        self.assertNotIn('subject', task_fields)
        task = Task.objects.get(category='academic')
        self.client.post(reverse('task_toggle', args=[task.pk]))
        task.refresh_from_db()
        self.assertTrue(task.completed)
        self.assertIsNotNone(task.completed_at)
        self.assertContains(self.client.get(reverse('task_list') + '?status=completed'), 'academic item')
        self.client.post(reverse('task_toggle', args=[task.pk]))
        task.refresh_from_db()
        self.assertIsNone(task.completed_at)
        self.client.post(reverse('task_delete', args=[task.pk]))
        self.assertEqual(Task.objects.count(), 2)

    def test_assignments_require_subject_filter_complete_and_dashboard_counts(self):
        response = self.client.post(reverse('assignment_create'), {'description': 'Report', 'difficulty': 'hard'})
        self.assertRedirects(response, reverse('subject_create'))
        self.assertFalse(Subject.objects.exists())
        subject = Subject.objects.create(name='Networks', credits=4, faculty_name='Dr Bose')
        invalid = self.client.post(reverse('assignment_create'), {'description': 'Report', 'deadline': '2027-01-10T10:30', 'difficulty': 'hard'})
        self.assertContains(invalid, 'This field is required')
        response = self.client.post(reverse('assignment_create'), {'subject': subject.pk, 'description': 'Report', 'deadline': '2027-01-10T10:30', 'difficulty': 'hard'})
        self.assertRedirects(response, reverse('assignment_list'))
        assignment = Assignment.objects.get()
        self.assertIsNotNone(assignment.deadline)
        self.assertContains(self.client.get(reverse('assignment_list') + f'?subject={subject.pk}&difficulty=hard'), 'Report')
        self.client.post(reverse('assignment_toggle', args=[assignment.pk]))
        assignment.refresh_from_db()
        self.assertIsNotNone(assignment.completed_at)
        self.assertContains(self.client.get(reverse('assignment_list') + '?status=completed'), 'Report')
        self.assertEqual(
            self.client.get(reverse('dashboard')).context['stats']['pending_assignments'],
            0,
        )
        Task.objects.create(description='Buy groceries', category='casual', priority='low')
        Task.objects.create(description='Read notes', completed=True)
        dashboard = self.client.get(reverse('dashboard'))
        self.assertEqual(
            dashboard.context['stats'],
            {
                'pending_tasks': 1,
                'pending_assignments': 0,
                'subjects': 1,
                'projects': 0,
                'deadlines': 0,
                'completed_tasks': 1,
                'upcoming_examinations': 0,
            },
        )

    def test_dashboard_deadline_link_opens_assignments(self):
        response = self.client.get(reverse('dashboard'))
        self.assertContains(
            response,
            f'href="{reverse("assignment_list")}">View assignments',
        )

    def test_dashboard_renders_assignment_and_project_deadlines(self):
        subject = Subject.objects.create(name='Networks', credits=4, faculty_name='Dr Bose')
        deadline = timezone.now() + timedelta(days=1)
        Assignment.objects.create(
            description='Figure out what to build',
            subject=subject,
            deadline=deadline,
            difficulty='hard',
        )
        Project.objects.create(name='Prototype', deadline=deadline, priority='high')

        response = self.client.get(reverse('dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Figure out what to build')
        self.assertContains(response, 'Networks')
        self.assertContains(response, 'Hard')
        self.assertContains(response, 'Prototype')
        self.assertContains(response, 'High')

    def test_task_toggle_allows_only_safe_next_redirects(self):
        task = Task.objects.create(description='Finish reading')
        response = self.client.post(
            reverse('task_toggle', args=[task.pk]),
            {'next': 'https://example.com/'},
        )
        self.assertRedirects(response, reverse('task_list'))

        response = self.client.post(
            reverse('task_toggle', args=[task.pk]),
            {'next': reverse('dashboard')},
        )
        self.assertRedirects(response, reverse('dashboard'))


class NoteLibraryTests(TestCase):
    def setUp(self):
        media_dir = tempfile.TemporaryDirectory()
        self.addCleanup(media_dir.cleanup)
        media_settings = override_settings(MEDIA_ROOT=media_dir.name)
        media_settings.enable()
        self.addCleanup(media_settings.disable)

    def pdf_upload(self, name='notes.pdf', content=b'%PDF-1.7\nStudy material\n%%EOF'):
        return SimpleUploadedFile(name, content, content_type='application/pdf')

    def upload_to_subject(self, subject, name):
        return self.client.post(
            reverse('note_create'),
            {'subject': subject.pk, 'file': self.pdf_upload(name)},
        )

    def test_notes_home_uses_existing_subjects_and_requires_one_before_upload(self):
        home = self.client.get(reverse('notes_home'))
        self.assertContains(home, 'Create a subject first')
        self.assertContains(home, reverse('subject_create'))

        response = self.client.get(reverse('note_create'))
        self.assertRedirects(response, reverse('subject_create'))
        self.assertFalse(Subject.objects.exists())

        subject = Subject.objects.create(name='Biology', credits=4, faculty_name='Dr Shah')
        home = self.client.get(reverse('notes_home'))
        self.assertContains(home, 'Biology')
        self.assertContains(home, '0 files')
        self.assertEqual(home.context['subjects'].count(), 1)

    def test_uploads_filter_by_subject_and_support_open_download_and_delete(self):
        mathematics = Subject.objects.create(name='Mathematics', credits=4, faculty_name='Dr Rao')
        biology = Subject.objects.create(name='Biology', credits=2, faculty_name='Dr Shah')
        self.assertRedirects(
            self.upload_to_subject(mathematics, 'calculus.pdf'),
            reverse('subject_notes', args=[mathematics.pk]),
        )
        self.upload_to_subject(mathematics, 'algebra.pdf')
        self.upload_to_subject(biology, 'cells.pdf')

        home = self.client.get(reverse('notes_home'))
        self.assertContains(home, '2 files')
        self.assertContains(home, '1 file')

        mathematics_page = self.client.get(reverse('subject_notes', args=[mathematics.pk]))
        self.assertContains(mathematics_page, 'document-grid')
        self.assertContains(mathematics_page, 'Rename')
        self.assertContains(mathematics_page, 'calculus.pdf')
        self.assertContains(mathematics_page, 'algebra.pdf')
        self.assertContains(mathematics_page, 'PDF')
        self.assertContains(mathematics_page, 'Uploaded')
        self.assertNotContains(mathematics_page, 'cells.pdf')
        self.assertContains(mathematics_page, reverse('notes_home'))

        document = NoteDocument.objects.get(original_name='calculus.pdf')
        self.assertContains(mathematics_page, reverse('note_open', args=[document.pk]))
        self.assertContains(mathematics_page, reverse('note_download', args=[document.pk]))
        self.assertContains(mathematics_page, reverse('note_delete', args=[document.pk]))
        stored_name = document.file.name
        self.assertTrue(document.file.storage.exists(stored_name))

        opened = self.client.get(reverse('note_open', args=[document.pk]))
        self.assertEqual(opened.status_code, 200)
        self.assertEqual(opened['Content-Type'], 'application/pdf')
        self.assertIn('inline', opened['Content-Disposition'])
        self.assertEqual(opened['Content-Security-Policy'], 'sandbox')
        self.assertEqual(b''.join(opened.streaming_content), b'%PDF-1.7\nStudy material\n%%EOF')

        downloaded = self.client.get(reverse('note_download', args=[document.pk]))
        self.assertEqual(downloaded.status_code, 200)
        self.assertIn('attachment', downloaded['Content-Disposition'])
        self.assertEqual(b''.join(downloaded.streaming_content), b'%PDF-1.7\nStudy material\n%%EOF')

        confirmation = self.client.get(reverse('note_delete', args=[document.pk]))
        self.assertContains(confirmation, 'Delete this document?')
        with self.captureOnCommitCallbacks(execute=True):
            deleted = self.client.post(
                reverse('note_delete', args=[document.pk])
            )
        self.assertRedirects(deleted, reverse('subject_notes', args=[mathematics.pk]))
        self.assertFalse(document.file.storage.exists(stored_name))
        self.assertFalse(NoteDocument.objects.filter(pk=document.pk).exists())
        self.assertTrue(Subject.objects.filter(pk=mathematics.pk).exists())
        self.assertTrue(NoteDocument.objects.filter(original_name='cells.pdf').exists())

    def test_rename_updates_display_name_without_moving_stored_file(self):
        subject = Subject.objects.create(name='Physics', credits=4, faculty_name='Dr Shah')
        self.upload_to_subject(subject, 'original.pdf')
        document = NoteDocument.objects.get()
        stored_path = document.file.name

        response = self.client.post(
            reverse('note_rename', args=[document.pk]),
            {'display_name': 'Renamed notes.pdf.pdf'},
        )
        self.assertRedirects(response, reverse('subject_notes', args=[subject.pk]))
        document.refresh_from_db()
        self.assertEqual(document.display_name, 'Renamed notes')
        self.assertEqual(document.file.name, stored_path)
        self.assertTrue(document.file.storage.exists(stored_path))

        subject_page = self.client.get(reverse('subject_notes', args=[subject.pk]))
        self.assertContains(subject_page, 'Renamed notes.pdf')
        self.assertNotContains(subject_page, 'Renamed notes.pdf.pdf')

        for invalid_name in ('', '   ', '.pdf', 'Renamed notes.txt'):
            response = self.client.post(
                reverse('note_rename', args=[document.pk]),
                {'display_name': invalid_name},
            )
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context['rename_form'].errors.get('display_name'))
            document.refresh_from_db()
            self.assertEqual(document.display_name, 'Renamed notes')
            self.assertEqual(document.file.name, stored_path)

    def test_note_file_deletion_is_deferred_until_database_commit(self):
        subject = Subject.objects.create(
            name='Systems', credits=4, faculty_name='Dr Shah'
        )
        self.upload_to_subject(subject, 'rollback.pdf')
        document = NoteDocument.objects.get()
        stored_name = document.file.name

        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            document.delete()
        self.assertEqual(len(callbacks), 1)
        self.assertTrue(document.file.storage.exists(stored_name))

    def test_upload_rejects_missing_subject_invalid_extension_bad_signature_and_oversize(self):
        subject = Subject.objects.create(name='Chemistry', credits=4, faculty_name='Dr Bose')
        invalid_uploads = [
            self.pdf_upload('notes.txt'),
            self.pdf_upload('fake.pdf', b'not a PDF'),
            self.pdf_upload('truncated.pdf', b'%PDF-1.7\nincomplete'),
            self.pdf_upload('large.pdf', b'%PDF-' + b'x' * MAX_NOTE_FILE_SIZE),
        ]
        for upload in invalid_uploads:
            response = self.client.post(
                reverse('note_create'),
                {'subject': subject.pk, 'file': upload},
            )
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context['form'].errors.get('file'))

        response = self.client.post(
            reverse('note_create'),
            {'file': self.pdf_upload('unassigned.pdf')},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors.get('subject'))
        self.assertFalse(NoteDocument.objects.exists())

    def test_navigation_removes_study_planner_and_keeps_calendar_and_notes(self):
        response = self.client.get(reverse('dashboard'))
        self.assertNotContains(response, 'Study Planner')
        self.assertNotContains(response, 'timer-reset')
        self.assertContains(response, 'Calendar')
        self.assertContains(response, reverse('notes_home'))
        self.assertNotContains(response, 'data-tooltip="Examinations"')
        self.assertNotContains(response, 'data-tooltip="Resources"')

        response = self.client.get('/study-planner/')
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.client.get('/resources/').status_code, 404)


class ExaminationManagementTests(TestCase):
    def examination_data(self, **overrides):
        data = {
            'name': 'Semester assessment',
            'category': Examination.Category.UNIVERSITY,
            'subject': '',
            'exam_type': Examination.ExamType.THEORY,
            'exam_date': (timezone.localdate() + timedelta(days=2)).isoformat(),
            'start_time': '09:00',
            'end_time': '11:00',
            'total_marks': 100,
            'passing_marks': 40,
        }
        data.update(overrides)
        return data

    def test_university_and_external_exam_creation_and_marks_validation(self):
        subject = Subject.objects.create(name='Physics', credits=4, faculty_name='Dr Shah')
        university = self.client.post(
            reverse('examination_create'),
            self.examination_data(subject=subject.pk),
        )
        self.assertRedirects(university, reverse('examination_dashboard'))
        examination = Examination.objects.get()
        self.assertEqual(examination.subject, subject)
        self.assertEqual(examination.category, Examination.Category.UNIVERSITY)

        external = self.client.post(
            reverse('examination_create'),
            self.examination_data(
                name='Language proficiency',
                category=Examination.Category.EXTERNAL,
                subject='',
                exam_type=Examination.ExamType.OTHER,
            ),
        )
        self.assertRedirects(external, reverse('examination_dashboard'))
        external_exam = Examination.objects.get(name='Language proficiency')
        self.assertIsNone(external_exam.subject)

        invalid = self.client.post(
            reverse('examination_create'),
            self.examination_data(passing_marks=101),
        )
        self.assertEqual(invalid.status_code, 200)
        self.assertIn('passing_marks', invalid.context['form'].errors)
        self.assertEqual(Examination.objects.count(), 2)

    def test_completion_result_calculation_validation_edit_and_delete(self):
        exam_date = timezone.localdate() - timedelta(days=1)
        response = self.client.post(
            reverse('examination_create'),
            self.examination_data(exam_date=exam_date.isoformat()),
        )
        self.assertRedirects(response, reverse('examination_dashboard'))
        examination = Examination.objects.get()

        self.client.post(reverse('examination_complete', args=[examination.pk]))
        examination.refresh_from_db()
        self.assertTrue(examination.completed)
        self.assertEqual(examination.status, 'Completed — Awaiting Results')

        edit_data = self.examination_data(
            name='Updated assessment',
            exam_date=exam_date.isoformat(),
            marks_obtained=75,
            result_date=timezone.localdate().isoformat(),
        )
        updated = self.client.post(
            reverse('examination_edit', args=[examination.pk]),
            edit_data,
        )
        self.assertRedirects(updated, reverse('examination_dashboard'))
        examination.refresh_from_db()
        self.assertEqual(examination.name, 'Updated assessment')
        self.assertEqual(examination.status, 'Result Declared')
        self.assertEqual(str(examination.percentage), '75.0')
        self.assertTrue(examination.passed)
        self.assertEqual(examination.outcome, 'Pass')
        self.assertIsNotNone(examination.result_date)

        invalid_result = self.client.post(
            reverse('examination_edit', args=[examination.pk]),
            self.examination_data(
                name='Updated assessment',
                exam_date=exam_date.isoformat(),
                marks_obtained=101,
            ),
        )
        self.assertEqual(invalid_result.status_code, 200)
        self.assertIn('marks_obtained', invalid_result.context['form'].errors)
        examination.refresh_from_db()
        self.assertEqual(examination.marks_obtained, 75)

        losing_exam = Examination.objects.create(
            name='Failed score',
            category=Examination.Category.EXTERNAL,
            exam_type=Examination.ExamType.OTHER,
            exam_date=exam_date,
            total_marks=100,
            passing_marks=40,
            completed=True,
            marks_obtained=39,
        )
        self.assertFalse(losing_exam.passed)
        self.assertEqual(losing_exam.outcome, 'Fail')

        self.assertContains(
            self.client.get(reverse('examination_delete', args=[examination.pk])),
            'Delete this examination?',
        )
        deleted = self.client.post(
            reverse('examination_delete', args=[examination.pk])
        )
        self.assertRedirects(deleted, reverse('examination_dashboard'))
        self.assertFalse(Examination.objects.filter(pk=examination.pk).exists())

    def test_examination_cannot_be_completed_before_exam_date_and_filters_work(self):
        subject = Subject.objects.create(name='Networks', credits=4, faculty_name='Dr Rao')
        upcoming = Examination.objects.create(
            name='University theory',
            category=Examination.Category.UNIVERSITY,
            subject=subject,
            exam_type=Examination.ExamType.THEORY,
            exam_date=timezone.localdate() + timedelta(days=4),
            total_marks=100,
            passing_marks=40,
        )
        completed = Examination.objects.create(
            name='External viva',
            category=Examination.Category.EXTERNAL,
            exam_type=Examination.ExamType.VIVA,
            exam_date=timezone.localdate() - timedelta(days=2),
            total_marks=50,
            passing_marks=20,
            completed=True,
        )

        response = self.client.post(
            reverse('examination_complete', args=[upcoming.pk])
        )
        self.assertRedirects(response, reverse('examination_dashboard'))
        upcoming.refresh_from_db()
        self.assertFalse(upcoming.completed)

        all_exams = self.client.get(reverse('examination_dashboard'))
        self.assertContains(all_exams, 'University theory')
        self.assertContains(all_exams, 'External viva')
        self.assertEqual(all_exams.context['stats']['upcoming'], 1)
        self.assertEqual(all_exams.context['stats']['awaiting_results'], 1)
        self.assertContains(
            self.client.get(
                reverse('examination_dashboard')
                + '?category=university&subject={}&type=theory&date={}'.format(
                    subject.pk, upcoming.exam_date.isoformat()
                )
            ),
            'University theory',
        )
        filtered = self.client.get(
            reverse('examination_dashboard') + '?category=external&status=completed'
        )
        filtered_history = filtered.context['examinations']
        self.assertEqual(filtered_history.count(), 1)
        self.assertEqual(filtered_history.first(), completed)
        invalid_date_filter = self.client.get(
            reverse('examination_dashboard') + '?date=2026-99-99'
        )
        self.assertEqual(invalid_date_filter.status_code, 200)
        self.assertEqual(invalid_date_filter.context['examinations'].count(), 2)

    def test_dashboard_shows_database_backed_nearest_examination(self):
        nearest = Examination.objects.create(
            name='Nearest exam',
            category=Examination.Category.EXTERNAL,
            exam_type=Examination.ExamType.OTHER,
            exam_date=timezone.localdate() + timedelta(days=1),
            total_marks=100,
            passing_marks=40,
        )
        farther = Examination.objects.create(
            name='Later exam',
            category=Examination.Category.UNIVERSITY,
            exam_type=Examination.ExamType.THEORY,
            exam_date=timezone.localdate() + timedelta(days=3),
            total_marks=100,
            passing_marks=40,
        )
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.context['stats']['upcoming_examinations'], 2)
        self.assertEqual(response.context['nearest_examination'], nearest)
        self.assertContains(response, 'Nearest exam')
        self.assertNotEqual(response.context['nearest_examination'], farther)


class ProgressManagementTests(TestCase):
    def test_progress_statistics_categories_and_chart_data_use_records(self):
        subject = Subject.objects.create(name='Biology', credits=4, faculty_name='Dr Shah')
        Task.objects.create(description='Study', category=Task.Category.ACADEMIC)
        completed_task = Task.objects.create(
            description='Exercise', category=Task.Category.CASUAL, completed=True
        )
        completed_task.completed_at = timezone.now()
        completed_task.save(update_fields=['completed_at'])

        Assignment.objects.create(
            description='Pending report',
            subject=subject,
            deadline=timezone.now(),
        )
        completed_assignment = Assignment.objects.create(
            description='Finished report',
            subject=subject,
            deadline=timezone.now(),
            completed=True,
        )
        completed_assignment.completed_at = timezone.now()
        completed_assignment.save(update_fields=['completed_at'])

        Examination.objects.create(
            name='Scored exam',
            category=Examination.Category.UNIVERSITY,
            subject=subject,
            exam_type=Examination.ExamType.THEORY,
            exam_date=timezone.localdate(),
            total_marks=80,
            passing_marks=32,
            completed=True,
            marks_obtained=60,
        )
        Examination.objects.create(
            name='Upcoming exam',
            category=Examination.Category.EXTERNAL,
            exam_type=Examination.ExamType.OTHER,
            exam_date=timezone.localdate(),
            total_marks=100,
            passing_marks=40,
        )
        Project.objects.create(
            name='Active project',
            status=Project.Status.WORKING,
            deadline=timezone.now(),
        )
        Project.objects.create(
            name='Completed project',
            status=Project.Status.COMPLETED,
            deadline=timezone.now(),
        )

        response = self.client.get(reverse('progress') + '?period=week')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context['stats'],
            {
                'total_tasks': 2,
                'completed_tasks': 1,
                'pending_tasks': 1,
                'personal_tasks': 1,
                'other_tasks': 0,
                'academic_tasks': 1,
                'total_assignments': 2,
                'completed_assignments': 1,
                'pending_assignments': 1,
                'subjects': 1,
                'total_examinations': 2,
                'completed_examinations': 1,
                'average_exam_percentage': Decimal('75.0'),
                'active_projects': 1,
                'completed_projects': 1,
                'active_goals': 0,
                'completed_goals': 0,
                'developing_skills': 0,
                'learning_in_progress': 0,
                'learning_completed': 0,
                'interests': 0,
                'activities': 0,
            },
        )
        self.assertEqual(str(response.context['stats']['average_exam_percentage']), '75.0')
        charts = response.context['charts']
        self.assertEqual(sum(point['count'] for point in charts['weekly_tasks']), 1)
        self.assertEqual(charts['assignment_status']['completed'], 1)
        self.assertEqual(charts['assignment_status']['pending'], 1)
        self.assertEqual(
            {item['label']: item['value'] for item in charts['task_categories']},
            {'Academic': 1, 'Casual': 1, 'Other': 0},
        )
        self.assertEqual(charts['exam_performance'][0]['percentage'], 75)
        self.assertEqual(
            sum(point['tasks'] + point['assignments'] for point in charts['monthly_productivity']),
            2,
        )

    def test_progress_date_filters_and_unconfigured_semester_disclosure(self):
        this_week = timezone.localdate()
        older = this_week - timedelta(days=40)
        current = Task.objects.create(description='Current')
        old = Task.objects.create(description='Old')
        Task.objects.filter(pk=old.pk).update(
            created_at=timezone.make_aware(
                timezone.datetime.combine(older, timezone.datetime.min.time())
            )
        )
        week_response = self.client.get(reverse('progress') + '?period=week')
        self.assertEqual(week_response.context['stats']['total_tasks'], 1)
        month_response = self.client.get(reverse('progress') + '?period=month')
        self.assertEqual(
            month_response.context['stats']['total_tasks'],
            1 if older.month != this_week.month or older.year != this_week.year else 2,
        )
        with self.settings(SEMESTER_START_DATE=None, SEMESTER_END_DATE=None):
            semester = self.client.get(reverse('progress') + '?period=semester')
        self.assertTrue(semester.context['semester_unconfigured'])
        self.assertEqual(semester.context['period_label'], 'All Time')
        self.assertContains(semester, 'Semester dates are not configured')
        self.assertEqual(semester.context['stats']['total_tasks'], 2)
        with self.settings(
            SEMESTER_START_DATE=older,
            SEMESTER_END_DATE=this_week,
        ):
            configured_semester = self.client.get(
                reverse('progress') + '?period=semester'
            )
        self.assertFalse(configured_semester.context['semester_unconfigured'])
        self.assertEqual(configured_semester.context['stats']['total_tasks'], 2)

    def test_achievement_crud_category_filter_and_empty_state(self):
        empty = self.client.get(reverse('progress'))
        self.assertContains(empty, 'No achievements recorded')

        created = self.client.post(
            reverse('achievement_create'),
            {
                'title': 'Completed workshop',
                'description': 'Finished a practical workshop.',
                'category': Achievement.Category.SKILLS,
                'achievement_date': timezone.localdate().isoformat(),
            },
        )
        self.assertRedirects(created, reverse('progress'))
        achievement = Achievement.objects.get()
        self.assertContains(self.client.get(reverse('progress')), 'Completed workshop')
        self.assertNotContains(
            self.client.get(reverse('progress') + '?achievement_category=academic'),
            'Completed workshop',
        )
        self.assertContains(
            self.client.get(reverse('progress') + '?achievement_category=skills'),
            'Completed workshop',
        )

        updated = self.client.post(
            reverse('achievement_edit', args=[achievement.pk]),
            {
                'title': 'Workshop certificate',
                'description': 'Updated description.',
                'category': Achievement.Category.ACADEMIC,
                'achievement_date': timezone.localdate().isoformat(),
            },
        )
        self.assertRedirects(updated, reverse('progress'))
        achievement.refresh_from_db()
        self.assertEqual(achievement.title, 'Workshop certificate')
        self.assertEqual(achievement.category, Achievement.Category.ACADEMIC)

        deleted = self.client.post(
            reverse('achievement_delete', args=[achievement.pk])
        )
        self.assertRedirects(deleted, reverse('progress'))
        self.assertFalse(Achievement.objects.exists())

    def test_empty_progress_renders_real_empty_chart_and_no_fake_metrics(self):
        response = self.client.get(reverse('progress'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['stats']['total_tasks'], 0)
        self.assertIsNone(response.context['stats']['average_exam_percentage'])
        self.assertEqual(response.context['charts']['assignment_status']['completed'], 0)
        self.assertContains(response, 'No examination results in this period.')


class ProjectManagementTests(TestCase):
    def project_data(self, **overrides):
        data = {
            'name': 'Study companion',
            'description': 'A small planning app.',
            'difficulty': Project.Difficulty.MEDIUM,
            'status': Project.Status.PLANNING,
            'project_url': 'https://example.com/study-companion',
        }
        data.update(overrides)
        return data

    def test_project_creation_editing_status_and_deletion(self):
        created = self.client.post(
            reverse('project_create'), self.project_data()
        )
        project = Project.objects.get()
        self.assertRedirects(
            created, reverse('project_detail', args=[project.pk])
        )
        self.assertEqual(project.difficulty, Project.Difficulty.MEDIUM)
        self.assertEqual(project.status, Project.Status.PLANNING)
        self.assertTrue(project.project_url.startswith('https://'))

        invalid = self.client.post(
            reverse('project_edit', args=[project.pk]),
            self.project_data(project_url='javascript:alert(1)'),
        )
        self.assertContains(invalid, 'Enter a valid URL')
        project.refresh_from_db()
        self.assertEqual(project.project_url, 'https://example.com/study-companion')

        edited = self.client.post(
            reverse('project_edit', args=[project.pk]),
            self.project_data(
                name='Revised study companion',
                difficulty=Project.Difficulty.HARD,
                status=Project.Status.WORKING,
                project_url='https://example.com/revised',
            ),
        )
        self.assertRedirects(
            edited, reverse('project_detail', args=[project.pk])
        )
        project.refresh_from_db()
        self.assertEqual(project.name, 'Revised study companion')
        self.assertEqual(project.difficulty, Project.Difficulty.HARD)
        self.assertEqual(project.status, Project.Status.WORKING)

        status_update = self.client.post(
            reverse('project_status', args=[project.pk]),
            {'status': Project.Status.COMPLETED},
        )
        self.assertRedirects(
            status_update, reverse('project_detail', args=[project.pk])
        )
        project.refresh_from_db()
        self.assertEqual(project.status, Project.Status.COMPLETED)

        self.client.get(reverse('project_delete', args=[project.pk]))
        deleted = self.client.post(reverse('project_delete', args=[project.pk]))
        self.assertRedirects(deleted, reverse('projects'))
        self.assertFalse(Project.objects.exists())

    def test_invalid_project_link_is_rejected(self):
        response = self.client.post(
            reverse('project_create'),
            self.project_data(project_url='ftp://example.com/file'),
        )
        self.assertContains(response, 'http:// or https://')
        self.assertFalse(Project.objects.exists())

    def test_checklist_lifecycle_calculates_progress_without_changing_status(self):
        project = Project.objects.create(
            name='Research',
            status=Project.Status.WORKING,
        )
        created = self.client.post(
            reverse('project_task_create', args=[project.pk]),
            {'description': 'Read the paper'},
        )
        item = ProjectTask.objects.get(project=project)
        self.assertRedirects(
            created, reverse('project_detail', args=[project.pk])
        )
        self.assertEqual(project.progress_percentage, 0)
        self.assertEqual(project.pending_tasks, 1)

        completed = self.client.post(
            reverse('project_task_toggle', args=[project.pk, item.pk]),
            {'completed': 'on'},
        )
        self.assertRedirects(
            completed, reverse('project_detail', args=[project.pk])
        )
        project.refresh_from_db()
        item.refresh_from_db()
        self.assertTrue(item.completed)
        self.assertEqual(project.progress_percentage, 100)
        self.assertEqual(project.completed_tasks, 1)
        self.assertEqual(project.status, Project.Status.WORKING)

        self.client.post(
            reverse('project_task_toggle', args=[project.pk, item.pk]), {}
        )
        project.refresh_from_db()
        item.refresh_from_db()
        self.assertFalse(item.completed)
        self.assertEqual(project.progress_percentage, 0)
        self.assertEqual(project.status, Project.Status.WORKING)

        edited = self.client.post(
            reverse('project_task_edit', args=[project.pk, item.pk]),
            {'description': 'Review the paper'},
        )
        self.assertRedirects(
            edited, reverse('project_detail', args=[project.pk])
        )
        item.refresh_from_db()
        self.assertEqual(item.description, 'Review the paper')

        self.client.get(
            reverse('project_task_delete', args=[project.pk, item.pk])
        )
        deleted = self.client.post(
            reverse('project_task_delete', args=[project.pk, item.pk])
        )
        self.assertRedirects(
            deleted, reverse('project_detail', args=[project.pk])
        )
        self.assertFalse(ProjectTask.objects.exists())

        ProjectTask.objects.create(project=project, description='Cascade test')
        self.client.post(reverse('project_delete', args=[project.pk]))
        self.assertFalse(ProjectTask.objects.exists())

    def test_project_search_status_filter_counts_and_dashboard(self):
        planning = Project.objects.create(
            name='Alpha report', status=Project.Status.PLANNING
        )
        working = Project.objects.create(
            name='Alpha prototype',
            status=Project.Status.WORKING,
            deadline=timezone.now() + timedelta(days=1),
        )
        completed = Project.objects.create(
            name='Beta archive', status=Project.Status.COMPLETED
        )
        ProjectTask.objects.create(
            project=working, description='Build screen', completed=True
        )
        ProjectTask.objects.create(project=working, description='Write notes')

        filtered = self.client.get(
            reverse('projects') + '?q=alpha&status=working'
        )
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual(
            [item.pk for item in filtered.context['projects']], [working.pk]
        )
        self.assertEqual(
            filtered.context['status_counts'],
            {'planning': 1, 'working': 1, 'completed': 1},
        )
        self.assertContains(filtered, '50%')
        self.assertContains(
            filtered,
            f'href="{reverse("projects")}" class="dock-item active"',
        )

        dashboard = self.client.get(reverse('dashboard'))
        self.assertEqual(dashboard.context['stats']['projects'], 2)
        self.assertContains(dashboard, 'Alpha prototype')
        self.assertNotContains(dashboard, 'Beta archive')

        card_status_update = self.client.post(
            reverse('project_status', args=[planning.pk]),
            {
                'status': Project.Status.WORKING,
                'next': reverse('projects') + '?q=alpha',
            },
        )
        self.assertRedirects(
            card_status_update, reverse('projects') + '?q=alpha'
        )
        planning.refresh_from_db()
        self.assertEqual(planning.status, Project.Status.WORKING)
        self.assertEqual(
            self.client.get(reverse('projects')).status_code, 200
        )
        self.assertNotEqual(planning.pk, completed.pk)

    def test_projects_empty_state(self):
        response = self.client.get(reverse('projects'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No projects yet')


class CalendarManagementTests(TestCase):
    def event_data(self, **overrides):
        data = {
            'name': 'Study group',
            'description': 'Review the weekly material.',
            'category': CalendarEvent.Category.PERSONAL,
            'date': '2027-01-15',
            'start_time': '09:00',
            'end_time': '10:00',
            'all_day': '',
            'location': 'Library',
            'link': 'https://example.com/study',
        }
        data.update(overrides)
        return data

    def test_month_week_and_day_navigation_and_multiple_same_day_events(self):
        event_date = date(2027, 1, 15)
        CalendarEvent.objects.create(
            name='Study group',
            category=CalendarEvent.Category.PERSONAL,
            date=event_date,
            start_time=time(9),
            end_time=time(10),
        )
        CalendarEvent.objects.create(
            name='Project review',
            category=CalendarEvent.Category.PROJECT,
            date=event_date,
            all_day=True,
        )

        month = self.client.get(
            reverse('calendar'), {'view': 'month', 'date': '2027-01-15'}
        )
        self.assertEqual(month.status_code, 200)
        self.assertEqual(month.context['heading'], 'January 2027')
        self.assertEqual(
            month.context['previous_url'],
            reverse('calendar') + '?view=month&date=2026-12-15',
        )
        self.assertEqual(
            month.context['next_url'],
            reverse('calendar') + '?view=month&date=2027-02-15',
        )
        same_day = [
            day
            for week in month.context['weeks']
            for day in week
            if day['date'] == event_date
        ][0]
        self.assertEqual(len(same_day['items']), 2)
        self.assertContains(month, 'Study group')
        self.assertContains(month, 'Project review')

        week = self.client.get(
            reverse('calendar'), {'view': 'week', 'date': '2027-01-15'}
        )
        self.assertEqual(len(week.context['days']), 7)
        self.assertEqual(week.context['days'][4]['date'], event_date)
        self.assertIn('date=2027-01-08', week.context['previous_url'])
        self.assertIn('date=2027-01-22', week.context['next_url'])

        day = self.client.get(
            reverse('calendar'), {'view': 'day', 'date': '2027-01-15'}
        )
        self.assertEqual(day.context['heading'], 'Friday, January 15, 2027')
        self.assertEqual(len(day.context['days'][0]['items']), 2)
        self.assertIn('date=2027-01-14', day.context['previous_url'])
        self.assertIn('date=2027-01-16', day.context['next_url'])

    def test_event_create_edit_delete_and_all_day_time_handling(self):
        response = self.client.post(
            reverse('calendar_event_create'),
            self.event_data(
                all_day='on',
                start_time='09:00',
                end_time='10:00',
            ),
        )
        event = CalendarEvent.objects.get()
        self.assertRedirects(
            response,
            reverse('calendar') + '?view=day&date=2027-01-15&category=personal',
        )
        self.assertTrue(event.all_day)
        self.assertIsNone(event.start_time)
        self.assertIsNone(event.end_time)
        self.assertEqual(event.link, 'https://example.com/study')

        detail = self.client.get(
            reverse('calendar_event_detail', args=[event.pk])
        )
        self.assertContains(detail, 'All day')
        self.assertContains(detail, 'Open event link')

        edited = self.client.post(
            reverse('calendar_event_edit', args=[event.pk]),
            self.event_data(
                name='Revised study group',
                category=CalendarEvent.Category.ACADEMIC,
                date='2027-01-16',
                all_day='',
                start_time='13:00',
                end_time='14:00',
            ),
        )
        self.assertRedirects(
            edited,
            reverse('calendar') + '?view=day&date=2027-01-16&category=academic',
        )
        event.refresh_from_db()
        self.assertEqual(event.name, 'Revised study group')
        self.assertFalse(event.all_day)
        self.assertEqual(event.start_time, time(13))

        self.client.get(reverse('calendar_event_delete', args=[event.pk]))
        deleted = self.client.post(
            reverse('calendar_event_delete', args=[event.pk])
        )
        self.assertRedirects(deleted, reverse('calendar'))
        self.assertFalse(CalendarEvent.objects.exists())

    def test_event_time_and_link_validation(self):
        invalid_time = self.client.post(
            reverse('calendar_event_create'),
            self.event_data(start_time='10:00', end_time='09:00'),
        )
        self.assertEqual(invalid_time.status_code, 200)
        self.assertIn('end_time', invalid_time.context['form'].errors)

        end_without_start = self.client.post(
            reverse('calendar_event_create'),
            self.event_data(start_time='', end_time='10:00'),
        )
        self.assertIn('start_time', end_without_start.context['form'].errors)

        invalid_link = self.client.post(
            reverse('calendar_event_create'),
            self.event_data(link='ftp://example.com/study'),
        )
        self.assertIn('link', invalid_link.context['form'].errors)
        self.assertFalse(CalendarEvent.objects.exists())

        invalid_date = self.client.post(
            reverse('calendar_event_create'),
            self.event_data(date='not-a-date'),
        )
        self.assertIn('date', invalid_date.context['form'].errors)
        self.assertFalse(CalendarEvent.objects.exists())

    def test_calendar_search_and_category_filters_use_actual_records(self):
        event_date = date(2027, 1, 15)
        CalendarEvent.objects.create(
            name='Study planning',
            category=CalendarEvent.Category.PERSONAL,
            date=event_date,
        )
        CalendarEvent.objects.create(
            name='Study presentation',
            category=CalendarEvent.Category.ACADEMIC,
            date=event_date,
        )
        CalendarEvent.objects.create(
            name='Other event',
            category=CalendarEvent.Category.OTHER,
            date=event_date,
        )

        filtered = self.client.get(
            reverse('calendar'),
            {
                'view': 'day',
                'date': event_date.isoformat(),
                'q': 'planning',
                'category': 'personal',
            },
        )
        self.assertEqual(
            [item.title for item in filtered.context['days'][0]['items']],
            ['Study planning'],
        )
        self.assertContains(filtered, 'All Events')
        self.assertContains(filtered, 'Assignments')

        academic = self.client.get(
            reverse('calendar'),
            {
                'view': 'day',
                'date': event_date.isoformat(),
                'category': 'academic',
            },
        )
        self.assertEqual(
            [item.title for item in academic.context['days'][0]['items']],
            ['Study presentation'],
        )

    def test_lecture_requires_subject_and_supports_create_edit_delete(self):
        response = self.client.get(reverse('lecture_create'))
        self.assertRedirects(response, reverse('subject_create'))
        self.assertContains(
            self.client.get(reverse('calendar_timetable')),
            'Create a subject first',
        )

        subject = Subject.objects.create(
            name='Algorithms', credits=4, faculty_name='Dr Rao'
        )
        lecture_data = {
            'subject': subject.pk,
            'day_of_week': Lecture.DayOfWeek.WEDNESDAY,
            'lecture_number': 2,
            'start_time': '09:30',
            'end_time': '10:30',
            'room': 'Room 14',
        }
        invalid = self.client.post(
            reverse('lecture_create'),
            {**lecture_data, 'end_time': '09:00'},
        )
        self.assertIn('end_time', invalid.context['form'].errors)
        self.assertFalse(Lecture.objects.exists())

        created = self.client.post(reverse('lecture_create'), lecture_data)
        lecture = Lecture.objects.get()
        self.assertRedirects(created, reverse('calendar_timetable'))
        self.assertEqual(lecture.day_of_week, Lecture.DayOfWeek.WEDNESDAY)
        self.assertEqual(lecture.start_time, time(9, 30))
        self.assertEqual(lecture.room, 'Room 14')

        second = self.client.post(
            reverse('lecture_create'),
            {**lecture_data, 'lecture_number': 3, 'start_time': '11:00', 'end_time': '12:00'},
        )
        self.assertRedirects(second, reverse('calendar_timetable'))
        self.assertEqual(Lecture.objects.count(), 2)

        edited = self.client.post(
            reverse('lecture_edit', args=[lecture.pk]),
            {**lecture_data, 'day_of_week': Lecture.DayOfWeek.FRIDAY, 'room': 'Lab 2'},
        )
        self.assertRedirects(edited, reverse('calendar_timetable'))
        lecture.refresh_from_db()
        self.assertEqual(lecture.day_of_week, Lecture.DayOfWeek.FRIDAY)
        self.assertEqual(lecture.room, 'Lab 2')
        self.assertContains(
            self.client.get(reverse('calendar_timetable')),
            'Algorithms',
        )

        self.client.get(reverse('lecture_delete', args=[lecture.pk]))
        deleted = self.client.post(reverse('lecture_delete', args=[lecture.pk]))
        self.assertRedirects(deleted, reverse('calendar_timetable'))
        self.assertEqual(Lecture.objects.count(), 1)

    def test_weekly_lecture_occurs_on_matching_month_and_week_dates(self):
        subject = Subject.objects.create(
            name='Networks', credits=4, faculty_name='Dr Shah'
        )
        lecture = Lecture.objects.create(
            subject=subject,
            lecture_number=1,
            day_of_week=Lecture.DayOfWeek.SATURDAY,
            start_time=time(9),
            end_time=time(10),
            room='Lab 1',
        )

        month = self.client.get(
            reverse('calendar'), {'view': 'month', 'date': '2027-01-15'}
        )
        occurrences = [
            item
            for week in month.context['weeks']
            for day in week
            for item in day['items']
            if item.kind == 'lecture'
        ]
        self.assertEqual(len(occurrences), 5)
        self.assertEqual(Lecture.objects.count(), 1)
        self.assertTrue(
            all(item.event_date.weekday() == Lecture.DayOfWeek.SATURDAY for item in occurrences)
        )
        self.assertEqual(occurrences[0].location, 'Lab 1')
        self.assertEqual(occurrences[0].start_at.utcoffset(), timedelta(hours=5, minutes=30))

        week = self.client.get(
            reverse('calendar'), {'view': 'week', 'date': '2027-01-15'}
        )
        saturday = next(day for day in week.context['days'] if day['date'].weekday() == 5)
        self.assertEqual(len(saturday['timed_items']), 1)
        self.assertEqual(saturday['timed_items'][0].url, reverse('lecture_edit', args=[lecture.pk]))
        timetable = self.client.get(reverse('calendar_timetable'))
        self.assertContains(timetable, 'Saturday')
        self.assertContains(timetable, 'Lab 1')

    def test_assignments_and_project_deadlines_link_to_original_records(self):
        subject = Subject.objects.create(
            name='Databases', credits=4, faculty_name='Dr Roy'
        )
        target_date = timezone.localdate() + timedelta(days=5)
        assignment_deadline = timezone.make_aware(
            datetime.combine(target_date, time(11)),
            timezone.get_current_timezone(),
        )
        assignment = Assignment.objects.create(
            description='Submit schema',
            subject=subject,
            deadline=assignment_deadline,
            completed=True,
        )
        project_deadline = timezone.make_aware(
            datetime.combine(target_date, time(13)),
            timezone.get_current_timezone(),
        )
        project = Project.objects.create(
            name='Database migration',
            deadline=project_deadline,
        )
        Project.objects.create(name='Unscheduled project')
        Task.objects.create(description='Do not put this on the calendar')
        CalendarEvent.objects.create(
            name='Manual academic event',
            category=CalendarEvent.Category.ACADEMIC,
            date=target_date,
            all_day=True,
        )

        day = self.client.get(
            reverse('calendar'),
            {'view': 'day', 'date': target_date.isoformat()},
        )
        items = day.context['days'][0]['items']
        by_kind = {item.kind: item for item in items}
        self.assertEqual(set(by_kind), {'event', 'assignment', 'project'})
        self.assertTrue(by_kind['assignment'].completed)
        self.assertEqual(
            by_kind['assignment'].url,
            reverse('assignment_edit', args=[assignment.pk]),
        )
        self.assertEqual(
            by_kind['project'].url,
            reverse('project_detail', args=[project.pk]),
        )
        self.assertEqual(CalendarEvent.objects.count(), 1)
        self.assertNotIn(
            'Do not put this on the calendar',
            [item.title for item in items],
        )

    def test_notification_preferences_persist_and_feed_uses_local_times(self):
        preferences = NotificationPreference.load()
        disabled = self.client.get(reverse('calendar_notification_feed'))
        self.assertFalse(disabled.json()['enabled'])

        saved = self.client.post(
            reverse('calendar_notification_settings'),
            {'enabled': 'on', 'reminder_minutes': 15},
        )
        self.assertRedirects(saved, reverse('calendar'))
        preferences.refresh_from_db()
        self.assertTrue(preferences.enabled)
        self.assertEqual(preferences.reminder_minutes, 15)

        upcoming = timezone.localtime() + timedelta(minutes=20)
        CalendarEvent.objects.create(
            name='Notification test event',
            category=CalendarEvent.Category.PERSONAL,
            date=upcoming.date(),
            start_time=upcoming.time().replace(second=0, microsecond=0),
        )
        feed = self.client.get(reverse('calendar_notification_feed')).json()
        self.assertTrue(feed['enabled'])
        item = next(
            item for item in feed['items']
            if item['title'] == 'Notification test event'
        )
        self.assertIn('+05:30', item['start_at'])
        self.assertIn('+05:30', item['reminder_at'])

        page = self.client.get(reverse('calendar'))
        self.assertContains(page, 'request-calendar-notification')
        self.assertContains(page, 'Notifications run only while this page is open')

        disabled_again = self.client.post(
            reverse('calendar_notification_settings'),
            {'reminder_minutes': 5},
        )
        self.assertRedirects(disabled_again, reverse('calendar'))
        preferences.refresh_from_db()
        self.assertFalse(preferences.enabled)
        self.assertEqual(preferences.reminder_minutes, 5)

    def test_dashboard_shows_recurrences_events_and_nearest_activity(self):
        subject = Subject.objects.create(
            name='Operating Systems', credits=4, faculty_name='Dr Das'
        )
        tomorrow = timezone.localdate() + timedelta(days=1)
        event = CalendarEvent.objects.create(
            name='Morning review',
            category=CalendarEvent.Category.PERSONAL,
            date=tomorrow,
            start_time=time(8),
        )
        Lecture.objects.create(
            subject=subject,
            lecture_number=1,
            day_of_week=tomorrow.weekday(),
            start_time=time(9),
            end_time=time(10),
        )
        Assignment.objects.create(
            description='Submit lab',
            subject=subject,
            deadline=timezone.make_aware(
                datetime.combine(tomorrow, time(11)),
                timezone.get_current_timezone(),
            ),
        )

        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['nearest_activity'].title, event.name)
        self.assertEqual(response.context['upcoming_calendar_events'][0].title, event.name)
        self.assertEqual(response.context['lectures'][0].subject_name, subject.name)
        self.assertContains(response, 'Morning review')
        self.assertContains(response, 'Submit lab')


class PersonalDevelopmentTests(TestCase):
    def test_goal_checklist_progress_status_and_crud(self):
        create_url = reverse('personal_goal_create')
        created = self.client.post(
            create_url,
            {
                'name': 'Learn Spanish',
                'description': 'Build a regular learning habit.',
                'category': PersonalGoal.Category.PERSONAL,
                'target_date': '',
                'status': PersonalGoal.Status.NOT_STARTED,
            },
        )
        goal = PersonalGoal.objects.get()
        self.assertRedirects(
            created,
            reverse('personal_development') + '?section=goals',
        )
        self.assertEqual(goal.checklist_percentage, 0)

        self.client.post(
            reverse('goal_checklist_create', args=[goal.pk]),
            {'description': 'Complete the first lesson'},
        )
        item = GoalChecklistItem.objects.get(goal=goal)
        self.client.post(
            reverse('goal_checklist_create', args=[goal.pk]),
            {'description': 'Practice vocabulary'},
        )
        self.assertEqual(goal.checklist_total, 2)

        completed = self.client.post(
            reverse('goal_checklist_toggle', args=[goal.pk, item.pk]),
            {'completed': 'on'},
        )
        self.assertRedirects(
            completed,
            reverse('personal_goal_detail', args=[goal.pk]),
        )
        goal.refresh_from_db()
        item.refresh_from_db()
        self.assertTrue(item.completed)
        self.assertEqual(goal.checklist_percentage, 50)
        self.assertEqual(goal.status, PersonalGoal.Status.NOT_STARTED)

        self.client.post(
            reverse('goal_checklist_toggle', args=[goal.pk, item.pk]),
            {},
        )
        goal.refresh_from_db()
        item.refresh_from_db()
        self.assertFalse(item.completed)
        self.assertEqual(goal.checklist_percentage, 0)

        edited_item = self.client.post(
            reverse('goal_checklist_edit', args=[goal.pk, item.pk]),
            {'description': 'Finish the first lesson'},
        )
        self.assertRedirects(
            edited_item,
            reverse('personal_goal_detail', args=[goal.pk]),
        )
        item.refresh_from_db()
        self.assertEqual(item.description, 'Finish the first lesson')

        self.client.post(
            reverse('personal_goal_complete', args=[goal.pk])
        )
        goal.refresh_from_db()
        self.assertEqual(goal.status, PersonalGoal.Status.COMPLETED)
        self.assertContains(
            self.client.get(reverse('personal_goal_detail', args=[goal.pk])),
            '0%',
        )

        goal_update = self.client.post(
            reverse('personal_goal_edit', args=[goal.pk]),
            {
                'name': 'Conversational Spanish',
                'description': 'Updated goal.',
                'category': PersonalGoal.Category.CAREER,
                'target_date': '2027-06-01',
                'status': PersonalGoal.Status.IN_PROGRESS,
            },
        )
        self.assertRedirects(
            goal_update,
            reverse('personal_development') + '?section=goals',
        )
        goal.refresh_from_db()
        self.assertEqual(goal.name, 'Conversational Spanish')
        self.assertEqual(goal.status, PersonalGoal.Status.IN_PROGRESS)
        self.assertEqual(goal.checklist_items.count(), 2)

        delete_url = reverse('personal_goal_delete', args=[goal.pk])
        self.assertContains(self.client.get(delete_url), 'Confirm deletion')
        deleted = self.client.post(delete_url)
        self.assertRedirects(
            deleted,
            reverse('personal_development') + '?section=goals',
        )
        self.assertFalse(PersonalGoal.objects.exists())
        self.assertFalse(GoalChecklistItem.objects.exists())

    def test_goal_category_and_status_filters_use_saved_records(self):
        PersonalGoal.objects.create(
            name='Health goal',
            category=PersonalGoal.Category.HEALTH,
            status=PersonalGoal.Status.IN_PROGRESS,
        )
        PersonalGoal.objects.create(
            name='Career goal',
            category=PersonalGoal.Category.CAREER,
            status=PersonalGoal.Status.COMPLETED,
        )
        filtered = self.client.get(
            reverse('personal_development'),
            {
                'section': 'goals',
                'category': PersonalGoal.Category.HEALTH,
                'status': PersonalGoal.Status.IN_PROGRESS,
            },
        )
        self.assertEqual(
            [goal.name for goal in filtered.context['records']],
            ['Health goal'],
        )

    def test_skills_learning_interests_and_activities_crud_and_filters(self):
        skill_data = {
            'name': 'Spanish',
            'category': 'Languages',
            'current_proficiency': Skill.Proficiency.BEGINNER,
            'target_proficiency': Skill.Proficiency.ADVANCED,
            'notes': 'Practice weekly.',
            'status': Skill.Status.IN_PROGRESS,
        }
        created_skill = self.client.post(
            reverse('skill_create'), skill_data
        )
        skill = Skill.objects.get()
        self.assertRedirects(
            created_skill,
            reverse('personal_development') + '?section=skills',
        )
        self.assertContains(
            self.client.get(
                reverse('personal_development') + '?section=skills&category=Languages&status=in_progress'
            ),
            'Spanish',
        )
        edited_skill = self.client.post(
            reverse('skill_edit', args=[skill.pk]),
            {**skill_data, 'current_proficiency': Skill.Proficiency.INTERMEDIATE},
        )
        self.assertRedirects(
            edited_skill,
            reverse('personal_development') + '?section=skills',
        )
        skill.refresh_from_db()
        self.assertEqual(
            skill.current_proficiency,
            Skill.Proficiency.INTERMEDIATE,
        )
        self.client.post(reverse('skill_delete', args=[skill.pk]))
        self.assertFalse(Skill.objects.exists())

        learning_data = {
            'title': 'Photography fundamentals',
            'category': 'Photography',
            'platform': 'Open course',
            'start_date': '2026-12-01',
            'target_completion_date': '2027-01-01',
            'status': LearningActivity.Status.IN_PROGRESS,
            'external_link': 'https://example.com/course',
        }
        learning_created = self.client.post(
            reverse('learning_create'), learning_data
        )
        learning = LearningActivity.objects.get()
        self.assertRedirects(
            learning_created,
            reverse('personal_development') + '?section=learning',
        )
        self.assertContains(
            self.client.get(
                reverse('personal_development')
                + '?section=learning&category=Photography&status=in_progress'
            ),
            'Photography fundamentals',
        )
        invalid_learning = self.client.post(
            reverse('learning_edit', args=[learning.pk]),
            {
                **learning_data,
                'target_completion_date': '2026-11-30',
            },
        )
        self.assertEqual(invalid_learning.status_code, 200)
        self.assertIn(
            'target_completion_date',
            invalid_learning.context['form'].errors,
        )
        completed_learning = self.client.post(
            reverse('learning_edit', args=[learning.pk]),
            {**learning_data, 'status': LearningActivity.Status.COMPLETED},
        )
        self.assertRedirects(
            completed_learning,
            reverse('personal_development') + '?section=learning',
        )
        learning.refresh_from_db()
        self.assertEqual(
            learning.status,
            LearningActivity.Status.COMPLETED,
        )
        self.client.post(reverse('learning_delete', args=[learning.pk]))
        self.assertFalse(LearningActivity.objects.exists())

        interest_data = {
            'name': '3D modelling',
            'category': 'Creative',
            'description': 'Explore digital sculpting.',
            'notes': 'Try a beginner project.',
            'link': 'https://example.com/models',
        }
        interest_created = self.client.post(
            reverse('interest_create'), interest_data
        )
        interest = Interest.objects.get()
        self.assertRedirects(
            interest_created,
            reverse('personal_development') + '?section=interests',
        )
        self.assertContains(
            self.client.get(
                reverse('personal_development')
                + '?section=interests&category=Creative'
            ),
            '3D modelling',
        )
        self.client.post(
            reverse('interest_edit', args=[interest.pk]),
            {**interest_data, 'name': 'Digital modelling'},
        )
        interest.refresh_from_db()
        self.assertEqual(interest.name, 'Digital modelling')
        self.client.post(reverse('interest_delete', args=[interest.pk]))
        self.assertFalse(Interest.objects.exists())

        activity_data = {
            'name': 'Community workshop',
            'category': 'Volunteering',
            'date': '2026-12-20',
            'description': 'Helped facilitate the workshop.',
            'role': 'Volunteer',
            'related_link': 'https://example.com/workshop',
        }
        activity_created = self.client.post(
            reverse('personal_activity_create'), activity_data
        )
        activity = PersonalActivity.objects.get()
        self.assertRedirects(
            activity_created,
            reverse('personal_development') + '?section=activities',
        )
        self.assertContains(
            self.client.get(
                reverse('personal_development')
                + '?section=activities&category=Volunteering'
            ),
            'Community workshop',
        )
        self.client.post(
            reverse('personal_activity_edit', args=[activity.pk]),
            {**activity_data, 'role': 'Workshop facilitator'},
        )
        activity.refresh_from_db()
        self.assertEqual(activity.role, 'Workshop facilitator')
        self.client.post(
            reverse('personal_activity_delete', args=[activity.pk])
        )
        self.assertFalse(PersonalActivity.objects.exists())

    def test_activity_history_is_date_ordered_and_category_filtered(self):
        older = PersonalActivity.objects.create(
            name='First workshop',
            category='Volunteering',
            date=timezone.localdate() - timedelta(days=2),
        )
        newer = PersonalActivity.objects.create(
            name='Second workshop',
            category='Volunteering',
            date=timezone.localdate(),
        )
        PersonalActivity.objects.create(
            name='Personal event',
            category='Personal',
            date=timezone.localdate(),
        )
        response = self.client.get(
            reverse('personal_development')
            + '?section=activities&category=Volunteering'
        )
        self.assertEqual(
            [activity.pk for activity in response.context['records']],
            [newer.pk, older.pk],
        )

    def test_personal_development_progress_metrics_and_time_filters(self):
        PersonalGoal.objects.create(
            name='Active goal',
            category=PersonalGoal.Category.ACADEMIC,
            status=PersonalGoal.Status.IN_PROGRESS,
        )
        PersonalGoal.objects.create(
            name='Completed goal',
            category=PersonalGoal.Category.HEALTH,
            status=PersonalGoal.Status.COMPLETED,
        )
        Skill.objects.create(
            name='Drawing',
            category='Creative',
            status=Skill.Status.IN_PROGRESS,
        )
        LearningActivity.objects.create(
            title='Language course',
            category='Language',
            start_date=timezone.localdate(),
            status=LearningActivity.Status.IN_PROGRESS,
        )
        LearningActivity.objects.create(
            title='Completed course',
            category='Technology',
            start_date=timezone.localdate(),
            status=LearningActivity.Status.COMPLETED,
        )
        Interest.objects.create(name='Photography', category='Creative')
        PersonalActivity.objects.create(
            name='University event',
            category='Extracurricular',
            date=timezone.localdate(),
        )

        response = self.client.get(
            reverse('progress') + '?period=week'
        )
        self.assertEqual(
            {
                key: response.context['stats'][key]
                for key in (
                    'active_goals',
                    'completed_goals',
                    'developing_skills',
                    'learning_in_progress',
                    'learning_completed',
                    'interests',
                    'activities',
                )
            },
            {
                'active_goals': 1,
                'completed_goals': 1,
                'developing_skills': 1,
                'learning_in_progress': 1,
                'learning_completed': 1,
                'interests': 1,
                'activities': 1,
            },
        )
        self.assertContains(response, 'Manage personal development')
        self.assertContains(response, 'Active goals')

        old_date = timezone.localdate() - timedelta(days=60)
        PersonalGoal.objects.filter(name='Active goal').update(
            created_at=timezone.make_aware(datetime.combine(old_date, time.min))
        )
        Skill.objects.filter(name='Drawing').update(
            created_at=timezone.make_aware(datetime.combine(old_date, time.min))
        )
        LearningActivity.objects.filter(title='Language course').update(
            start_date=old_date
        )
        Interest.objects.filter(name='Photography').update(
            created_at=timezone.make_aware(datetime.combine(old_date, time.min))
        )
        PersonalActivity.objects.filter(name='University event').update(
            date=old_date
        )
        recent = self.client.get(reverse('progress') + '?period=month')
        self.assertEqual(recent.context['stats']['active_goals'], 0)
        self.assertEqual(recent.context['stats']['developing_skills'], 0)
        self.assertEqual(recent.context['stats']['learning_in_progress'], 0)
        self.assertEqual(recent.context['stats']['interests'], 0)
        self.assertEqual(recent.context['stats']['activities'], 0)

    def test_personal_sections_have_real_empty_states_and_invalid_links_fail(self):
        for section in ('goals', 'skills', 'learning', 'interests', 'activities'):
            response = self.client.get(
                reverse('personal_development') + f'?section={section}'
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.context['records'].count(), 0)
            self.assertContains(response, 'Nothing is prefilled')

        bad_learning = self.client.post(
            reverse('learning_create'),
            {
                'title': 'Unsafe link',
                'category': 'Technology',
                'start_date': '2026-12-01',
                'target_completion_date': '',
                'status': LearningActivity.Status.NOT_STARTED,
                'platform': '',
                'external_link': 'ftp://example.com/course',
            },
        )
        self.assertEqual(bad_learning.status_code, 200)
        self.assertIn('external_link', bad_learning.context['form'].errors)
        self.assertFalse(LearningActivity.objects.exists())
