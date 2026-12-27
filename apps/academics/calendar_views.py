import calendar as calendar_module
from datetime import time, timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from apps.dashboard.models import ApplicationSettings

from .calendar_data import calendar_items_for_range
from .calendar_forms import (
    CalendarEventForm,
    LectureForm,
    NotificationPreferenceForm,
)
from .models import (
    CalendarEvent,
    Lecture,
    NotificationPreference,
    Subject,
)


CALENDAR_VIEWS = {'month', 'week', 'day'}
CATEGORY_FILTERS = (
    ('', 'All Events'),
    ('academic', 'Academic'),
    ('personal', 'Personal'),
    ('projects', 'Projects'),
    ('other', 'Other'),
    ('lectures', 'Lectures'),
    ('assignments', 'Assignments'),
)
HOUR_LABELS = tuple(range(24))


def _month_shift(value, offset):
    month_index = value.year * 12 + value.month - 1 + offset
    year, month_zero = divmod(month_index, 12)
    month = month_zero + 1
    final_day = calendar_module.monthrange(year, month)[1]
    return value.replace(year=year, month=month, day=min(value.day, final_day))


def _calendar_url(view, selected_date, category='', search=''):
    query = {
        'view': view,
        'date': selected_date.isoformat(),
    }
    if category:
        query['category'] = category
    if search:
        query['q'] = search
    return f'{reverse("calendar")}?{urlencode(query)}'


def _valid_date(value):
    try:
        return parse_date(value) if value else None
    except ValueError:
        return None


def _day_context(day, items, selected_month=None):
    day_items = [item for item in items if item.event_date == day]
    return {
        'date': day,
        'is_today': day == timezone.localdate(),
        'in_month': selected_month is None or day.month == selected_month,
        'all_day_items': [item for item in day_items if item.all_day],
        'untimed_items': [
            item for item in day_items if not item.all_day and item.start_time is None
        ],
        'timed_items': [
            item for item in day_items if not item.all_day and item.start_time is not None
        ],
        'items': day_items,
    }


def calendar_home(request):
    preferences = ApplicationSettings.load()
    today = timezone.localdate()
    view_name = request.GET.get('view', 'month')
    if view_name not in CALENDAR_VIEWS:
        view_name = 'month'
    selected_date = _valid_date(request.GET.get('date')) or today
    selected_category = request.GET.get('category', '')
    if selected_category not in {value for value, _ in CATEGORY_FILTERS}:
        selected_category = ''
    search = request.GET.get('q', '').strip()

    if view_name == 'month':
        weeks = calendar_module.Calendar(
            firstweekday=preferences.first_day_of_week
        ).monthdatescalendar(selected_date.year, selected_date.month)
        visible_days = [day for week in weeks for day in week]
        range_start = visible_days[0]
        range_end = visible_days[-1]
        previous_date = _month_shift(selected_date, -1)
        next_date = _month_shift(selected_date, 1)
        heading = selected_date.strftime('%B %Y')
    elif view_name == 'week':
        week_start = selected_date - timedelta(
            days=(selected_date.weekday() - preferences.first_day_of_week) % 7
        )
        visible_days = [week_start + timedelta(days=offset) for offset in range(7)]
        range_start, range_end = visible_days[0], visible_days[-1]
        previous_date = selected_date - timedelta(days=7)
        next_date = selected_date + timedelta(days=7)
        if range_start.month == range_end.month:
            heading = (
                f'{range_start.strftime("%b")} {range_start.day}–'
                f'{range_end.day}, {range_end.year}'
            )
        else:
            heading = (
                f'{range_start.strftime("%b")} {range_start.day} – '
                f'{range_end.strftime("%b")} {range_end.day}, {range_end.year}'
            )
    else:
        visible_days = [selected_date]
        range_start = range_end = selected_date
        previous_date = selected_date - timedelta(days=1)
        next_date = selected_date + timedelta(days=1)
        heading = (
            f'{selected_date.strftime("%A, %B")} '
            f'{selected_date.day}, {selected_date.year}'
        )

    items = calendar_items_for_range(
        range_start,
        range_end,
        search=search,
        selected_category=selected_category,
    )
    day_contexts = [
        _day_context(
            day,
            items,
            selected_date.month if view_name == 'month' else None,
        )
        for day in visible_days
    ]
    weeks_context = [
        day_contexts[index:index + 7]
        for index in range(0, len(day_contexts), 7)
    ] if view_name == 'month' else []

    category_urls = [
        {
            'value': value,
            'label': label,
            'url': _calendar_url(view_name, selected_date, value, search),
        }
        for value, label in CATEGORY_FILTERS
    ]
    notification_preferences = NotificationPreference.load()
    hour_format = '%I %p' if preferences.time_format == 'g:i A' else '%H:%M'
    hours = []
    for hour in HOUR_LABELS:
        label = time(hour).strftime(hour_format)
        if preferences.time_format == 'g:i A':
            label = label.lstrip('0')
        hours.append({'value': hour, 'label': label})
    weekday_labels = [
        calendar_module.day_name[
            (preferences.first_day_of_week + offset) % 7
        ]
        for offset in range(7)
    ]
    return render(
        request,
        'academics/calendar.html',
        {
            'view_name': view_name,
            'selected_date': selected_date,
            'heading': heading,
            'today': today,
            'previous_url': _calendar_url(
                view_name, previous_date, selected_category, search
            ),
            'next_url': _calendar_url(
                view_name, next_date, selected_category, search
            ),
            'today_url': _calendar_url(
                view_name, today, selected_category, search
            ),
            'view_urls': {
                name: _calendar_url(name, selected_date, selected_category, search)
                for name in ('month', 'week', 'day')
            },
            'category_urls': category_urls,
            'selected_category': selected_category,
            'search': search,
            'weeks': weeks_context,
            'days': day_contexts,
            'hours': hours,
            'weekday_labels': weekday_labels,
            'notification_preferences': notification_preferences,
            'notification_form': NotificationPreferenceForm(
                instance=notification_preferences
            ),
            'notification_config': {
                'enabled': notification_preferences.enabled,
                'feed_url': reverse('calendar_notification_feed'),
            },
            'timetable_url': reverse('calendar_timetable'),
        },
    )


def calendar_event_create(request):
    initial = {}
    event_date = _valid_date(request.GET.get('date'))
    if event_date:
        initial['date'] = event_date
    form = CalendarEventForm(request.POST or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        event = form.save()
        messages.success(request, 'Calendar event added.')
        return redirect(
            _calendar_url('day', event.date, event.category)
        )
    return render(
        request,
        'academics/calendar_form.html',
        {'form': form, 'title': 'Add event'},
    )


def calendar_event_edit(request, pk):
    event = get_object_or_404(CalendarEvent, pk=pk)
    form = CalendarEventForm(request.POST or None, instance=event)
    if request.method == 'POST' and form.is_valid():
        event = form.save()
        messages.success(request, 'Calendar event updated.')
        return redirect(
            _calendar_url('day', event.date, event.category)
        )
    return render(
        request,
        'academics/calendar_form.html',
        {'form': form, 'title': 'Edit event', 'event': event},
    )


def calendar_event_detail(request, pk):
    event = get_object_or_404(CalendarEvent, pk=pk)
    return render(
        request,
        'academics/calendar_event_detail.html',
        {
            'event': event,
            'calendar_url': _calendar_url('day', event.date, event.category),
        },
    )


def calendar_event_delete(request, pk):
    event = get_object_or_404(CalendarEvent, pk=pk)
    if request.method == 'POST':
        event.delete()
        messages.success(request, 'Calendar event deleted.')
        return redirect('calendar')
    return render(
        request,
        'academics/confirm_delete.html',
        {
            'item': event,
            'label': 'calendar event',
            'cancel_url': 'calendar',
        },
    )


def lecture_timetable(request):
    lectures = Lecture.objects.select_related('subject')
    weekday_groups = [
        {
            'value': value,
            'label': label,
            'lectures': [lecture for lecture in lectures if lecture.day_of_week == value],
        }
        for value, label in Lecture.DayOfWeek.choices
    ]
    return render(
        request,
        'academics/lecture_timetable.html',
        {
            'weekday_groups': weekday_groups,
            'has_subjects': Subject.objects.exists(),
        },
    )


def lecture_create(request):
    if not Subject.objects.exists():
        messages.info(request, 'Create a subject before adding a lecture.')
        return redirect('subject_create')
    form = LectureForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Weekly lecture added.')
        return redirect('calendar_timetable')
    return render(
        request,
        'academics/lecture_form.html',
        {'form': form, 'title': 'Add weekly lecture'},
    )


def lecture_edit(request, pk):
    lecture = get_object_or_404(Lecture, pk=pk)
    form = LectureForm(request.POST or None, instance=lecture)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Weekly lecture updated.')
        return redirect('calendar_timetable')
    return render(
        request,
        'academics/lecture_form.html',
        {'form': form, 'title': 'Edit weekly lecture', 'lecture': lecture},
    )


def lecture_delete(request, pk):
    lecture = get_object_or_404(Lecture, pk=pk)
    if request.method == 'POST':
        lecture.delete()
        messages.success(request, 'Weekly lecture deleted.')
        return redirect('calendar_timetable')
    return render(
        request,
        'academics/confirm_delete.html',
        {
            'item': lecture,
            'label': 'weekly lecture',
            'cancel_url': 'calendar_timetable',
        },
    )


@require_POST
def calendar_notification_settings(request):
    preferences = NotificationPreference.load()
    form = NotificationPreferenceForm(request.POST, instance=preferences)
    if form.is_valid():
        form.save()
        messages.success(request, 'Notification preferences saved.')
    else:
        messages.error(request, 'Choose a valid reminder timing.')
    return redirect('calendar')


def calendar_notification_feed(request):
    preferences = NotificationPreference.load()
    response_data = {
        'enabled': preferences.enabled,
        'reminder_minutes': preferences.reminder_minutes,
        'items': [],
    }
    if not preferences.enabled:
        return JsonResponse(response_data)

    now = timezone.localtime()
    last_day = (now + timedelta(days=1, hours=1)).date()
    calendar_items = calendar_items_for_range(now.date(), last_day)
    for item in calendar_items:
        if (
            item.completed
            or item.start_at is None
            or item.start_at < now - timedelta(minutes=1)
            or item.start_at > now + timedelta(days=1, hours=1)
        ):
            continue
        reminder_at = item.start_at - timedelta(
            minutes=preferences.reminder_minutes
        )
        response_data['items'].append(
            {
                'key': item.key,
                'title': item.title,
                'kind': item.kind,
                'kind_label': item.kind_label,
                'url': item.url,
                'start_at': timezone.localtime(item.start_at).isoformat(),
                'reminder_at': timezone.localtime(reminder_at).isoformat(),
            }
        )
    return JsonResponse(response_data)
