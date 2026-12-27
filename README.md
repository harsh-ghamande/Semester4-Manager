# Semester4 Manager

A personal Django web app to manage Semester 4: subjects, tasks, assignments, examinations, projects, notes, calendar, progress and achievements.

## Features

- Dashboard with semester overview
- Subjects, tasks and assignments with completion tracking
- Examination planner
- Projects tracker
- Notes with document uploads per subject
- Calendar with events and notification preferences
- Progress and achievements
- Settings and backup/restore support

## Tech stack

- Python 3.12+
- Django 5.2
- SQLite

## Run locally

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Open http://127.0.0.1:8000/

## Tests

```bash
python manage.py test
```

## Environment variables

- `DJANGO_SECRET_KEY` — set a real secret outside local development
- `DJANGO_DEBUG` — `1` for local development, `0` otherwise
- `DJANGO_ALLOWED_HOSTS` — comma-separated hostnames
