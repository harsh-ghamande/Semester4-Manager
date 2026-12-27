from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .models import (
    GoalChecklistItem,
    Interest,
    LearningActivity,
    PersonalActivity,
    PersonalGoal,
    Skill,
)
from .personal_forms import (
    GoalChecklistForm,
    InterestForm,
    LearningActivityForm,
    PersonalActivityForm,
    PersonalGoalForm,
    SkillForm,
)


SECTIONS = {
    'goals': {
        'title': 'Goals',
        'description': 'Set meaningful goals and track the steps that move them forward.',
        'create_name': 'personal_goal_create',
        'create_label': 'Add goal',
        'empty_title': 'No goals recorded',
        'model': PersonalGoal,
    },
    'skills': {
        'title': 'Skills',
        'description': 'Track the abilities you are building and the proficiency you are aiming for.',
        'create_name': 'skill_create',
        'create_label': 'Add skill',
        'empty_title': 'No skills recorded',
        'model': Skill,
    },
    'learning': {
        'title': 'Learning',
        'description': 'Keep independent courses, certifications, and self-study in one place.',
        'create_name': 'learning_create',
        'create_label': 'Add learning activity',
        'empty_title': 'No learning activities recorded',
        'model': LearningActivity,
    },
    'interests': {
        'title': 'Interests',
        'description': 'Maintain a personal catalogue of the topics and hobbies you enjoy.',
        'create_name': 'interest_create',
        'create_label': 'Add interest',
        'empty_title': 'No interests recorded',
        'model': Interest,
    },
    'activities': {
        'title': 'Activities',
        'description': 'Record extracurricular, community, and personal participation.',
        'create_name': 'personal_activity_create',
        'create_label': 'Add activity',
        'empty_title': 'No activities recorded',
        'model': PersonalActivity,
    },
}


def _section_url(section):
    return f'{reverse("personal_development")}?section={section}'


def personal_development(request):
    section = request.GET.get('section', 'goals')
    if section not in SECTIONS:
        section = 'goals'
    config = SECTIONS[section]
    records = config['model'].objects.all()
    category_filter = request.GET.get('category', '').strip()
    status_filter = request.GET.get('status', '').strip()

    if section == 'goals':
        records = records.annotate(
            _checklist_total=Count('checklist_items'),
            _checklist_completed=Count(
                'checklist_items',
                filter=Q(checklist_items__completed=True),
            ),
        )
        category_options = list(PersonalGoal.Category.choices)
        status_options = list(PersonalGoal.Status.choices)
        if category_filter in PersonalGoal.Category.values:
            records = records.filter(category=category_filter)
        else:
            category_filter = ''
        if status_filter in PersonalGoal.Status.values:
            records = records.filter(status=status_filter)
        else:
            status_filter = ''
    elif section == 'skills':
        category_options = _category_options(Skill)
        status_options = list(Skill.Status.choices)
        if category_filter in {value for value, _ in category_options}:
            records = records.filter(category=category_filter)
        else:
            category_filter = ''
        if status_filter in Skill.Status.values:
            records = records.filter(status=status_filter)
        else:
            status_filter = ''
    elif section == 'learning':
        category_options = _category_options(LearningActivity)
        status_options = list(LearningActivity.Status.choices)
        if category_filter in {value for value, _ in category_options}:
            records = records.filter(category=category_filter)
        else:
            category_filter = ''
        if status_filter in LearningActivity.Status.values:
            records = records.filter(status=status_filter)
        else:
            status_filter = ''
    elif section == 'interests':
        category_options = _category_options(Interest)
        status_options = []
        if category_filter in {value for value, _ in category_options}:
            records = records.filter(category=category_filter)
        else:
            category_filter = ''
        status_filter = ''
    else:
        category_options = _category_options(PersonalActivity)
        status_options = []
        if category_filter in {value for value, _ in category_options}:
            records = records.filter(category=category_filter)
        else:
            category_filter = ''
        status_filter = ''

    context = {
        'sections': [
            (key, value['title']) for key, value in SECTIONS.items()
        ],
        'active_section': section,
        'section_title': config['title'],
        'section_description': config['description'],
        'create_url': reverse(config['create_name']),
        'create_label': config['create_label'],
        'empty_title': config['empty_title'],
        'records': records,
        'category_options': category_options,
        'status_options': status_options,
        'selected_category': category_filter,
        'selected_status': status_filter,
    }
    return render(request, 'academics/personal_development.html', context)


def _category_options(model):
    categories = (
        model.objects.order_by('category')
        .values_list('category', flat=True)
        .distinct()
    )
    return [(category, category) for category in categories]


def _personal_form(
    request,
    form_class,
    section,
    title,
    success_message,
    instance=None,
    return_url=None,
):
    return_url = return_url or _section_url(section)
    form = form_class(
        request.POST if request.method == 'POST' else None,
        instance=instance,
    )
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, success_message)
        return redirect(return_url)
    return render(
        request,
        'academics/personal_form.html',
        {
            'form': form,
            'title': title,
            'back_url': return_url,
            'sections': [(key, value['title']) for key, value in SECTIONS.items()],
            'active_section': section,
        },
    )


def _personal_delete_page(request, model, pk, section, label):
    item = get_object_or_404(model, pk=pk)
    if request.method == 'POST':
        item.delete()
        messages.success(request, f'{label.title()} deleted.')
        return redirect(_section_url(section))
    return render(
        request,
        'academics/personal_confirm_delete.html',
        {
            'item': item,
            'label': label,
            'cancel_url': _section_url(section),
            'sections': [(key, value['title']) for key, value in SECTIONS.items()],
            'active_section': section,
        },
    )


def personal_goal_create(request):
    return _personal_form(
        request,
        PersonalGoalForm,
        'goals',
        'Add goal',
        'Goal added.',
    )


def personal_goal_edit(request, pk):
    goal = get_object_or_404(PersonalGoal, pk=pk)
    return _personal_form(
        request,
        PersonalGoalForm,
        'goals',
        'Edit goal',
        'Goal updated.',
        goal,
    )


def personal_goal_delete(request, pk):
    return _personal_delete_page(request, PersonalGoal, pk, 'goals', 'goal')


@require_POST
def personal_goal_complete(request, pk):
    goal = get_object_or_404(PersonalGoal, pk=pk)
    goal.status = PersonalGoal.Status.COMPLETED
    goal.save(update_fields=['status', 'updated_at'])
    messages.success(request, 'Goal marked completed.')
    return redirect(_section_url('goals'))


def personal_goal_detail(request, pk):
    goal = get_object_or_404(
        PersonalGoal.objects.annotate(
            _checklist_total=Count('checklist_items'),
            _checklist_completed=Count(
                'checklist_items',
                filter=Q(checklist_items__completed=True),
            ),
        ),
        pk=pk,
    )
    return render(
        request,
        'academics/personal_goal_detail.html',
        {
            'goal': goal,
            'pending_items': goal.checklist_items.filter(completed=False),
            'completed_items': goal.checklist_items.filter(completed=True),
            'checklist_form': GoalChecklistForm(),
            'sections': [(key, value['title']) for key, value in SECTIONS.items()],
            'active_section': 'goals',
        },
    )


def goal_checklist_create(request, goal_id):
    goal = get_object_or_404(PersonalGoal, pk=goal_id)
    form = GoalChecklistForm(
        request.POST if request.method == 'POST' else None
    )
    if request.method == 'POST' and form.is_valid():
        item = form.save(commit=False)
        item.goal = goal
        item.save()
        messages.success(request, 'Goal step added.')
        return redirect('personal_goal_detail', pk=goal.pk)
    return render(
        request,
        'academics/personal_goal_detail.html',
        {
            'goal': goal,
            'pending_items': goal.checklist_items.filter(completed=False),
            'completed_items': goal.checklist_items.filter(completed=True),
            'checklist_form': form,
            'sections': [(key, value['title']) for key, value in SECTIONS.items()],
            'active_section': 'goals',
        },
    )


def goal_checklist_edit(request, goal_id, item_id):
    goal = get_object_or_404(PersonalGoal, pk=goal_id)
    item = get_object_or_404(GoalChecklistItem, pk=item_id, goal=goal)
    return _personal_form(
        request,
        GoalChecklistForm,
        'goals',
        'Edit goal step',
        'Goal step updated.',
        item,
        reverse('personal_goal_detail', args=[goal.pk]),
    )


@require_POST
def goal_checklist_toggle(request, goal_id, item_id):
    goal = get_object_or_404(PersonalGoal, pk=goal_id)
    item = get_object_or_404(GoalChecklistItem, pk=item_id, goal=goal)
    item.completed = request.POST.get('completed') == 'on'
    item.save(update_fields=['completed'])
    return redirect('personal_goal_detail', pk=goal.pk)


def goal_checklist_delete(request, goal_id, item_id):
    goal = get_object_or_404(PersonalGoal, pk=goal_id)
    item = get_object_or_404(GoalChecklistItem, pk=item_id, goal=goal)
    if request.method == 'POST':
        item.delete()
        messages.success(request, 'Goal step deleted.')
        return redirect('personal_goal_detail', pk=goal.pk)
    return render(
        request,
        'academics/personal_confirm_delete.html',
        {
            'item': item,
            'label': 'goal step',
            'cancel_url': reverse('personal_goal_detail', args=[goal.pk]),
            'sections': [(key, value['title']) for key, value in SECTIONS.items()],
            'active_section': 'goals',
        },
    )


def skill_create(request):
    return _personal_form(
        request,
        SkillForm,
        'skills',
        'Add skill',
        'Skill added.',
    )


def skill_edit(request, pk):
    skill = get_object_or_404(Skill, pk=pk)
    return _personal_form(
        request,
        SkillForm,
        'skills',
        'Edit skill',
        'Skill updated.',
        skill,
    )


def skill_delete(request, pk):
    return _personal_delete_page(request, Skill, pk, 'skills', 'skill')


def learning_create(request):
    return _personal_form(
        request,
        LearningActivityForm,
        'learning',
        'Add learning activity',
        'Learning activity added.',
    )


def learning_edit(request, pk):
    learning = get_object_or_404(LearningActivity, pk=pk)
    return _personal_form(
        request,
        LearningActivityForm,
        'learning',
        'Edit learning activity',
        'Learning activity updated.',
        learning,
    )


def learning_delete(request, pk):
    return _personal_delete_page(
        request, LearningActivity, pk, 'learning', 'learning activity'
    )


def interest_create(request):
    return _personal_form(
        request,
        InterestForm,
        'interests',
        'Add interest',
        'Interest added.',
    )


def interest_edit(request, pk):
    interest = get_object_or_404(Interest, pk=pk)
    return _personal_form(
        request,
        InterestForm,
        'interests',
        'Edit interest',
        'Interest updated.',
        interest,
    )


def interest_delete(request, pk):
    return _personal_delete_page(
        request, Interest, pk, 'interests', 'interest'
    )


def personal_activity_create(request):
    return _personal_form(
        request,
        PersonalActivityForm,
        'activities',
        'Add activity',
        'Activity added.',
    )


def personal_activity_edit(request, pk):
    activity = get_object_or_404(PersonalActivity, pk=pk)
    return _personal_form(
        request,
        PersonalActivityForm,
        'activities',
        'Edit activity',
        'Activity updated.',
        activity,
    )


def personal_activity_delete(request, pk):
    return _personal_delete_page(
        request, PersonalActivity, pk, 'activities', 'activity'
    )
