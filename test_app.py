"""
test_app.py — CampusHub Test Suite
===================================
Runs completely separate from the main app.
Uses a temporary in-memory SQLite DB so your real campus.db is never touched.

Usage:
    python test_app.py                  # run all tests
    python test_app.py -v               # verbose output
    python test_app.py TestAuth         # run one class only
    python test_app.py TestAuth.test_login_success  # run one test

Requirements: same as app (flask, flask-sqlalchemy, werkzeug)
"""

import unittest
import os
import sys

# ── Point app at an in-memory test DB ─────────────────────────
os.environ['TESTING'] = '1'

# Import app but override DB before init
import app as app_module
app_module.app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
app_module.app.config['TESTING']   = True
app_module.app.config['WTF_CSRF_ENABLED'] = False

from models import db, User, StudentProfile, TeacherProfile, Subject, Timetable
from models import Event, EventEnrollment, Club, ClubRole, ClubMembership
from models import Complaint, Assignment, Submission

# ── Test base class ────────────────────────────────────────────
class BaseTestCase(unittest.TestCase):

    def setUp(self):
        """Run before every test — fresh DB, fresh client."""
        with app_module.app.app_context():
            db.create_all()
            self._seed_base_data()
        self.client = app_module.app.test_client()
        self.app = app_module.app

    def tearDown(self):
        """Run after every test — wipe everything."""
        with app_module.app.app_context():
            db.session.remove()
            db.drop_all()

    def _seed_base_data(self):
        """Create core test users and data."""
        # Admin (pre-approved)
        admin = User(full_name='Test Admin', email='admin@test.com',
                     role='admin', is_active=True, is_approved=True)
        admin.set_password('admin123')
        db.session.add(admin)

        # Teacher (pre-approved)
        teacher = User(full_name='Test Teacher', email='teacher@test.com',
                       role='teacher', is_active=True, is_approved=True)
        teacher.set_password('teacher123')
        db.session.add(teacher)
        db.session.flush()
        db.session.add(TeacherProfile(user_id=teacher.id,
                                      employee_id='EMP001',
                                      department='Computer Science'))

        # Student (pre-approved)
        student = User(full_name='Test Student', email='student@test.com',
                       role='student', is_active=True, is_approved=True)
        student.set_password('student123')
        db.session.add(student)
        db.session.flush()
        db.session.add(StudentProfile(user_id=student.id, roll_number='21CS001',
                                      branch='CS', semester=5, year=3))

        # Second student for club limit tests
        s2 = User(full_name='Student Two', email='student2@test.com',
                  role='student', is_active=True, is_approved=True)
        s2.set_password('student123')
        db.session.add(s2)
        db.session.flush()
        db.session.add(StudentProfile(user_id=s2.id, roll_number='21CS002',
                                      branch='CS', semester=5, year=3))

        db.session.commit()

    def login(self, email, password):
        return self.client.post('/login',
                                data={'email': email, 'password': password},
                                follow_redirects=True)

    def logout(self):
        return self.client.get('/logout', follow_redirects=True)

    def get_user(self, email):
        with self.app.app_context():
            return User.query.filter_by(email=email).first()


# ══════════════════════════════════════════════════════════════
#  AUTH TESTS
# ══════════════════════════════════════════════════════════════
class TestAuth(BaseTestCase):

    def test_login_page_loads(self):
        r = self.client.get('/login')
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'Sign In', r.data)

    def test_register_page_loads(self):
        r = self.client.get('/register')
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'Create Account', r.data)

    def test_login_success_admin(self):
        r = self.login('admin@test.com', 'admin123')
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'Dashboard', r.data)

    def test_login_success_teacher(self):
        r = self.login('teacher@test.com', 'teacher123')
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'Dashboard', r.data)

    def test_login_success_student(self):
        r = self.login('student@test.com', 'student123')
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'Dashboard', r.data)

    def test_login_wrong_password(self):
        r = self.login('admin@test.com', 'wrongpassword')
        self.assertIn(b'Invalid email or password', r.data)

    def test_login_wrong_email(self):
        r = self.login('nobody@test.com', 'admin123')
        self.assertIn(b'Invalid email or password', r.data)

    def test_logout(self):
        self.login('admin@test.com', 'admin123')
        r = self.logout()
        self.assertEqual(r.status_code, 200)
        # Should redirect to login
        self.assertIn(b'Sign In', r.data)

    def test_unapproved_user_cannot_login(self):
        with self.app.app_context():
            u = User(full_name='Pending User', email='pending@test.com',
                     role='student', is_active=False, is_approved=False)
            u.set_password('pass123')
            db.session.add(u)
            db.session.flush()
            db.session.add(StudentProfile(user_id=u.id, branch='CS', semester=1, year=1))
            db.session.commit()
        r = self.login('pending@test.com', 'pass123')
        self.assertIn(b'pending admin approval', r.data)

    def test_register_new_student(self):
        r = self.client.post('/register', data={
            'full_name': 'New Student', 'email': 'new@test.com',
            'password': 'pass123', 'role': 'student',
            'branch': 'CS', 'semester': '3', 'year': '2'
        }, follow_redirects=True)
        self.assertIn(b'Registration submitted', r.data)
        with self.app.app_context():
            u = User.query.filter_by(email='new@test.com').first()
            self.assertIsNotNone(u)
            self.assertFalse(u.is_approved)
            self.assertFalse(u.is_active)

    def test_cannot_self_register_as_admin(self):
        r = self.client.post('/register', data={
            'full_name': 'Fake Admin', 'email': 'fake@test.com',
            'password': 'pass123', 'role': 'admin'
        }, follow_redirects=True)
        self.assertIn(b'Cannot self-register as admin', r.data)

    def test_duplicate_email_rejected(self):
        r = self.client.post('/register', data={
            'full_name': 'Dup', 'email': 'admin@test.com',
            'password': 'pass123', 'role': 'student',
            'branch': 'CS', 'semester': '1', 'year': '1'
        }, follow_redirects=True)
        self.assertIn(b'already registered', r.data)


# ══════════════════════════════════════════════════════════════
#  ROLE GUARD TESTS
# ══════════════════════════════════════════════════════════════
class TestRoleGuards(BaseTestCase):

    def test_unauthenticated_redirects_to_login(self):
        r = self.client.get('/admin/dashboard', follow_redirects=True)
        self.assertIn(b'Sign In', r.data)

    def test_student_blocked_from_admin(self):
        self.login('student@test.com', 'student123')
        r = self.client.get('/admin/dashboard')
        self.assertEqual(r.status_code, 403)

    def test_student_blocked_from_teacher(self):
        self.login('student@test.com', 'student123')
        r = self.client.get('/teacher/dashboard')
        self.assertEqual(r.status_code, 403)

    def test_teacher_blocked_from_admin(self):
        self.login('teacher@test.com', 'teacher123')
        r = self.client.get('/admin/dashboard')
        self.assertEqual(r.status_code, 403)

    def test_teacher_blocked_from_student(self):
        self.login('teacher@test.com', 'teacher123')
        r = self.client.get('/student/dashboard')
        self.assertEqual(r.status_code, 403)

    def test_admin_blocked_from_student(self):
        self.login('admin@test.com', 'admin123')
        r = self.client.get('/student/dashboard')
        self.assertEqual(r.status_code, 403)

    def test_admin_blocked_from_teacher(self):
        self.login('admin@test.com', 'admin123')
        r = self.client.get('/teacher/dashboard')
        self.assertEqual(r.status_code, 403)


# ══════════════════════════════════════════════════════════════
#  ROUTE / PAGE LOAD TESTS
# ══════════════════════════════════════════════════════════════
class TestAdminRoutes(BaseTestCase):

    def setUp(self):
        super().setUp()
        self.login('admin@test.com', 'admin123')

    def test_admin_dashboard(self):
        self.assertEqual(self.client.get('/admin/dashboard').status_code, 200)

    def test_admin_users(self):
        self.assertEqual(self.client.get('/admin/users').status_code, 200)

    def test_admin_clubs(self):
        self.assertEqual(self.client.get('/admin/clubs').status_code, 200)

    def test_admin_events(self):
        self.assertEqual(self.client.get('/admin/events').status_code, 200)

    def test_admin_complaints(self):
        self.assertEqual(self.client.get('/admin/complaints').status_code, 200)

    def test_admin_reports(self):
        self.assertEqual(self.client.get('/admin/reports').status_code, 200)

    def test_admin_subjects(self):
        self.assertEqual(self.client.get('/admin/subjects').status_code, 200)

    def test_admin_timetable(self):
        self.assertEqual(self.client.get('/admin/timetable').status_code, 200)

    def test_admin_notifications(self):
        self.assertEqual(self.client.get('/admin/notifications').status_code, 200)

    def test_profile_page(self):
        self.assertEqual(self.client.get('/profile').status_code, 200)


class TestTeacherRoutes(BaseTestCase):

    def setUp(self):
        super().setUp()
        self.login('teacher@test.com', 'teacher123')

    def test_teacher_dashboard(self):
        self.assertEqual(self.client.get('/teacher/dashboard').status_code, 200)

    def test_teacher_attendance(self):
        self.assertEqual(self.client.get('/teacher/attendance').status_code, 200)

    def test_teacher_assignments(self):
        self.assertEqual(self.client.get('/teacher/assignments').status_code, 200)

    def test_teacher_events(self):
        self.assertEqual(self.client.get('/teacher/events').status_code, 200)

    def test_teacher_my_clubs(self):
        self.assertEqual(self.client.get('/teacher/my-clubs').status_code, 200)

    def test_teacher_complaints(self):
        self.assertEqual(self.client.get('/teacher/complaints').status_code, 200)

    def test_teacher_notifications(self):
        self.assertEqual(self.client.get('/teacher/notifications').status_code, 200)

    def test_profile_page(self):
        self.assertEqual(self.client.get('/profile').status_code, 200)


class TestStudentRoutes(BaseTestCase):

    def setUp(self):
        super().setUp()
        self.login('student@test.com', 'student123')

    def test_student_dashboard(self):
        self.assertEqual(self.client.get('/student/dashboard').status_code, 200)

    def test_student_schedule(self):
        self.assertEqual(self.client.get('/student/schedule').status_code, 200)

    def test_student_attendance(self):
        self.assertEqual(self.client.get('/student/attendance').status_code, 200)

    def test_student_assignments(self):
        self.assertEqual(self.client.get('/student/assignments').status_code, 200)

    def test_student_events(self):
        self.assertEqual(self.client.get('/student/events').status_code, 200)

    def test_student_clubs(self):
        self.assertEqual(self.client.get('/student/clubs').status_code, 200)

    def test_student_complaints(self):
        self.assertEqual(self.client.get('/student/complaints').status_code, 200)

    def test_student_notifications(self):
        self.assertEqual(self.client.get('/student/notifications').status_code, 200)

    def test_profile_page(self):
        self.assertEqual(self.client.get('/profile').status_code, 200)


# ══════════════════════════════════════════════════════════════
#  ADMIN APPROVAL FLOW TESTS
# ══════════════════════════════════════════════════════════════
class TestApprovalFlow(BaseTestCase):

    def test_admin_approves_student_with_roll_number(self):
        # Register a new student
        self.client.post('/register', data={
            'full_name': 'Approval Test', 'email': 'approval@test.com',
            'password': 'pass123', 'role': 'student',
            'branch': 'CS', 'semester': '3', 'year': '2'
        })
        with self.app.app_context():
            u = User.query.filter_by(email='approval@test.com').first()
            uid = u.id

        # Admin logs in and approves
        self.login('admin@test.com', 'admin123')
        r = self.client.post(f'/admin/users/{uid}/approve',
                             data={'roll_number': '22CS099'},
                             follow_redirects=True)
        self.assertIn(b'approved successfully', r.data)

        with self.app.app_context():
            u = User.query.get(uid)
            self.assertTrue(u.is_approved)
            self.assertTrue(u.is_active)
            self.assertEqual(u.student_profile.roll_number, '22CS099')

    def test_admin_rejects_registration(self):
        self.client.post('/register', data={
            'full_name': 'Reject Test', 'email': 'reject@test.com',
            'password': 'pass123', 'role': 'student',
            'branch': 'CS', 'semester': '1', 'year': '1'
        })
        with self.app.app_context():
            uid = User.query.filter_by(email='reject@test.com').first().id

        self.login('admin@test.com', 'admin123')
        self.client.post(f'/admin/users/{uid}/reject')

        with self.app.app_context():
            self.assertIsNone(User.query.get(uid))

    def test_approved_user_can_login(self):
        # Register
        self.client.post('/register', data={
            'full_name': 'Login After Approval', 'email': 'lap@test.com',
            'password': 'pass123', 'role': 'student',
            'branch': 'CS', 'semester': '1', 'year': '1'
        })
        with self.app.app_context():
            uid = User.query.filter_by(email='lap@test.com').first().id

        # Approve as admin
        self.login('admin@test.com', 'admin123')
        self.client.post(f'/admin/users/{uid}/approve', data={'roll_number': 'R001'})
        self.logout()

        # Now login as that student
        r = self.login('lap@test.com', 'pass123')
        self.assertIn(b'Dashboard', r.data)


# ══════════════════════════════════════════════════════════════
#  PROFILE TESTS
# ══════════════════════════════════════════════════════════════
class TestProfile(BaseTestCase):

    def test_update_name(self):
        self.login('student@test.com', 'student123')
        r = self.client.post('/profile', data={
            'action': 'update_info',
            'full_name': 'Updated Name',
            'branch': 'CS', 'semester': '5', 'year': '3'
        }, follow_redirects=True)
        self.assertIn(b'Profile updated', r.data)
        with self.app.app_context():
            u = User.query.filter_by(email='student@test.com').first()
            self.assertEqual(u.full_name, 'Updated Name')

    def test_change_password_success(self):
        self.login('student@test.com', 'student123')
        r = self.client.post('/profile', data={
            'action': 'change_password',
            'current_password': 'student123',
            'new_password': 'newpass456',
            'confirm_password': 'newpass456'
        }, follow_redirects=True)
        self.assertIn(b'Password changed', r.data)

    def test_change_password_wrong_current(self):
        self.login('student@test.com', 'student123')
        r = self.client.post('/profile', data={
            'action': 'change_password',
            'current_password': 'wrongpassword',
            'new_password': 'newpass456',
            'confirm_password': 'newpass456'
        }, follow_redirects=True)
        self.assertIn(b'Current password is incorrect', r.data)

    def test_change_password_mismatch(self):
        self.login('student@test.com', 'student123')
        r = self.client.post('/profile', data={
            'action': 'change_password',
            'current_password': 'student123',
            'new_password': 'newpass456',
            'confirm_password': 'differentpass'
        }, follow_redirects=True)
        self.assertIn(b'do not match', r.data)


# ══════════════════════════════════════════════════════════════
#  SUBJECT & TIMETABLE TESTS
# ══════════════════════════════════════════════════════════════
class TestSubjectTimetable(BaseTestCase):

    def setUp(self):
        super().setUp()
        self.login('admin@test.com', 'admin123')

    def test_create_subject(self):
        with self.app.app_context():
            tid = User.query.filter_by(email='teacher@test.com').first().id
        r = self.client.post('/admin/subjects', data={
            'name': 'Data Structures', 'code': 'CS301',
            'branch': 'CS', 'semester': '5', 'teacher_id': str(tid)
        }, follow_redirects=True)
        self.assertIn(b'Subject created', r.data)
        with self.app.app_context():
            self.assertIsNotNone(Subject.query.filter_by(code='CS301').first())

    def test_duplicate_subject_code_rejected(self):
        with self.app.app_context():
            db.session.add(Subject(name='Existing', code='CS301', branch='CS', semester=5))
            db.session.commit()
        r = self.client.post('/admin/subjects', data={
            'name': 'Another', 'code': 'CS301', 'branch': 'CS', 'semester': '5'
        }, follow_redirects=True)
        self.assertIn(b'already exists', r.data)

    def test_add_timetable_slot(self):
        with self.app.app_context():
            subj = Subject(name='OS', code='CS302', branch='CS', semester=5)
            db.session.add(subj); db.session.commit()
            sid = subj.id
        r = self.client.post('/admin/timetable', data={
            'subject_id': str(sid), 'day_of_week': 'Monday',
            'start_time': '09:00', 'end_time': '10:00', 'room': 'Room 101'
        }, follow_redirects=True)
        self.assertIn(b'Timetable slot added', r.data)
        with self.app.app_context():
            self.assertEqual(Timetable.query.filter_by(subject_id=sid).count(), 1)

    def test_delete_subject(self):
        with self.app.app_context():
            subj = Subject(name='To Delete', code='DEL001', branch='CS', semester=1)
            db.session.add(subj); db.session.commit(); sid = subj.id
        self.client.post(f'/admin/subjects/{sid}/delete')
        with self.app.app_context():
            self.assertIsNone(Subject.query.get(sid))


# ══════════════════════════════════════════════════════════════
#  BUSINESS RULE TESTS
# ══════════════════════════════════════════════════════════════
class TestBusinessRules(BaseTestCase):

    def _create_clubs(self, n):
        """Create n clubs and return their IDs."""
        clubs = []
        with self.app.app_context():
            for i in range(n):
                c = Club(name=f'Test Club {i}')
                db.session.add(c); db.session.commit()
                clubs.append(c.id)
        return clubs

    def test_student_cannot_join_more_than_2_clubs(self):
        club_ids = self._create_clubs(3)
        self.login('student@test.com', 'student123')

        # Join club 0 and club 1
        self.client.post(f'/student/clubs/{club_ids[0]}/join', follow_redirects=True)
        self.client.post(f'/student/clubs/{club_ids[1]}/join', follow_redirects=True)

        # Manually activate memberships (bypasses pending state for test)
        with self.app.app_context():
            uid = User.query.filter_by(email='student@test.com').first().id
            ClubMembership.query.filter_by(student_id=uid).update({'status': 'active'})
            db.session.commit()

        # Try to join club 2 — should be blocked
        r = self.client.post(f'/student/clubs/{club_ids[2]}/join', follow_redirects=True)
        self.assertIn(b'cannot join more than 2', r.data)

    def test_student_cannot_hold_title_role_in_two_clubs(self):
        club_ids = self._create_clubs(2)
        with self.app.app_context():
            uid = User.query.filter_by(email='student@test.com').first().id
            # Add to both clubs as active member
            for cid in club_ids:
                db.session.add(ClubMembership(club_id=cid, student_id=uid, status='active'))
            # Create title roles
            roles = []
            for cid in club_ids:
                r = ClubRole(club_id=cid, role_name='Head', is_title_role=True)
                db.session.add(r); db.session.flush(); roles.append(r.id)
            # Assign title role in club 0
            m = ClubMembership.query.filter_by(club_id=club_ids[0], student_id=uid).first()
            m.club_role_id = roles[0]
            db.session.commit()
            cm1_id = ClubMembership.query.filter_by(club_id=club_ids[1], student_id=uid).first().id
            role1_id = roles[1]

        # Admin tries to assign title role in club 1 — should fail
        self.login('admin@test.com', 'admin123')
        # Create teacher as club admin
        with self.app.app_context():
            tid = User.query.filter_by(email='teacher@test.com').first().id
            Club.query.get(club_ids[1]).club_admin_id = tid
            db.session.commit()
        self.logout()

        self.login('teacher@test.com', 'teacher123')
        r = self.client.post(f'/club/{club_ids[1]}/member/{cm1_id}/assign-role',
                             data={'role_id': str(role1_id)}, follow_redirects=True)
        self.assertIn(b'title role', r.data)

    def test_schedule_clash_blocks_event_enroll(self):
        with self.app.app_context():
            # Create subject and timetable slot on Monday 09:00-10:00
            subj = Subject(name='Math', code='M101', branch='CS', semester=5)
            db.session.add(subj); db.session.commit()
            db.session.add(Timetable(subject_id=subj.id, day_of_week='Monday',
                                     start_time='09:00', end_time='10:00'))

            # Create event on a Monday overlapping the class
            from datetime import date
            # Find next Monday
            import datetime as dt
            today = dt.date.today()
            days_ahead = 0 - today.weekday()
            if days_ahead <= 0: days_ahead += 7
            next_monday = today + dt.timedelta(days=days_ahead)

            uid = User.query.filter_by(email='teacher@test.com').first().id
            ev = Event(title='Clash Event', event_date=next_monday,
                       start_time='09:30', end_time='11:00',
                       created_by=uid, approval_status='approved')
            db.session.add(ev); db.session.commit()
            ev_id = ev.id

        self.login('student@test.com', 'student123')
        r = self.client.post(f'/student/events/{ev_id}/enroll', follow_redirects=True)
        self.assertIn(b'Clashes with class', r.data)

    def test_no_clash_allows_enroll(self):
        with self.app.app_context():
            import datetime as dt
            today = dt.date.today()
            days_ahead = 4 - today.weekday()  # Friday
            if days_ahead <= 0: days_ahead += 7
            next_friday = today + dt.timedelta(days=days_ahead)
            uid = User.query.filter_by(email='teacher@test.com').first().id
            ev = Event(title='Free Event', event_date=next_friday,
                       start_time='14:00', end_time='16:00',
                       created_by=uid, approval_status='approved')
            db.session.add(ev); db.session.commit()
            ev_id = ev.id

        self.login('student@test.com', 'student123')
        r = self.client.post(f'/student/events/{ev_id}/enroll', follow_redirects=True)
        self.assertIn(b'Enrolled', r.data)


# ══════════════════════════════════════════════════════════════
#  FORM SUBMISSION TESTS
# ══════════════════════════════════════════════════════════════
class TestFormSubmissions(BaseTestCase):

    def test_student_submit_complaint(self):
        self.login('student@test.com', 'student123')
        r = self.client.post('/student/complaints', data={
            'against_role': 'general',
            'title': 'Test Complaint',
            'description': 'This is a test complaint description.'
        }, follow_redirects=True)
        self.assertIn(b'Complaint submitted', r.data)
        with self.app.app_context():
            self.assertEqual(Complaint.query.count(), 1)

    def test_admin_respond_complaint(self):
        # Create complaint first
        with self.app.app_context():
            uid = User.query.filter_by(email='student@test.com').first().id
            c = Complaint(raised_by=uid, title='Test', description='Test desc')
            db.session.add(c); db.session.commit(); cid = c.id

        self.login('admin@test.com', 'admin123')
        r = self.client.post(f'/admin/complaints/{cid}/respond', data={
            'status': 'resolved',
            'response': 'Issue has been resolved.'
        }, follow_redirects=True)
        self.assertIn(b'updated', r.data)
        with self.app.app_context():
            self.assertEqual(Complaint.query.get(cid).status, 'resolved')

    def test_teacher_post_assignment(self):
        with self.app.app_context():
            tid = User.query.filter_by(email='teacher@test.com').first().id
            subj = Subject(name='CS', code='CS501', branch='CS', semester=5, teacher_id=tid)
            db.session.add(subj); db.session.commit(); sid = subj.id

        self.login('teacher@test.com', 'teacher123')
        r = self.client.post('/teacher/assignments', data={
            'subject_id': str(sid),
            'title': 'Test Assignment',
            'description': 'Do this.',
            'deadline': '2099-12-01T23:59',
            'max_marks': '100'
        }, follow_redirects=True)
        self.assertIn(b'Assignment posted', r.data)
        with self.app.app_context():
            self.assertEqual(Assignment.query.count(), 1)

    def test_admin_create_subject(self):
        self.login('admin@test.com', 'admin123')
        r = self.client.post('/admin/subjects', data={
            'name': 'Algorithms', 'code': 'CS401',
            'branch': 'CS', 'semester': '7'
        }, follow_redirects=True)
        self.assertIn(b'Subject created', r.data)

    def test_admin_review_event_approve(self):
        with self.app.app_context():
            import datetime as dt
            uid = User.query.filter_by(email='teacher@test.com').first().id
            ev = Event(title='Pending Event', event_date=dt.date(2099, 1, 1),
                       start_time='10:00', end_time='12:00',
                       created_by=uid, approval_status='pending_main_admin')
            db.session.add(ev); db.session.commit(); eid = ev.id

        self.login('admin@test.com', 'admin123')
        r = self.client.post(f'/admin/events/{eid}/review',
                             data={'action': 'approve', 'rejection_note': ''},
                             follow_redirects=True)
        self.assertIn(b'approved', r.data)
        with self.app.app_context():
            self.assertEqual(Event.query.get(eid).approval_status, 'approved')

    def test_student_request_club(self):
        self.login('student@test.com', 'student123')
        r = self.client.post('/student/clubs', data={
            'name': 'Photography Club',
            'description': 'For photography lovers'
        }, follow_redirects=True)
        self.assertIn(b'Club request submitted', r.data)
        from models import ClubRequest
        with self.app.app_context():
            self.assertEqual(ClubRequest.query.count(), 1)

    def test_admin_broadcast(self):
        self.login('admin@test.com', 'admin123')
        r = self.client.post('/admin/announce', data={
            'title': 'Test Broadcast',
            'body': 'This is a test announcement.'
        }, follow_redirects=True)
        self.assertIn(b'Broadcast sent', r.data)
        with self.app.app_context():
            from models import Notification
            self.assertGreater(Notification.query.count(), 0)


# ══════════════════════════════════════════════════════════════
#  MAIN
# ══════════════════════════════════════════════════════════════
if __name__ == '__main__':
    print("=" * 60)
    print("  CampusHub Test Suite")
    print("  Tests run against in-memory DB — your data is safe")
    print("=" * 60)
    print()
    unittest.main(verbosity=2)
