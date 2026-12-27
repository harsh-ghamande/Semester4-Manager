from django.contrib import admin

from .models import (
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

admin.site.register(
    [
        Subject,
        Task,
        Assignment,
        CalendarEvent,
        NotificationPreference,
        Project,
        ProjectTask,
        Lecture,
        NoteDocument,
        Examination,
        Achievement,
        PersonalGoal,
        GoalChecklistItem,
        Skill,
        LearningActivity,
        Interest,
        PersonalActivity,
    ]
)

# Register your models here.
