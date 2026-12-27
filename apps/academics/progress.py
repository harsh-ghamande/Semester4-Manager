import calendar
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Count
from django.utils import timezone

from .models import (
    Achievement,
    Assignment,
    Examination,
    Interest,
    LearningActivity,
    PersonalActivity,
    PersonalGoal,
    Project,
    Skill,
    Subject,
    Task,
)


PERIODS = {
    'week': 'This Week',
    'month': 'This Month',
    'semester': 'This Semester',
    'all': 'All Time',
}


def _semester_range(semester_dates=None):
    if semester_dates and any(semester_dates):
        start, end = semester_dates
        return (start, end) if start and end and start <= end else None
    start = getattr(settings, 'SEMESTER_START_DATE', None)
    end = getattr(settings, 'SEMESTER_END_DATE', None)
    if isinstance(start, str):
        start = date.fromisoformat(start)
    if isinstance(end, str):
        end = date.fromisoformat(end)
    if start and end and start <= end:
        return start, end
    return None


def _period_range(period, today, first_day_of_week, semester_dates):
    if period == 'week':
        start = today - timedelta(
            days=(today.weekday() - first_day_of_week) % 7
        )
        return start, start + timedelta(days=6)
    if period == 'month':
        return today.replace(day=1), today.replace(
            day=calendar.monthrange(today.year, today.month)[1]
        )
    if period == 'semester':
        return _semester_range(semester_dates)
    return None


def _apply_date_range(queryset, field, date_range):
    if date_range is not None:
        lookup = 'date__range' if isinstance(
            queryset.model._meta.get_field(field), models.DateTimeField
        ) else 'range'
        return queryset.filter(**{f'{field}__{lookup}': date_range})
    return queryset


def _month_starts(today, count=6, since=None):
    year, month = today.year, today.month
    if since:
        count = max(1, (year - since.year) * 12 + month - since.month + 1)
    result = []
    for _ in range(count):
        result.append(date(year, month, 1))
        month -= 1
        if month == 0:
            year -= 1
            month = 12
    return list(reversed(result))


def _progress_charts(date_range, today, first_day_of_week):
    weekly_end = today
    if date_range:
        weekly_end = min(today, date_range[1])
    weekly_start = weekly_end - timedelta(
        days=(weekly_end.weekday() - first_day_of_week) % 7
    )
    if date_range:
        weekly_start = max(weekly_start, date_range[0])
    weekly_days = [
        weekly_start + timedelta(days=offset)
        for offset in range(max(0, (weekly_end - weekly_start).days) + 1)
    ]
    weekly_counts = Counter(
        completed_at.astimezone(timezone.get_current_timezone()).date()
        for completed_at in Task.objects.filter(
            completed=True,
            completed_at__date__range=(weekly_start, weekly_end),
        ).values_list('completed_at', flat=True)
        if completed_at
    )
    weekly_tasks = [
        {
            'label': day.strftime('%a'),
            'date': day,
            'count': weekly_counts[day],
        }
        for day in weekly_days
    ]
    max_weekly_count = max((point['count'] for point in weekly_tasks), default=0)
    for point in weekly_tasks:
        point['width'] = (
            round(point['count'] * 100 / max_weekly_count)
            if max_weekly_count
            else 0
        )

    month_starts = _month_starts(today, since=date_range[0] if date_range else None)
    month_start = month_starts[0]
    if date_range:
        month_start = max(month_start, date_range[0])
    month_end = min(today, date_range[1]) if date_range else today
    task_completions = Counter(
        completed_at.astimezone(timezone.get_current_timezone()).date().replace(day=1)
        for completed_at in Task.objects.filter(
            completed=True,
            completed_at__date__range=(month_start, month_end),
        ).values_list('completed_at', flat=True)
        if completed_at
    )
    assignment_completions = Counter(
        completed_at.astimezone(timezone.get_current_timezone()).date().replace(day=1)
        for completed_at in Assignment.objects.filter(
            completed=True,
            completed_at__date__range=(month_start, month_end),
        ).values_list('completed_at', flat=True)
        if completed_at
    )
    monthly_productivity = []
    for month in month_starts:
        if date_range and (
            month < date_range[0].replace(day=1)
            or month > date_range[1].replace(day=1)
        ):
            continue
        monthly_productivity.append(
            {
                'label': month.strftime('%b'),
                'tasks': task_completions[month],
                'assignments': assignment_completions[month],
            }
        )
    max_monthly_count = max(
        (
            point['tasks'] + point['assignments']
            for point in monthly_productivity
        ),
        default=0,
    )
    for point in monthly_productivity:
        total = point['tasks'] + point['assignments']
        point['task_width'] = (
            round(point['tasks'] * 100 / max_monthly_count)
            if max_monthly_count
            else 0
        )
        point['assignment_width'] = (
            round(point['assignments'] * 100 / max_monthly_count)
            if max_monthly_count
            else 0
        )
        point['total'] = total

    assignments = _apply_date_range(
        Assignment.objects.all(), 'deadline', date_range
    )
    assignment_status = {
        'completed': assignments.filter(completed=True).count(),
        'pending': assignments.filter(completed=False).count(),
    }
    assignment_total = sum(assignment_status.values())
    assignment_status['completed_width'] = (
        round(assignment_status['completed'] * 100 / assignment_total)
        if assignment_total
        else 0
    )
    assignment_status['pending_width'] = (
        round(assignment_status['pending'] * 100 / assignment_total)
        if assignment_total
        else 0
    )

    category_counts = dict(
        _apply_date_range(Task.objects.all(), 'created_at', date_range)
        .values('category')
        .annotate(total=Count('pk'))
        .values_list('category', 'total')
    )
    task_categories = [
        {'label': label, 'value': category_counts.get(value, 0)}
        for value, label in Task.Category.choices
    ]
    category_total = sum(item['value'] for item in task_categories)
    for item in task_categories:
        item['width'] = (
            round(item['value'] * 100 / category_total)
            if category_total
            else 0
        )

    scored_exams = list(
        _apply_date_range(
            Examination.objects.filter(marks_obtained__isnull=False),
            'exam_date',
            date_range,
        ).order_by('-exam_date')[:6]
    )
    exam_performance = [
        {
            'label': exam.name,
            'date': exam.exam_date,
            'percentage': exam.percentage,
        }
        for exam in reversed(scored_exams)
    ]
    for exam in exam_performance:
        exam['width'] = round(exam['percentage']) if exam['percentage'] else 0

    return {
        'weekly_tasks': weekly_tasks,
        'monthly_productivity': monthly_productivity,
        'assignment_status': assignment_status,
        'task_categories': task_categories,
        'exam_performance': exam_performance,
    }


def build_progress_context(
    period,
    achievement_category,
    first_day_of_week=0,
    semester_dates=None,
):
    today = timezone.localdate()
    if period not in PERIODS:
        period = 'all'
    date_range = _period_range(
        period,
        today,
        first_day_of_week,
        semester_dates,
    )
    semester_unconfigured = period == 'semester' and date_range is None

    tasks = _apply_date_range(Task.objects.all(), 'created_at', date_range)
    assignments = _apply_date_range(Assignment.objects.all(), 'deadline', date_range)
    examinations = _apply_date_range(Examination.objects.all(), 'exam_date', date_range)
    projects = _apply_date_range(Project.objects.all(), 'deadline', date_range)
    achievements = _apply_date_range(
        Achievement.objects.all(), 'achievement_date', date_range
    )
    goals = _apply_date_range(
        PersonalGoal.objects.all(), 'created_at', date_range
    )
    skills = _apply_date_range(Skill.objects.all(), 'created_at', date_range)
    learning = _apply_date_range(
        LearningActivity.objects.all(), 'start_date', date_range
    )
    interests = _apply_date_range(
        Interest.objects.all(), 'created_at', date_range
    )
    activities = _apply_date_range(
        PersonalActivity.objects.all(), 'date', date_range
    )
    if achievement_category in Achievement.Category.values:
        achievements = achievements.filter(category=achievement_category)
    else:
        achievement_category = ''

    scores = [
        exam.percentage
        for exam in examinations.filter(marks_obtained__isnull=False)
        if exam.percentage is not None
    ]
    average = (
        (sum(scores, Decimal('0')) / len(scores)).quantize(Decimal('0.1'))
        if scores
        else None
    )
    task_category_counts = dict(
        tasks.values('category')
        .annotate(total=Count('pk'))
        .values_list('category', 'total')
    )

    stats = {
        'total_tasks': tasks.count(),
        'completed_tasks': tasks.filter(completed=True).count(),
        'pending_tasks': tasks.filter(completed=False).count(),
        'personal_tasks': task_category_counts.get(Task.Category.CASUAL, 0),
        'other_tasks': task_category_counts.get(Task.Category.OTHER, 0),
        'academic_tasks': task_category_counts.get(Task.Category.ACADEMIC, 0),
        'total_assignments': assignments.count(),
        'completed_assignments': assignments.filter(completed=True).count(),
        'pending_assignments': assignments.filter(completed=False).count(),
        'subjects': Subject.objects.count(),
        'total_examinations': examinations.count(),
        'completed_examinations': examinations.filter(completed=True).count(),
        'average_exam_percentage': average,
        'active_projects': projects.filter(
            status__in=[Project.Status.PLANNING, Project.Status.WORKING]
        ).count(),
        'completed_projects': projects.filter(
            status=Project.Status.COMPLETED
        ).count(),
        'active_goals': goals.exclude(
            status=PersonalGoal.Status.COMPLETED
        ).count(),
        'completed_goals': goals.filter(
            status=PersonalGoal.Status.COMPLETED
        ).count(),
        'developing_skills': skills.filter(
            status=Skill.Status.IN_PROGRESS
        ).count(),
        'learning_in_progress': learning.filter(
            status=LearningActivity.Status.IN_PROGRESS
        ).count(),
        'learning_completed': learning.filter(
            status=LearningActivity.Status.COMPLETED
        ).count(),
        'interests': interests.count(),
        'activities': activities.count(),
    }
    charts = _progress_charts(date_range, today, first_day_of_week)
    if semester_unconfigured:
        period_label = 'All Time'
        date_range_label = 'All dates (semester dates not configured)'
    elif date_range:
        period_label = PERIODS[period]
        date_range_label = ''
    else:
        period_label = PERIODS[period]
        date_range_label = 'All dates'

    return {
        'period': period,
        'periods': PERIODS,
        'period_label': period_label,
        'date_range_label': date_range_label,
        'date_range': date_range,
        'semester_unconfigured': semester_unconfigured,
        'stats': stats,
        'has_average_exam_percentage': average is not None,
        'charts': charts,
        'achievements': achievements,
        'achievement_categories': Achievement.Category.choices,
        'achievement_category': achievement_category,
    }
