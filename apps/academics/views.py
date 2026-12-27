from django.contrib import messages
from django.db.models import Count, Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import (
    AchievementForm,
    AssignmentForm,
    ExaminationForm,
    NoteDocumentForm,
    NoteRenameForm,
    ProjectForm,
    ProjectStatusForm,
    ProjectTaskForm,
    SubjectForm,
    TaskForm,
)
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
from .progress import build_progress_context
from apps.dashboard.models import ApplicationSettings


def subject_list(request):
    return render(request, 'academics/subject_list.html', {'subjects': Subject.objects.all()})


def _form_page(request, form_class, template, title, instance=None, success_url=None):
    form = form_class(request.POST or None, instance=instance)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'{title} saved.')
        return redirect(success_url)
    return render(request, 'academics/form.html', {'form': form, 'title': title, 'cancel_url': success_url})


def subject_create(request):
    return _form_page(request, SubjectForm, 'academics/form.html', 'Add subject', success_url='subject_list')


def subject_edit(request, pk):
    return _form_page(request, SubjectForm, 'academics/form.html', 'Edit subject', get_object_or_404(Subject, pk=pk), 'subject_list')


def subject_delete(request, pk):
    return _delete_page(request, Subject, pk, 'subject_list', 'subject')


def notes_home(request):
    subjects = Subject.objects.annotate(document_count=Count('documents'))
    return render(request, 'academics/notes_home.html', {'subjects': subjects})


def subject_notes(request, subject_id):
    subject = get_object_or_404(Subject, pk=subject_id)
    return render(
        request,
        'academics/subject_notes.html',
        {
            'subject': subject,
            'documents': subject.documents.all(),
            'rename_form': None,
            'renaming_document_id': None,
        },
    )


def note_create(request):
    if not Subject.objects.exists():
        messages.info(request, 'Create a subject before uploading notes.')
        return redirect('subject_create')

    initial = {}
    subject_id = request.GET.get('subject', '')
    if subject_id.isdigit() and Subject.objects.filter(pk=subject_id).exists():
        initial['subject'] = subject_id

    form = NoteDocumentForm(request.POST or None, request.FILES or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        document = form.save()
        messages.success(request, 'PDF uploaded.')
        return redirect('subject_notes', subject_id=document.subject_id)
    return render(request, 'academics/note_form.html', {'form': form})


def note_open(request, pk):
    document = get_object_or_404(NoteDocument, pk=pk)
    response = FileResponse(
        document.file.open('rb'),
        content_type='application/pdf',
        filename=document.original_name,
    )
    response['X-Content-Type-Options'] = 'nosniff'
    response['Content-Security-Policy'] = 'sandbox'
    return response


def note_download(request, pk):
    document = get_object_or_404(NoteDocument, pk=pk)
    response = FileResponse(
        document.file.open('rb'),
        as_attachment=True,
        content_type='application/pdf',
        filename=document.original_name,
    )
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@require_POST
def note_rename(request, pk):
    document = get_object_or_404(NoteDocument, pk=pk)
    form = NoteRenameForm(request.POST, document=document)
    if form.is_valid():
        document.display_name = form.cleaned_data['display_name']
        document.save(update_fields=['display_name'])
        messages.success(request, 'Document renamed.')
        return redirect('subject_notes', subject_id=document.subject_id)

    subject = document.subject
    return render(
        request,
        'academics/subject_notes.html',
        {
            'subject': subject,
            'documents': subject.documents.all(),
            'rename_form': form,
            'renaming_document_id': document.pk,
        },
    )


def note_delete(request, pk):
    document = get_object_or_404(NoteDocument, pk=pk)
    subject = document.subject
    if request.method == 'POST':
        document.delete()
        messages.success(request, 'Document deleted.')
        return redirect('subject_notes', subject_id=subject.pk)
    return render(
        request,
        'academics/note_confirm_delete.html',
        {'document': document, 'subject': subject},
    )


def examination_dashboard(request):
    today = timezone.localdate()
    all_examinations = Examination.objects.select_related('subject')
    upcoming = all_examinations.filter(completed=False, exam_date__gte=today)
    awaiting_results = all_examinations.filter(completed=True, marks_obtained__isnull=True)
    results_declared = all_examinations.filter(marks_obtained__isnull=False)

    history = all_examinations
    category = request.GET.get('category', '')
    if category in Examination.Category.values:
        history = history.filter(category=category)
    else:
        category = ''

    status = request.GET.get('status', 'all')
    if status == 'upcoming':
        history = history.filter(completed=False, exam_date__gte=today)
    elif status == 'completed':
        history = history.filter(completed=True, marks_obtained__isnull=True)
    elif status == 'results':
        history = history.filter(marks_obtained__isnull=False)
    else:
        status = 'all'

    subject_id = request.GET.get('subject', '')
    if subject_id.isdigit():
        history = history.filter(subject_id=subject_id)
    else:
        subject_id = ''

    exam_type = request.GET.get('type', '')
    if exam_type in Examination.ExamType.values:
        history = history.filter(exam_type=exam_type)
    else:
        exam_type = ''

    exam_date = request.GET.get('date', '')
    try:
        parsed_date = parse_date(exam_date) if exam_date else None
    except ValueError:
        parsed_date = None
    if not parsed_date:
        exam_date = ''
    if parsed_date:
        history = history.filter(exam_date=parsed_date)

    declared_scores = [
        examination.percentage for examination in results_declared
        if examination.percentage is not None
    ]
    average = (
        sum(declared_scores) / len(declared_scores)
        if declared_scores
        else None
    )
    context = {
        'upcoming_examinations': upcoming[:5],
        'awaiting_results': awaiting_results,
        'results_declared': results_declared,
        'examinations': history,
        'subjects': Subject.objects.all(),
        'categories': Examination.Category.choices,
        'exam_types': Examination.ExamType.choices,
        'selected_category': category,
        'selected_status': status,
        'selected_subject': subject_id,
        'selected_type': exam_type,
        'selected_date': exam_date,
        'stats': {
            'upcoming': upcoming.count(),
            'awaiting_results': awaiting_results.count(),
            'results_declared': results_declared.count(),
            'average_percentage': average,
            'has_average_percentage': bool(declared_scores),
        },
        'today': today,
    }
    return render(request, 'academics/examination_dashboard.html', context)


def examination_create(request):
    form = ExaminationForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        examination = form.save()
        messages.success(request, 'Examination added.')
        return redirect('examination_dashboard')
    return render(
        request,
        'academics/examination_form.html',
        {'form': form, 'title': 'Add examination'},
    )


def examination_edit(request, pk):
    examination = get_object_or_404(Examination, pk=pk)
    form = ExaminationForm(request.POST or None, instance=examination)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Examination updated.')
        return redirect('examination_dashboard')
    return render(
        request,
        'academics/examination_form.html',
        {'form': form, 'title': 'Edit examination', 'examination': examination},
    )


@require_POST
def examination_complete(request, pk):
    examination = get_object_or_404(Examination, pk=pk)
    if examination.exam_date > timezone.localdate():
        messages.error(request, 'An examination cannot be completed before its date.')
    elif not examination.completed:
        examination.completed = True
        examination.save(update_fields=['completed'])
        messages.success(request, 'Examination marked complete. Enter the result when available.')
    return redirect('examination_dashboard')


def examination_delete(request, pk):
    return _delete_page(
        request, Examination, pk, 'examination_dashboard', 'examination'
    )


def progress(request):
    preferences = ApplicationSettings.load()
    context = build_progress_context(
        request.GET.get('period', 'all'),
        request.GET.get('achievement_category', ''),
        preferences.first_day_of_week,
        (preferences.semester_start_date, preferences.semester_end_date),
    )
    return render(request, 'academics/progress.html', context)


def achievement_create(request):
    form = AchievementForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Achievement added.')
        return redirect('progress')
    return render(
        request,
        'academics/achievement_form.html',
        {'form': form, 'title': 'Add achievement'},
    )


def achievement_edit(request, pk):
    achievement = get_object_or_404(Achievement, pk=pk)
    form = AchievementForm(request.POST or None, instance=achievement)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Achievement updated.')
        return redirect('progress')
    return render(
        request,
        'academics/achievement_form.html',
        {'form': form, 'title': 'Edit achievement', 'achievement': achievement},
    )


def achievement_delete(request, pk):
    return _delete_page(request, Achievement, pk, 'progress', 'achievement')


def _projects_with_progress(queryset=None):
    queryset = queryset if queryset is not None else Project.objects.all()
    return queryset.annotate(
        project_task_total=Count('checklist_items'),
        project_task_completed=Count(
            'checklist_items', filter=Q(checklist_items__completed=True)
        ),
    )


def projects(request):
    search = request.GET.get('q', '').strip()
    selected_status = request.GET.get('status', '')
    if selected_status not in Project.Status.values:
        selected_status = ''

    project_list = _projects_with_progress()
    if search:
        project_list = project_list.filter(name__icontains=search)
    if selected_status:
        project_list = project_list.filter(status=selected_status)

    status_counts = {value: 0 for value, _ in Project.Status.choices}
    for row in Project.objects.values('status').annotate(total=Count('pk')):
        status_counts[row['status']] = row['total']
    status_filters = [
        {'value': value, 'label': label, 'count': status_counts[value]}
        for value, label in Project.Status.choices
    ]

    return render(
        request,
        'academics/project_list.html',
        {
            'projects': project_list,
            'search': search,
            'selected_status': selected_status,
            'statuses': Project.Status.choices,
            'status_filters': status_filters,
            'status_counts': status_counts,
            'total_project_count': Project.objects.count(),
        },
    )


def project_create(request):
    form = ProjectForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        project = form.save()
        messages.success(request, 'Project created.')
        return redirect('project_detail', pk=project.pk)
    return render(
        request,
        'academics/project_form.html',
        {'form': form, 'title': 'Add project'},
    )


def project_edit(request, pk):
    project = get_object_or_404(Project, pk=pk)
    form = ProjectForm(request.POST or None, instance=project)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Project updated.')
        return redirect('project_detail', pk=project.pk)
    return render(
        request,
        'academics/project_form.html',
        {'form': form, 'title': 'Edit project', 'project': project},
    )


def project_detail(request, pk):
    project = get_object_or_404(_projects_with_progress(), pk=pk)
    pending_items = project.checklist_items.filter(completed=False)
    completed_items = project.checklist_items.filter(completed=True)
    return render(
        request,
        'academics/project_detail.html',
        {
            'project': project,
            'status_form': ProjectStatusForm(instance=project),
            'pending_items': pending_items,
            'completed_items': completed_items,
        },
    )


@require_POST
def project_status(request, pk):
    project = get_object_or_404(Project, pk=pk)
    form = ProjectStatusForm(request.POST, instance=project)
    if form.is_valid():
        form.save()
        messages.success(request, 'Project status updated.')
    else:
        messages.error(request, 'Choose a valid project status.')
    next_url = request.POST.get('next', '')
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)
    return redirect('project_detail', pk=project.pk)


def project_delete(request, pk):
    return _delete_page(request, Project, pk, 'projects', 'project')


def project_task_create(request, project_id):
    project = get_object_or_404(Project, pk=project_id)
    form = ProjectTaskForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        item = form.save(commit=False)
        item.project = project
        item.save()
        messages.success(request, 'Checklist item added.')
        return redirect('project_detail', pk=project.pk)
    return render(
        request,
        'academics/project_item_form.html',
        {'form': form, 'title': 'Add checklist item', 'project': project},
    )


def project_task_edit(request, project_id, task_id):
    project = get_object_or_404(Project, pk=project_id)
    item = get_object_or_404(ProjectTask, pk=task_id, project=project)
    form = ProjectTaskForm(request.POST or None, instance=item)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Checklist item updated.')
        return redirect('project_detail', pk=project.pk)
    return render(
        request,
        'academics/project_item_form.html',
        {
            'form': form,
            'title': 'Edit checklist item',
            'project': project,
            'item': item,
        },
    )


@require_POST
def project_task_toggle(request, project_id, task_id):
    project = get_object_or_404(Project, pk=project_id)
    item = get_object_or_404(ProjectTask, pk=task_id, project=project)
    item.completed = request.POST.get('completed') == 'on'
    item.save(update_fields=['completed'])
    return redirect('project_detail', pk=project.pk)


def project_task_delete(request, project_id, task_id):
    project = get_object_or_404(Project, pk=project_id)
    item = get_object_or_404(ProjectTask, pk=task_id, project=project)
    if request.method == 'POST':
        item.delete()
        messages.success(request, 'Checklist item deleted.')
        return redirect('project_detail', pk=project.pk)
    return render(
        request,
        'academics/project_task_confirm_delete.html',
        {'project': project, 'item': item},
    )


def task_list(request):
    tasks = Task.objects.all()
    category = request.GET.get('category', '')
    priority = request.GET.get('priority', '')
    status = request.GET.get('status', 'pending')
    if category in Task.Category.values:
        tasks = tasks.filter(category=category)
    if priority in Task.Priority.values:
        tasks = tasks.filter(priority=priority)
    if status == 'completed':
        tasks = tasks.filter(completed=True)
    elif status == 'all':
        pass
    else:
        tasks = tasks.filter(completed=False)
    return render(request, 'academics/task_list.html', {'tasks': tasks, 'category': category, 'priority': priority, 'status': status, 'categories': Task.Category, 'priorities': Task.Priority})


def task_create(request):
    return _form_page(request, TaskForm, 'academics/form.html', 'Add task', success_url='task_list')


def task_edit(request, pk):
    return _form_page(request, TaskForm, 'academics/form.html', 'Edit task', get_object_or_404(Task, pk=pk), 'task_list')


def task_toggle(request, pk):
    task = get_object_or_404(Task, pk=pk)
    if request.method == 'POST':
        task.completed = not task.completed
        task.completed_at = timezone.now() if task.completed else None
        task.save(update_fields=['completed', 'completed_at'])
        next_url = request.POST.get('next')
        if next_url and url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            return redirect(next_url)
    return redirect('task_list')


def task_delete(request, pk):
    return _delete_page(request, Task, pk, 'task_list', 'task')


def assignment_list(request):
    assignments = Assignment.objects.select_related('subject')
    subject = request.GET.get('subject', '')
    difficulty = request.GET.get('difficulty', '')
    status = request.GET.get('status', 'pending')
    if subject.isdigit():
        assignments = assignments.filter(subject_id=subject)
    if difficulty in {'easy', 'medium', 'hard'}:
        assignments = assignments.filter(difficulty=difficulty)
    if status == 'completed':
        assignments = assignments.filter(completed=True)
    elif status != 'all':
        assignments = assignments.filter(completed=False)
    return render(request, 'academics/assignment_list.html', {'assignments': assignments, 'subjects': Subject.objects.all(), 'selected_subject': subject, 'difficulty': difficulty, 'status': status})


def assignment_create(request):
    if not Subject.objects.exists():
        messages.info(request, 'Create a subject before adding an assignment.')
        return redirect('subject_create')
    return _form_page(request, AssignmentForm, 'academics/form.html', 'Add assignment', success_url='assignment_list')


def assignment_edit(request, pk):
    return _form_page(request, AssignmentForm, 'academics/form.html', 'Edit assignment', get_object_or_404(Assignment, pk=pk), 'assignment_list')


def assignment_toggle(request, pk):
    assignment = get_object_or_404(Assignment, pk=pk)
    if request.method == 'POST':
        assignment.completed = not assignment.completed
        assignment.completed_at = timezone.now() if assignment.completed else None
        assignment.save(update_fields=['completed', 'completed_at'])
    return redirect('assignment_list')


def assignment_delete(request, pk):
    return _delete_page(request, Assignment, pk, 'assignment_list', 'assignment')


def _delete_page(request, model, pk, success_url, label):
    item = get_object_or_404(model, pk=pk)
    if request.method == 'POST':
        item.delete()
        messages.success(request, f'{label.title()} deleted.')
        return redirect(success_url)
    return render(request, 'academics/confirm_delete.html', {'item': item, 'label': label, 'cancel_url': success_url})
