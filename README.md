# ⬡ CampusHub v4

Flask + SQLAlchemy + Bootstrap 5 campus management platform.

## Stack
- **Backend**: Flask + Flask-SQLAlchemy
- **Database**: SQLite (auto-created on first run)
- **Frontend**: Bootstrap 5 + custom CSS

## Run
```bash
pip install -r requirements.txt
python app.py
```
Open http://127.0.0.1:5000

## Pre-existing Admin
| Email | Password |
|---|---|
| admin@campus.edu | admin123 |

## Register your own accounts
- Students and Teachers register at /register
- Admin accounts are only created by an existing Admin (not self-registerable)

## Project Structure
```
campus_v4/
├── app.py          ← All routes + DB init + helpers
├── models.py       ← SQLAlchemy models
├── requirements.txt
├── static/css/style.css
└── templates/
    ├── base.html
    ├── auth/       login, register
    ├── admin/      dashboard, users, clubs, events, complaints, reports, notifications
    ├── teacher/    dashboard, attendance, assignments, submissions, events, clubs, notifications
    ├── student/    dashboard, schedule, attendance, assignments, events, clubs, complaints, notifications
    └── club/       dashboard (members, roles, events, messages)
```
