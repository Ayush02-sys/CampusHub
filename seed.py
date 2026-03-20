"""
seed.py — CampusHub Demo Data Seeder
=====================================
Populates the database with realistic demo data so you can
test every feature of the app immediately after setup.

What gets created:
  - 1 Admin
  - 3 Teachers  (1 with Organiser privilege, 1 as Club Admin)
  - 5 Students  (all pre-approved with roll numbers)
  - 4 Subjects  (CS branch, Semester 5)
  - Timetable   (weekly slots for each subject)
  - 1 Club      (Coding Club, with roles and members)
  - 1 Approved Event  (Annual Hackathon — students can enroll)
  - 1 Pending Event   (waiting for admin approval)
  - 2 Assignments     (one upcoming, one past deadline)
  - 1 Submission      (Arjun submitted Assignment 1)
  - 2 Complaints      (one pending, one resolved)
  - Sample Notifications for all users

Usage:
    python seed.py              → seeds the DB (skips if data exists)
    python seed.py --reset      → wipes DB and re-seeds fresh

Credentials after seeding (all passwords: password123):
    admin@campus.edu    — Main Admin
    ramesh@campus.edu   — Teacher + Organiser
    priya@campus.edu    — Teacher + Club Admin (Coding Club)
    anil@campus.edu     — Teacher (regular)
    arjun@campus.edu    — Student (Club Head, Coding Club)
    neha@campus.edu     — Student (Club Secretary, Coding Club)
    ravi@campus.edu     — Student (Club Member)
    sneha@campus.edu    — Student (not in any club)
    vikram@campus.edu   — Student (not in any club)
"""

import sys
import os
from datetime import datetime, date, timedelta

# ── Make sure we can import from the same folder ─────────────
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import app
from models import (db, User, StudentProfile, TeacherProfile, Subject,
                    Timetable, Event, EventEnrollment, Attendance,
                    Assignment, Submission, Club, ClubRole, ClubMembership,
                    Complaint, Notification)

# ─────────────────────────────────────────────────────────────
#  HELPERS
# ─────────────────────────────────────────────────────────────

def make_user(full_name, email, password, role,
              is_active=True, is_approved=True):
    """Create a User and return it (not yet committed)."""
    u = User(full_name=full_name, email=email,
             role=role, is_active=is_active, is_approved=is_approved)
    u.set_password(password)
    db.session.add(u)
    return u


def get_next_weekday(weekday_name):
    """Return the next date for a given weekday name, at least 7 days ahead."""
    days = ['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday']
    target = days.index(weekday_name)
    today  = date.today()
    days_ahead = (target - today.weekday()) % 7
    if days_ahead < 7:
        days_ahead += 7
    return today + timedelta(days=days_ahead)


# ─────────────────────────────────────────────────────────────
#  SEED FUNCTION
# ─────────────────────────────────────────────────────────────

def seed():
    with app.app_context():

        # ── Guard: don't seed twice ───────────────────────────
        # If any non-admin user already exists, stop
        existing = User.query.filter(User.role != 'admin').first()
        if existing:
            print("⚠  Data already exists. Run with --reset to wipe and re-seed.")
            print("   Example: python seed.py --reset")
            return

        print("🌱 Seeding CampusHub demo data...")
        print()

        # ══════════════════════════════════════════════════════
        # 1. ADMIN
        # ══════════════════════════════════════════════════════
        # Admin is already created by app.py on first run.
        # We just fetch it here so we can use its ID later.
        admin = User.query.filter_by(role='admin').first()
        if not admin:
            # Fallback: create if somehow missing
            admin = make_user('Main Admin', 'admin@campus.edu',
                              'password123', 'admin')
            db.session.flush()
        else:
            # Update password to match seed credentials
            admin.set_password('password123')

        print(f"  ✓ Admin:    {admin.email}")

        # ══════════════════════════════════════════════════════
        # 2. TEACHERS
        # ══════════════════════════════════════════════════════

        # Teacher 1: Ramesh — has Organiser privilege (can create college-wide events)
        ramesh = make_user('Prof. Ramesh Kumar', 'ramesh@campus.edu',
                           'password123', 'teacher')
        db.session.flush()
        db.session.add(TeacherProfile(
            user_id=ramesh.id,
            employee_id='EMP001',
            department='Computer Science',
            is_organiser=True        # can create and publish events directly
        ))

        # Teacher 2: Priya — Club Admin for Coding Club, no organiser privilege
        priya = make_user('Dr. Priya Sharma', 'priya@campus.edu',
                          'password123', 'teacher')
        db.session.flush()
        db.session.add(TeacherProfile(
            user_id=priya.id,
            employee_id='EMP002',
            department='Computer Science',
            is_organiser=False
        ))

        # Teacher 3: Anil — regular teacher, teaches Electronics subjects
        anil = make_user('Prof. Anil Mehta', 'anil@campus.edu',
                         'password123', 'teacher')
        db.session.flush()
        db.session.add(TeacherProfile(
            user_id=anil.id,
            employee_id='EMP003',
            department='Electronics',
            is_organiser=False
        ))

        db.session.commit()
        print(f"  ✓ Teacher:  {ramesh.email} (Organiser)")
        print(f"  ✓ Teacher:  {priya.email}  (Club Admin)")
        print(f"  ✓ Teacher:  {anil.email}")

        # ══════════════════════════════════════════════════════
        # 3. STUDENTS  (all CS, Semester 5)
        # ══════════════════════════════════════════════════════

        students_data = [
            # (full_name, email, roll_number)
            ('Arjun Singh',   'arjun@campus.edu',  '21CS001'),  # Club Head
            ('Neha Gupta',    'neha@campus.edu',   '21CS002'),  # Club Secretary
            ('Ravi Patel',    'ravi@campus.edu',   '21CS003'),  # Club Member
            ('Sneha Joshi',   'sneha@campus.edu',  '21CS004'),  # Not in club
            ('Vikram Yadav',  'vikram@campus.edu', '21CS005'),  # Not in club
        ]

        student_objs = {}
        for full_name, email, roll in students_data:
            u = make_user(full_name, email, 'password123', 'student')
            db.session.flush()
            db.session.add(StudentProfile(
                user_id=u.id,
                roll_number=roll,
                branch='CS',
                semester=5,
                year=3
            ))
            student_objs[email] = u

        db.session.commit()
        for email in student_objs:
            print(f"  ✓ Student:  {email}")

        # Shortcuts for commonly referenced students
        arjun  = student_objs['arjun@campus.edu']
        neha   = student_objs['neha@campus.edu']
        ravi   = student_objs['ravi@campus.edu']
        sneha  = student_objs['sneha@campus.edu']
        vikram = student_objs['vikram@campus.edu']

        # ══════════════════════════════════════════════════════
        # 4. SUBJECTS  (CS branch, Semester 5)
        # ══════════════════════════════════════════════════════
        print()

        subjects_data = [
            # (name, code, teacher)
            ('Data Structures & Algorithms', 'CS501', ramesh),
            ('Operating Systems',            'CS502', priya),
            ('Computer Networks',            'CS503', ramesh),
            ('Database Management Systems',  'CS504', priya),
        ]

        subject_objs = {}
        for name, code, teacher in subjects_data:
            s = Subject(name=name, code=code, branch='CS',
                        semester=5, teacher_id=teacher.id)
            db.session.add(s)
            db.session.flush()
            subject_objs[code] = s
            print(f"  ✓ Subject:  {code} — {name}")

        db.session.commit()

        # ══════════════════════════════════════════════════════
        # 5. TIMETABLE  (weekly recurring slots)
        #    Each slot: subject, day, start, end, room
        # ══════════════════════════════════════════════════════
        print()

        timetable_data = [
            # (subject_code, day,         start,  end,    room)
            ('CS501', 'Monday',    '09:00', '10:00', 'Room 101'),
            ('CS502', 'Monday',    '10:00', '11:00', 'Room 102'),
            ('CS503', 'Tuesday',   '09:00', '10:00', 'Room 101'),
            ('CS501', 'Wednesday', '11:00', '12:00', 'Room 101'),
            ('CS502', 'Thursday',  '09:00', '10:00', 'Room 103'),
            ('CS503', 'Friday',    '10:00', '11:00', 'Room 101'),
            ('CS504', 'Monday',    '11:00', '12:00', 'Room 201'),
            ('CS504', 'Wednesday', '09:00', '10:00', 'Room 201'),
        ]

        for code, day, start, end, room in timetable_data:
            db.session.add(Timetable(
                subject_id=subject_objs[code].id,
                day_of_week=day,
                start_time=start,
                end_time=end,
                room=room
            ))
            print(f"  ✓ Slot:     {code} — {day} {start}–{end} ({room})")

        db.session.commit()

        # ══════════════════════════════════════════════════════
        # 6. CLUB  (Coding Club)
        #    - Priya is Club Admin (teacher)
        #    - Arjun is Club Head (title role)
        #    - Neha is Club Secretary (title role)
        #    - Ravi is a plain member
        # ══════════════════════════════════════════════════════
        print()

        club = Club(
            name='Coding Club',
            description='For competitive programmers, hackathon lovers, and open-source contributors.',
            club_admin_id=priya.id   # Priya manages this club
        )
        db.session.add(club)
        db.session.flush()

        # Custom roles defined by Club Admin (Priya)
        role_head = ClubRole(club_id=club.id, role_name='Club Head',
                             is_title_role=True)   # title = can only hold in 1 club
        role_sec  = ClubRole(club_id=club.id, role_name='Secretary',
                             is_title_role=True)
        role_pr   = ClubRole(club_id=club.id, role_name='PR Head',
                             is_title_role=False)  # not a title role = can hold in multiple clubs

        db.session.add_all([role_head, role_sec, role_pr])
        db.session.flush()

        # Add members
        # Arjun: Club Head (title role, active)
        db.session.add(ClubMembership(
            club_id=club.id, student_id=arjun.id,
            club_role_id=role_head.id, status='active'
        ))
        # Neha: Secretary (title role, active)
        db.session.add(ClubMembership(
            club_id=club.id, student_id=neha.id,
            club_role_id=role_sec.id, status='active'
        ))
        # Ravi: plain member (active)
        db.session.add(ClubMembership(
            club_id=club.id, student_id=ravi.id,
            club_role_id=None, status='active'
        ))
        # Sneha: pending approval (join request not yet accepted)
        db.session.add(ClubMembership(
            club_id=club.id, student_id=sneha.id,
            club_role_id=None, status='pending'
        ))

        db.session.commit()
        print(f"  ✓ Club:     Coding Club (Admin: Priya)")
        print(f"  ✓ Role:     Club Head → Arjun (title)")
        print(f"  ✓ Role:     Secretary → Neha (title)")
        print(f"  ✓ Member:   Ravi (active)")
        print(f"  ✓ Member:   Sneha (pending approval)")

        # ══════════════════════════════════════════════════════
        # 7. EVENTS
        # ══════════════════════════════════════════════════════
        print()

        # Event 1: Annual Hackathon — already APPROVED (by Ramesh as organiser)
        # This is the core use-case: students enroll, teacher sees badge during attendance
        hackathon_date = get_next_weekday('Friday')
        hackathon = Event(
            title='Annual Hackathon 2025',
            description='A 24-hour hackathon open to all CS students. '
                        'Sign up to get your attendance automatically excused for that day.',
            event_date=hackathon_date,
            start_time='08:00',
            end_time='20:00',
            venue='Innovation Lab, Block C',
            created_by=ramesh.id,
            approval_status='approved'   # Ramesh is organiser, so it's auto-approved
        )
        db.session.add(hackathon)
        db.session.flush()

        # Enroll Arjun and Neha in the hackathon
        # When Ramesh takes CS501 attendance on Friday, he'll see the badge for them
        db.session.add(EventEnrollment(event_id=hackathon.id, student_id=arjun.id))
        db.session.add(EventEnrollment(event_id=hackathon.id, student_id=neha.id))

        # Event 2: Club workshop — created by Arjun (Club Head), waiting for Priya to forward to Admin
        workshop_date = get_next_weekday('Saturday')
        workshop = Event(
            title='Python & Flask Workshop',
            description='Hands-on workshop on building web apps with Python and Flask.',
            event_date=workshop_date,
            start_time='10:00',
            end_time='16:00',
            venue='Computer Lab 2',
            created_by=arjun.id,
            club_id=club.id,
            approval_status='pending_club_admin'   # Arjun submitted, Priya needs to forward to Admin
        )
        db.session.add(workshop)

        db.session.commit()
        print(f"  ✓ Event:    Annual Hackathon ({hackathon_date}) — Approved")
        print(f"             Arjun and Neha enrolled")
        print(f"  ✓ Event:    Python Workshop ({workshop_date}) — Pending Club Admin")

        # ══════════════════════════════════════════════════════
        # 8. ASSIGNMENTS
        # ══════════════════════════════════════════════════════
        print()

        # Assignment 1: upcoming deadline (Ramesh posted for CS501)
        a1 = Assignment(
            subject_id=subject_objs['CS501'].id,
            teacher_id=ramesh.id,
            title='Assignment 1: Linked List Implementation',
            description='Implement singly and doubly linked list with all standard operations '
                        '(insert, delete, search, reverse) in C++. Submit as a .cpp file.',
            deadline=datetime.now() + timedelta(days=7),   # due in 7 days
            max_marks=50
        )
        db.session.add(a1)
        db.session.flush()

        # Arjun has already submitted Assignment 1
        db.session.add(Submission(
            assignment_id=a1.id,
            student_id=arjun.id,
            file_path=None,           # no actual file in demo
            status='submitted'
        ))

        # Assignment 2: past deadline (Priya posted for CS502)
        a2 = Assignment(
            subject_id=subject_objs['CS502'].id,
            teacher_id=priya.id,
            title='Assignment 2: Process Scheduling Analysis',
            description='Compare FCFS, SJF, Round Robin and Priority scheduling algorithms. '
                        'Submit a PDF report with Gantt charts.',
            deadline=datetime.now() - timedelta(days=3),   # deadline passed 3 days ago
            max_marks=40
        )
        db.session.add(a2)

        db.session.commit()
        print(f"  ✓ Assignment: {a1.title[:40]}… (due in 7 days)")
        print(f"             Arjun submitted ✓")
        print(f"  ✓ Assignment: {a2.title[:40]}… (deadline passed)")

        # ══════════════════════════════════════════════════════
        # 9. ATTENDANCE  (a few historical records)
        #    Demonstrates the event_excused status
        # ══════════════════════════════════════════════════════

        # Last Monday's CS501 class attendance
        last_monday = date.today() - timedelta(days=(date.today().weekday() + 7) % 7 + 7)
        cs501 = subject_objs['CS501']

        attendance_records = [
            # (student,  status)
            (arjun,  'present'),
            (neha,   'present'),
            (ravi,   'absent'),
            (sneha,  'present'),
            (vikram, 'late'),
        ]
        for student, status in attendance_records:
            db.session.add(Attendance(
                student_id=student.id,
                subject_id=cs501.id,
                date=last_monday,
                status=status,
                marked_by=ramesh.id
            ))

        db.session.commit()
        print(f"\n  ✓ Attendance: CS501 on {last_monday} (5 records)")

        # ══════════════════════════════════════════════════════
        # 10. COMPLAINTS
        # ══════════════════════════════════════════════════════
        print()

        # Complaint 1: Ravi raised a general complaint, still pending
        c1 = Complaint(
            raised_by=ravi.id,
            against_role='general',
            title='Library Books Not Available',
            description='The prescribed textbooks for CS501 have not been available in the library '
                        'for the past 3 weeks. Students are unable to prepare for exams.',
            status='pending'
        )
        db.session.add(c1)

        # Complaint 2: Neha raised one against a teacher, already resolved
        c2 = Complaint(
            raised_by=neha.id,
            against_role='teacher',
            target_id=anil.id,
            title='Lab Session Cancelled Without Notice',
            description='The electronics lab session was cancelled without prior notification. '
                        'Students had already travelled to college.',
            status='resolved',
            response='Apologies for the inconvenience. The lab session has been rescheduled '
                     'for next week. Faculty has been reminded about prior notification.',
            resolved_by=admin.id
        )
        db.session.add(c2)

        db.session.commit()
        print(f"  ✓ Complaint: '{c1.title[:40]}…' (pending)")
        print(f"  ✓ Complaint: '{c2.title[:40]}…' (resolved)")

        # ══════════════════════════════════════════════════════
        # 11. NOTIFICATIONS  (sample inbox entries)
        # ══════════════════════════════════════════════════════
        print()

        notifications = [
            # (recipient,  title,                                     body,                                    type)
            (arjun,  'New Assignment Posted',
             'Assignment 1: Linked List Implementation — Due in 7 days.',
             'assignment'),
            (arjun,  'Hackathon Enrollment Confirmed',
             f'You are enrolled in Annual Hackathon on {hackathon_date}. '
              'Teachers will see you as Event Excused during that day.',
             'event'),
            (neha,   'New Assignment Posted',
             'Assignment 1: Linked List Implementation — Due in 7 days.',
             'assignment'),
            (priya,  'New Event Request: Python & Flask Workshop',
             'Arjun Singh has submitted an event request. Please review and forward to Admin.',
             'event'),
            (admin,  'New Registration: Pending Approval',
             'There are no pending approvals right now — this is a demo notification.',
             'system'),
            (ramesh, 'Assignment Submission Received',
             'Arjun Singh submitted Assignment 1: Linked List Implementation.',
             'assignment'),
        ]

        for recipient, title, body, ntype in notifications:
            db.session.add(Notification(
                recipient_id=recipient.id,
                sender_id=admin.id,
                type=ntype,
                title=title,
                body=body,
                is_read=False    # all unread so badge shows on login
            ))

        db.session.commit()
        print(f"  ✓ Notifications: {len(notifications)} sample entries seeded")

        # ══════════════════════════════════════════════════════
        # SUMMARY
        # ══════════════════════════════════════════════════════
        print()
        print("=" * 55)
        print("  ✅  Seed complete!")
        print("=" * 55)
        print()
        print("  All passwords: password123")
        print()
        print("  ROLE        EMAIL")
        print("  ─────────── ────────────────────────────")
        print("  Admin       admin@campus.edu")
        print("  Teacher     ramesh@campus.edu  (Organiser)")
        print("  Teacher     priya@campus.edu   (Club Admin)")
        print("  Teacher     anil@campus.edu")
        print("  Student     arjun@campus.edu   (Club Head)")
        print("  Student     neha@campus.edu    (Club Secretary)")
        print("  Student     ravi@campus.edu    (Member)")
        print("  Student     sneha@campus.edu")
        print("  Student     vikram@campus.edu")
        print()
        print("  Quick demo flow:")
        print("  1. Login as arjun → Events → Enroll in Hackathon")
        print("  2. Login as ramesh → Attendance → mark CS501 on Hackathon day")
        print("     → Arjun appears with 📍 Event Excused badge")
        print("  3. Login as admin → Users → Approve pending registrations")
        print("  4. Login as priya → My Clubs → Coding Club → forward workshop event")
        print()


# ─────────────────────────────────────────────────────────────
#  RESET FUNCTION
# ─────────────────────────────────────────────────────────────

def reset():
    """Drop all tables, recreate, then seed fresh."""
    with app.app_context():
        print("🗑  Dropping all tables...")
        db.drop_all()
        print("🔨 Recreating tables...")
        db.create_all()
        # Recreate admin (normally done by app.py on startup)
        a = User(full_name='Main Admin', email='admin@campus.edu',
                 role='admin', is_active=True, is_approved=True)
        a.set_password('password123')
        db.session.add(a)
        db.session.commit()
        print()


# ─────────────────────────────────────────────────────────────
#  ENTRY POINT
# ─────────────────────────────────────────────────────────────

if __name__ == '__main__':
    if '--reset' in sys.argv:
        reset()
    seed()
