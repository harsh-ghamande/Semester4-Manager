from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.urls import reverse
from django.utils import timezone

from .models import Assignment, CalendarEvent, Lecture, Project


TIMELINE_PIXELS_PER_HOUR = 56


@dataclass(frozen=True)
class CalendarItem:
    key: str
    title: str
    event_date: date
    start_time: time | None
    end_time: time | None
    start_at: datetime | None
    all_day: bool
    category: str
    category_label: str
    kind: str
    kind_label: str
    url: str
    completed: bool = False
    location: str = ''
    description: str = ''
    lecture_number: int | None = None
    subject_name: str = ''

    @property
    def start_minutes(self):
        if self.start_time is None:
            return 0
        return self.start_time.hour * 60 + self.start_time.minute

    @property
    def timeline_top(self):
        return round(self.start_minutes * TIMELINE_PIXELS_PER_HOUR / 60)

    @property
    def timeline_height(self):
        if self.start_time is None:
            return 0
        if self.end_time is None:
            duration = 30
        else:
            start = datetime.combine(self.event_date, self.start_time)
            end = datetime.combine(self.event_date, self.end_time)
            duration = max(30, round((end - start).total_seconds() / 60))
        duration = min(duration, 24 * 60 - self.start_minutes)
        return max(20, round(duration * TIMELINE_PIXELS_PER_HOUR / 60))


def _local_datetime(event_date, event_time):
    return timezone.make_aware(
        datetime.combine(event_date, event_time),
        timezone.get_current_timezone(),
    )


def _item_sort_key(item):
    if item.all_day:
        time_rank = 0
    elif item.start_time is None:
        time_rank = 2
    else:
        time_rank = 1
    return (
        item.event_date,
        time_rank,
        item.start_time or time(23, 59),
        item.title.casefold(),
    )


def _matches_filter(item, selected_category):
    if not selected_category:
        return True
    if selected_category == 'academic':
        return item.category == 'academic'
    if selected_category == 'personal':
        return item.kind == 'event' and item.category == 'personal'
    if selected_category == 'projects':
        return item.category == 'project'
    if selected_category == 'other':
        return item.kind == 'event' and item.category == 'other'
    if selected_category == 'lectures':
        return item.kind == 'lecture'
    if selected_category == 'assignments':
        return item.kind == 'assignment'
    return False


def calendar_items_for_range(
    start_date,
    end_date,
    search='',
    selected_category='',
):
    items = []
    for event in CalendarEvent.objects.filter(
        date__range=(start_date, end_date)
    ):
        start_at = None
        if event.all_day:
            start_at = _local_datetime(event.date, time(9))
        elif event.start_time:
            start_at = _local_datetime(event.date, event.start_time)
        items.append(
            CalendarItem(
                key=f'event:{event.pk}',
                title=event.name,
                event_date=event.date,
                start_time=event.start_time,
                end_time=event.end_time,
                start_at=start_at,
                all_day=event.all_day,
                category=event.category,
                category_label=event.get_category_display(),
                kind='event',
                kind_label='Event',
                url=reverse('calendar_event_detail', args=[event.pk]),
                location=event.location,
                description=event.description,
            )
        )

    start_boundary = _local_datetime(start_date, time.min)
    end_boundary = _local_datetime(end_date + timedelta(days=1), time.min)
    for assignment in Assignment.objects.filter(
        deadline__gte=start_boundary,
        deadline__lt=end_boundary,
    ).select_related('subject'):
        local_deadline = timezone.localtime(assignment.deadline)
        items.append(
            CalendarItem(
                key=f'assignment:{assignment.pk}',
                title=assignment.description,
                event_date=local_deadline.date(),
                start_time=local_deadline.time().replace(tzinfo=None),
                end_time=None,
                start_at=assignment.deadline,
                all_day=False,
                category='academic',
                category_label='Academic',
                kind='assignment',
                kind_label='Assignment deadline',
                url=reverse('assignment_edit', args=[assignment.pk]),
                completed=assignment.completed,
                location=assignment.subject.name,
                description=assignment.description,
            )
        )

    for project in Project.objects.filter(
        deadline__gte=start_boundary,
        deadline__lt=end_boundary,
    ):
        local_deadline = timezone.localtime(project.deadline)
        items.append(
            CalendarItem(
                key=f'project:{project.pk}',
                title=project.name,
                event_date=local_deadline.date(),
                start_time=local_deadline.time().replace(tzinfo=None),
                end_time=None,
                start_at=project.deadline,
                all_day=False,
                category='project',
                category_label='Project',
                kind='project',
                kind_label='Project milestone',
                url=reverse('project_detail', args=[project.pk]),
                completed=project.status == Project.Status.COMPLETED,
                description=project.description,
            )
        )

    lectures = Lecture.objects.select_related('subject')
    lecture_by_day = {}
    for lecture in lectures:
        lecture_by_day.setdefault(lecture.day_of_week, []).append(lecture)

    current_date = start_date
    while current_date <= end_date:
        for lecture in lecture_by_day.get(current_date.weekday(), ()):
            items.append(
                CalendarItem(
                    key=f'lecture:{lecture.pk}:{current_date.isoformat()}',
                    title=f'{lecture.subject.name} · Lecture {lecture.lecture_number}',
                    event_date=current_date,
                    start_time=lecture.start_time,
                    end_time=lecture.end_time,
                    start_at=_local_datetime(current_date, lecture.start_time),
                    all_day=False,
                    category='academic',
                    category_label='Academic',
                    kind='lecture',
                    kind_label='Lecture',
                    url=reverse('lecture_edit', args=[lecture.pk]),
                    location=lecture.room,
                    description=lecture.subject.name,
                    lecture_number=lecture.lecture_number,
                    subject_name=lecture.subject.name,
                )
            )
        current_date = date.fromordinal(current_date.toordinal() + 1)

    query = search.casefold().strip()
    return sorted(
        (
            item
            for item in items
            if _matches_filter(item, selected_category)
            and (not query or query in item.title.casefold())
        ),
        key=_item_sort_key,
    )
