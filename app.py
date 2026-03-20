"""
app.py — CampusHub Main Application
=====================================
Single-file Flask application. Contains:
  - App configuration
  - Database initialisation (auto-runs on first startup)
  - Helper functions (notifications, clash check, club rules)
  - Auth decorators (login_required, role guards)
  - Context processor (injects globals into every template)
  - All routes grouped by role: Auth -> Admin -> Teacher -> Student -> Club

To run:
    python app.py

On first run:
    - campus.db is created automatically
    - Admin account seeded: admin@campus.edu / admin123
    - For full demo data: python seed.py
"""

import os
from datetime import datetime, date
from functools import wraps

from flask import (Flask, render_template, request, redirect,
                   url_for, session, flash, g)
from werkzeug.utils import secure_filename

# Import all SQLAlchemy models from models.py
from models import (db, User, StudentProfile, TeacherProfile, Subject,
                    Timetable, Event, EventEnrollment, Attendance,
                    Assignment, Submission, Club, ClubRole, ClubMembership,
                    ClubRequest, Complaint, Notification, ClubMessage)


# ─────────────────────────────────────────────────────────────
# APP CONFIGURATION
# ─────────────────────────────────────────────────────────────

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

app = Flask(__name__)

# Secret key used to sign session cookies. Change in production.
app.secret_key = 'campushub-secret-2025'

# SQLite database stored as campus.db in the project root folder
app.config['SQLALCHEMY_DATABASE_URI']        = f"sqlite:///{os.path.join(BASE_DIR, 'campus.db')}"
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Where uploaded assignment files are saved (inside static/ so they can be served)
app.config['UPLOAD_FOLDER']       = os.path.join(BASE_DIR, 'static', 'uploads')
app.config['MAX_CONTENT_LENGTH']  = 16 * 1024 * 1024   # 16 MB max upload

# Allowed file types for assignment submissions
ALLOWED_EXT = {'pdf', 'doc', 'docx', 'png', 'jpg', 'jpeg', 'zip'}

# Create uploads folder on startup if it doesn't exist
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# Register SQLAlchemy with this Flask app
db.init_app(app)


# ─────────────────────────────────────────────────────────────
# DATABASE INITIALISATION
# Runs automatically each time app.py starts.
# db.create_all() is safe to call multiple times — skips existing tables.
# Seeds the default admin account only if no admin exists yet.
# ─────────────────────────────────────────────────────────────

with app.app_context():
    # Create all tables defined in models.py
    db.create_all()

    # Seed admin only on very first run (when the table is empty)
    if not User.query.filter_by(role='admin').first():
        admin = User(
            full_name ='Main Admin',
            email     ='admin@campus.edu',
            role      ='admin',
            is_active =True,
            is_approved=True       # admin bypasses the approval flow
        )
        admin.set_password('admin123')
        db.session.add(admin)
        db.session.commit()


# ─────────────────────────────────────────────────────────────
# HELPERS
# Small reusable functions called by multiple routes.
# ─────────────────────────────────────────────────────────────

def allowed_file(filename):
    """Return True if the file extension is in the allowed set."""
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXT


def send_notification(recipient_id, title, body, ntype, sender_id=None):
    """
    Create a single notification for one user.
    ntype categories: 'assignment' | 'event' | 'complaint' | 'club' | 'system' | 'announcement'
    """
    db.session.add(Notification(
        recipient_id=recipient_id, sender_id=sender_id,
        type=ntype, title=title, body=body
    ))
    db.session.commit()


def broadcast(title, body, ntype, sender_id=None):
    """Send the same notification to every active user. Used for announcements."""
    for u in User.query.filter_by(is_active=True).all():
        db.session.add(Notification(
            recipient_id=u.id, sender_id=sender_id,
            type=ntype, title=title, body=body
        ))
    db.session.commit()


def check_schedule_clash(student_id, event):
    """
    Check if an event overlaps with a student's timetable or existing event enrollments.
    Uses the standard interval overlap formula: A.start < B.end AND A.end > B.start
    Returns (True, reason) if clashing, (False, None) if clear.
    """
    profile = StudentProfile.query.filter_by(user_id=student_id).first()
    if not profile:
        return False, None

    day_name = event.event_date.strftime('%A')   # e.g. "Monday"

    # Check timetable: does any class in this branch/semester overlap the event?
    timetable_clash = (Timetable.query.join(Subject)
        .filter(Subject.branch==profile.branch, Subject.semester==profile.semester,
                Timetable.day_of_week==day_name,
                Timetable.start_time < event.end_time,    # class starts before event ends
                Timetable.end_time   > event.start_time)  # class ends after event starts
        .first())
    if timetable_clash:
        return True, f"Clashes with class: {timetable_clash.subject.name}"

    # Check other enrolled events on the same day
    event_clash = (EventEnrollment.query.join(Event)
        .filter(EventEnrollment.student_id==student_id,
                Event.event_date==event.event_date,
                Event.start_time < event.end_time,
                Event.end_time   > event.start_time,
                Event.approval_status=='approved',
                Event.id != event.id)   # exclude the event being enrolled in
        .first())
    if event_clash:
        return True, f"Clashes with event: {event_clash.event.title}"

    return False, None


def check_club_eligibility(student_id, club_id):
    """
    Check whether a student can join a club.
    Rules: cannot already be a member, max 2 active clubs per student.
    Returns (True, None) if eligible, (False, error_message) if blocked.
    """
    # Already a member (active or pending approval)?
    if ClubMembership.query.filter(
        ClubMembership.student_id==student_id,
        ClubMembership.club_id==club_id,
        ClubMembership.status.in_(['active','pending'])
    ).first():
        return False, 'Already a member of this club.'

    # Reached 2-club limit?
    if ClubMembership.query.filter_by(student_id=student_id, status='active').count() >= 2:
        return False, 'You cannot join more than 2 clubs.'

    return True, None


# ─────────────────────────────────────────────────────────────
# AUTH DECORATORS
# Used as @decorators above route functions.
# ─────────────────────────────────────────────────────────────

def login_required(f):
    """Block unauthenticated access. Redirects to /login if no session."""
    @wraps(f)
    def dec(*a, **kw):
        if 'user_id' not in session:
            flash('Please log in to continue.', 'warning')
            return redirect(url_for('login'))
        return f(*a, **kw)
    return dec


def role_required(*roles):
    """
    Block access to roles not in the allowed list.
    Returns HTTP 403 if the logged-in user's role isn't permitted.
    Example: @role_required('admin', 'teacher') allows both roles.
    """
    def decorator(f):
        @wraps(f)
        def dec(*a, **kw):
            if 'user_id' not in session:
                return redirect(url_for('login'))
            if session.get('role') not in roles:
                return render_template('403.html'), 403
            return f(*a, **kw)
        return dec
    return decorator

# Shorthand decorators used throughout the routes
admin_required   = role_required('admin')
teacher_required = role_required('teacher')
student_required = role_required('student')


# ─────────────────────────────────────────────────────────────
# CONTEXT PROCESSOR
# Injects variables into every template automatically.
# Available in base.html and all templates that extend it.
# ─────────────────────────────────────────────────────────────

@app.context_processor
def inject_globals():
    """
    Makes these available in all templates without explicit passing:
      unread_count           - unread notification badge count
      current_user_role      - 'admin' / 'teacher' / 'student'
      current_user_name      - full name (shown in sidebar)
      current_user_id        - user primary key
      pending_approvals_count- unapproved registrations (admin only, sidebar badge)
    """
    unread = 0
    if 'user_id' in session:
        unread = Notification.query.filter_by(
            recipient_id=session['user_id'], is_read=False).count()

    # Only query pending approvals for admin (avoid unnecessary DB hit for others)
    pending_approvals = 0
    if session.get('role') == 'admin':
        pending_approvals = (User.query
            .filter_by(is_approved=False)
            .filter(User.role != 'admin').count())

    return dict(
        unread_count           =unread,
        current_user_role      =session.get('role'),
        current_user_name      =session.get('name'),
        current_user_id        =session.get('user_id'),
        pending_approvals_count=pending_approvals
    )


# =============================================================
# AUTH ROUTES
# =============================================================

@app.route('/')
def index():
    """Root: redirect to the right dashboard if logged in, else to login."""
    if 'user_id' in session:
        return redirect(url_for(f"{session['role']}_dashboard"))
    return redirect(url_for('login'))


@app.route('/login', methods=['GET','POST'])
def login():
    """
    Login:
      - Checks credentials, approval status, and active status.
      - Sets session variables used throughout the app.
      - Teachers also get is_organiser stored in session.
    """
    if request.method == 'POST':
        user = User.query.filter_by(email=request.form['email'].strip().lower()).first()
        if user and user.check_password(request.form['password']):
            if not user.is_approved:
                flash('Your account is pending admin approval. You will be notified once approved.', 'warning')
                return render_template('auth/login.html')
            if not user.is_active:
                flash('Your account has been suspended. Contact admin.', 'danger')
                return render_template('auth/login.html')
            session.clear()
            session['user_id'] = user.id
            session['role']    = user.role
            session['name']    = user.full_name
            if user.role == 'teacher' and user.teacher_profile:
                session['is_organiser'] = user.teacher_profile.is_organiser
            flash(f'Welcome back, {user.full_name}!', 'success')
            return redirect(url_for(f"{user.role}_dashboard"))
        flash('Invalid email or password.', 'danger')
    return render_template('auth/login.html')


@app.route('/logout')
def logout():
    """Clear the session and return to login page."""
    session.clear()
    return redirect(url_for('login'))


@app.route('/register', methods=['GET','POST'])
def register():
    """
    Self-registration for students and teachers.
    New accounts start as is_active=False, is_approved=False.
    They cannot log in until an admin approves and assigns their ID.
    Admin is notified on every new registration.
    Note: Roll number / Employee ID are NOT collected here — admin assigns them.
    """
    if request.method == 'POST':
        role = request.form['role']
        if role == 'admin':
            flash('Cannot self-register as admin.', 'danger')
            return render_template('auth/register.html')
        email = request.form['email'].strip().lower()
        if User.query.filter_by(email=email).first():
            flash('Email already registered.', 'danger')
            return render_template('auth/register.html')

        # Create inactive + unapproved user
        user = User(full_name=request.form['full_name'].strip(),
                    email=email, role=role,
                    is_active=False, is_approved=False)
        user.set_password(request.form['password'])
        db.session.add(user)
        db.session.flush()   # needed to get user.id before creating profile

        if role == 'student':
            db.session.add(StudentProfile(
                user_id=user.id, roll_number=None,   # admin assigns later
                branch=request.form['branch'],
                semester=int(request.form['semester']),
                year=int(request.form['year'])
            ))
        elif role == 'teacher':
            db.session.add(TeacherProfile(
                user_id=user.id, employee_id=None,   # admin assigns later
                department=request.form['department']
            ))
        db.session.commit()

        # Notify all admins
        for adm in User.query.filter_by(role='admin', is_active=True).all():
            send_notification(adm.id, f'New Registration: {user.full_name}',
                              f'{role.title()} — {email} — awaiting approval.', 'system')

        flash('Registration submitted! You will receive a notification once an admin approves your account.', 'success')
        return redirect(url_for('login'))
    return render_template('auth/register.html')


# ─────────────────────────────────────────────────────────────
# PROFILE  (all roles)
# ─────────────────────────────────────────────────────────────

@app.route('/profile', methods=['GET','POST'])
@login_required
def profile():
    """
    Profile page for all roles.
    Two actions via hidden 'action' field in form:
      'update_info'     - update name + editable profile fields
      'change_password' - verify current pw, then set new pw
    Fields the user cannot change: email, roll number, employee ID (admin-assigned).
    """
    user = User.query.get(session['user_id'])
    if request.method == 'POST':
        action = request.form.get('action')

        if action == 'update_info':
            user.full_name = request.form['full_name'].strip()
            if user.role == 'student' and user.student_profile:
                sp = user.student_profile
                sp.branch   = request.form.get('branch',   sp.branch)
                sp.semester = int(request.form.get('semester', sp.semester))
                sp.year     = int(request.form.get('year',     sp.year))
            elif user.role == 'teacher' and user.teacher_profile:
                user.teacher_profile.department = request.form.get(
                    'department', user.teacher_profile.department)
            db.session.commit()
            session['name'] = user.full_name   # update sidebar name immediately
            flash('Profile updated successfully.', 'success')

        elif action == 'change_password':
            current = request.form['current_password']
            new_pw  = request.form['new_password']
            confirm = request.form['confirm_password']
            if not user.check_password(current):
                flash('Current password is incorrect.', 'danger')
            elif new_pw != confirm:
                flash('New passwords do not match.', 'danger')
            elif len(new_pw) < 6:
                flash('Password must be at least 6 characters.', 'danger')
            else:
                user.set_password(new_pw)
                db.session.commit()
                flash('Password changed successfully.', 'success')

        return redirect(url_for('profile'))
    return render_template('profile.html', user=user)


# =============================================================
# ADMIN ROUTES  (/admin/*)
# =============================================================

@app.route('/admin/dashboard')
@admin_required
def admin_dashboard():
    """Overview: stats, pending events, recent complaints, quick broadcast."""
    stats = {
        'students':        User.query.filter_by(role='student', is_approved=True).count(),
        'teachers':        User.query.filter_by(role='teacher', is_approved=True).count(),
        'clubs':           Club.query.count(),
        'pending_events':  Event.query.filter_by(approval_status='pending_main_admin').count(),
        'open_complaints': Complaint.query.filter(Complaint.status.in_(['pending','in_review'])).count(),
        'pending_users':   User.query.filter_by(is_approved=False).filter(User.role!='admin').count(),
    }
    pending_events    = Event.query.filter_by(approval_status='pending_main_admin').order_by(Event.created_at.desc()).all()
    recent_complaints = Complaint.query.order_by(Complaint.created_at.desc()).limit(5).all()
    return render_template('admin/dashboard.html', stats=stats,
                           pending_events=pending_events, recent_complaints=recent_complaints)


# -- User management --

@app.route('/admin/users')
@admin_required
def admin_users():
    """Users page: two sections — pending approvals (top) and approved users (bottom)."""
    pending = User.query.filter_by(is_approved=False).filter(User.role!='admin').order_by(User.created_at.desc()).all()
    active  = User.query.filter_by(is_approved=True).filter(User.role!='admin').order_by(User.role, User.full_name).all()
    return render_template('admin/users.html', pending_users=pending, active_users=active)


@app.route('/admin/users/<int:uid>/approve', methods=['POST'])
@admin_required
def admin_approve_user(uid):
    """
    Approve a pending registration.
    Admin provides Roll Number (student) or Employee ID (teacher) in the form.
    User is activated and sent a notification with their assigned ID.
    """
    user = User.query.get_or_404(uid)
    if user.role == 'student' and user.student_profile:
        roll = request.form.get('roll_number','').strip()
        if roll: user.student_profile.roll_number = roll
    elif user.role == 'teacher' and user.teacher_profile:
        eid = request.form.get('employee_id','').strip()
        if eid: user.teacher_profile.employee_id = eid
    user.is_approved = True
    user.is_active   = True
    db.session.commit()

    id_info = ''
    if user.role=='student' and user.student_profile and user.student_profile.roll_number:
        id_info = f"Your Roll Number: {user.student_profile.roll_number}"
    elif user.role=='teacher' and user.teacher_profile and user.teacher_profile.employee_id:
        id_info = f"Your Employee ID: {user.teacher_profile.employee_id}"
    send_notification(user.id, 'Account Approved! You can now log in.',
                      f'Approved by admin. {id_info}', 'system', sender_id=session['user_id'])
    flash(f'{user.full_name} approved successfully.', 'success')
    return redirect(url_for('admin_users'))


@app.route('/admin/users/<int:uid>/reject', methods=['POST'])
@admin_required
def admin_reject_user(uid):
    """Reject and permanently delete a pending registration."""
    user = User.query.get_or_404(uid)
    name = user.full_name
    db.session.delete(user)
    db.session.commit()
    flash(f"{name}'s registration rejected and removed.", 'info')
    return redirect(url_for('admin_users'))


@app.route('/admin/users/<int:uid>/toggle', methods=['POST'])
@admin_required
def admin_toggle_user(uid):
    """Suspend or re-activate an approved user."""
    user = User.query.get_or_404(uid)
    user.is_active = not user.is_active
    db.session.commit()
    flash('User status updated.', 'success')
    return redirect(url_for('admin_users'))


@app.route('/admin/users/<int:uid>/organiser', methods=['POST'])
@admin_required
def admin_toggle_organiser(uid):
    """Grant or revoke Organiser privilege for a teacher (allows creating college events)."""
    tp = TeacherProfile.query.filter_by(user_id=uid).first_or_404()
    tp.is_organiser = not tp.is_organiser
    db.session.commit()
    flash('Organiser status updated.', 'success')
    return redirect(url_for('admin_users'))


@app.route('/admin/users/<int:uid>/edit-id', methods=['POST'])
@admin_required
def admin_edit_id(uid):
    """Edit Roll Number or Employee ID for an approved user (inline on users page)."""
    user = User.query.get_or_404(uid)
    if user.role=='student' and user.student_profile:
        user.student_profile.roll_number = request.form.get('roll_number','').strip() or None
    elif user.role=='teacher' and user.teacher_profile:
        user.teacher_profile.employee_id = request.form.get('employee_id','').strip() or None
    db.session.commit()
    flash('ID updated.', 'success')
    return redirect(url_for('admin_users'))


# -- Subject management --

@app.route('/admin/subjects', methods=['GET','POST'])
@admin_required
def admin_subjects():
    """
    Create and manage academic subjects.
    Subject code must be unique. Subjects drive timetable, assignments, and attendance.
    """
    if request.method == 'POST':
        try:
            db.session.add(Subject(
                name=request.form['name'].strip(),
                code=request.form['code'].strip().upper(),
                branch=request.form['branch'],
                semester=int(request.form['semester']),
                teacher_id=request.form.get('teacher_id') or None
            ))
            db.session.commit()
            flash('Subject created.', 'success')
        except Exception:
            db.session.rollback()
            flash('Subject code already exists.', 'danger')
        return redirect(url_for('admin_subjects'))
    subjects = Subject.query.order_by(Subject.branch, Subject.semester, Subject.name).all()
    teachers = User.query.filter_by(role='teacher', is_active=True).all()
    return render_template('admin/subjects.html', subjects=subjects, teachers=teachers)


@app.route('/admin/subjects/<int:sid>/delete', methods=['POST'])
@admin_required
def admin_delete_subject(sid):
    """Delete subject (cascades to timetable slots, assignments, attendance)."""
    db.session.delete(Subject.query.get_or_404(sid))
    db.session.commit()
    flash('Subject deleted.', 'success')
    return redirect(url_for('admin_subjects'))


# -- Timetable management --

@app.route('/admin/timetable', methods=['GET','POST'])
@admin_required
def admin_timetable():
    """
    Manage weekly timetable slots.
    Each slot: subject + day + start/end time + room.
    These are used by: student schedule, teacher attendance loader, event clash checker.
    """
    if request.method == 'POST':
        db.session.add(Timetable(
            subject_id=int(request.form['subject_id']),
            day_of_week=request.form['day_of_week'],
            start_time=request.form['start_time'],
            end_time=request.form['end_time'],
            room=request.form.get('room','').strip() or None
        ))
        db.session.commit()
        flash('Timetable slot added.', 'success')
        return redirect(url_for('admin_timetable'))
    subjects = Subject.query.order_by(Subject.branch, Subject.semester).all()
    slots    = (Timetable.query.join(Subject)
                .order_by(Subject.branch, Subject.semester,
                          Timetable.day_of_week, Timetable.start_time).all())
    days = ['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday']
    return render_template('admin/timetable.html', subjects=subjects, slots=slots, days=days)


@app.route('/admin/timetable/<int:tid>/delete', methods=['POST'])
@admin_required
def admin_delete_slot(tid):
    """Remove a single timetable slot."""
    db.session.delete(Timetable.query.get_or_404(tid))
    db.session.commit()
    flash('Slot removed.', 'success')
    return redirect(url_for('admin_timetable'))


# -- Club management --

@app.route('/admin/clubs')
@admin_required
def admin_clubs():
    """Club page: pending student club requests (top) + active clubs (bottom)."""
    clubs   = Club.query.order_by(Club.name).all()
    teachers= User.query.filter_by(role='teacher', is_active=True).all()
    pending = ClubRequest.query.filter_by(status='pending').order_by(ClubRequest.created_at).all()
    return render_template('admin/clubs.html', clubs=clubs, teachers=teachers, pending_clubs=pending)


@app.route('/admin/clubs/<int:rid>/approve', methods=['POST'])
@admin_required
def admin_approve_club(rid):
    """Approve club request: creates the Club record, optionally assigns a Club Admin."""
    req  = ClubRequest.query.get_or_404(rid)
    club = Club(name=req.name, description=req.description,
                club_admin_id=request.form.get('club_admin_id') or None)
    db.session.add(club)
    req.status='approved'; req.reviewed_by=session['user_id']
    db.session.commit()
    send_notification(req.requested_by, f"Club '{req.name}' Approved!",
                      'Your club request was approved.', 'club', sender_id=session['user_id'])
    flash(f"Club '{req.name}' created.", 'success')
    return redirect(url_for('admin_clubs'))


@app.route('/admin/clubs/<int:rid>/reject', methods=['POST'])
@admin_required
def admin_reject_club(rid):
    """Reject a club creation request and notify the student."""
    req = ClubRequest.query.get_or_404(rid)
    req.status='rejected'; req.reviewed_by=session['user_id']
    db.session.commit()
    send_notification(req.requested_by, 'Club Request Rejected',
                      f"'{req.name}' was not approved.", 'club', sender_id=session['user_id'])
    flash('Club request rejected.', 'info')
    return redirect(url_for('admin_clubs'))


@app.route('/admin/clubs/<int:cid>/assign-admin', methods=['POST'])
@admin_required
def admin_assign_club_admin(cid):
    """Reassign Club Admin (teacher) for an existing club."""
    club = Club.query.get_or_404(cid)
    club.club_admin_id = request.form.get('teacher_id') or None
    db.session.commit()
    flash('Club admin updated.', 'success')
    return redirect(url_for('admin_clubs'))


# -- Event management --

@app.route('/admin/events')
@admin_required
def admin_events():
    """All events. Filter dropdown lets admin narrow to 'Awaiting Approval'."""
    events = Event.query.order_by(Event.created_at.desc()).all()
    return render_template('admin/events.html', events=events)


@app.route('/admin/events/<int:eid>/review', methods=['POST'])
@admin_required
def admin_review_event(eid):
    """
    Approve or reject a club event (pending_main_admin).
    Approved: event goes live, students can enroll.
    Rejected: creator notified with rejection reason.
    """
    event = Event.query.get_or_404(eid)
    event.approval_status = 'approved' if request.form['action']=='approve' else 'rejected'
    event.reviewed_by = session['user_id']
    event.reviewed_at = datetime.utcnow()
    event.rejection_note = request.form.get('rejection_note','')
    db.session.commit()
    send_notification(event.created_by, f"Event '{event.title}' {event.approval_status}",
                      event.rejection_note or f"Your event has been {event.approval_status}.",
                      'event', sender_id=session['user_id'])
    flash(f'Event {event.approval_status}.', 'success')
    return redirect(url_for('admin_events'))


# -- Complaints --

@app.route('/admin/complaints')
@admin_required
def admin_complaints():
    """All complaints, filterable by status."""
    complaints = Complaint.query.order_by(Complaint.created_at.desc()).all()
    return render_template('admin/complaints.html', complaints=complaints)


@app.route('/admin/complaints/<int:cid>/respond', methods=['POST'])
@admin_required
def admin_respond_complaint(cid):
    """Respond to a complaint, update status, notify the student."""
    c = Complaint.query.get_or_404(cid)
    c.status=request.form['status']; c.response=request.form['response']
    c.resolved_by=session['user_id']; c.updated_at=datetime.utcnow()
    db.session.commit()
    send_notification(c.raised_by, f'Complaint {c.status.replace("_"," ").title()}',
                      c.response, 'complaint', sender_id=session['user_id'])
    flash('Complaint updated.', 'success')
    return redirect(url_for('admin_complaints'))


# -- Broadcast --

@app.route('/admin/announce', methods=['GET','POST'])
@admin_required
def admin_announce():
    """Send a notification to every active user on the platform."""
    if request.method == 'POST':
        broadcast(request.form['title'], request.form['body'],
                  'announcement', sender_id=session['user_id'])
        flash('Broadcast sent to all users.', 'success')
        return redirect(url_for('admin_dashboard'))
    return render_template('admin/announce.html')


# -- Reports --

@app.route('/admin/reports')
@admin_required
def admin_reports():
    """Attendance report: all students with present/absent counts and percentage bars."""
    students = (User.query.filter_by(role='student', is_active=True)
                .join(StudentProfile)
                .order_by(StudentProfile.branch, StudentProfile.semester).all())
    return render_template('admin/reports.html', students=students)


# -- Admin notifications --

@app.route('/admin/notifications')
@admin_required
def admin_notifications():
    """Admin notification inbox. Marks all as read on visit."""
    uid = session['user_id']
    notifs = (Notification.query
        .filter((Notification.recipient_id==uid)|(Notification.recipient_id==None))
        .order_by(Notification.created_at.desc()).limit(50).all())
    Notification.query.filter_by(recipient_id=uid, is_read=False).update({'is_read':True})
    db.session.commit()
    return render_template('admin/notifications.html', notifications=notifs)


# =============================================================
# TEACHER ROUTES  (/teacher/*)
# =============================================================

@app.route('/teacher/dashboard')
@teacher_required
def teacher_dashboard():
    """Overview: subjects, pending grading count, recent submissions."""
    uid = session['user_id']
    subjects    = Subject.query.filter_by(teacher_id=uid).all()
    pending     = (Submission.query.join(Assignment).join(Subject)
                   .filter(Subject.teacher_id==uid, Submission.status=='submitted').count())
    unread      = Notification.query.filter_by(recipient_id=uid, is_read=False).count()
    recent_subs = (Submission.query.join(Assignment).join(Subject)
                   .filter(Subject.teacher_id==uid)
                   .order_by(Submission.submitted_at.desc()).limit(8).all())
    return render_template('teacher/dashboard.html', subjects=subjects,
                           pending_submissions=pending, unread_notifs=unread,
                           recent_submissions=recent_subs)


@app.route('/teacher/attendance', methods=['GET','POST'])
@teacher_required
def teacher_attendance():
    """
    Attendance marking.
    Step 1: Teacher selects subject + date.
    Step 2: Student list loads with present/absent/late radio buttons.
            Students enrolled in an approved event that day show an orange "At Event" badge.
    Step 3: On submit, records are saved (insert or update).
    """
    uid=session['user_id']; subjects=Subject.query.filter_by(teacher_id=uid).all()
    students=[]; subject=None; att_date=None; event_map={}

    if request.method=='POST' and 'subject_id' in request.form:
        subject_id=int(request.form['subject_id']); att_date=request.form['date']
        subject=Subject.query.get(subject_id)

        if 'submit_attendance' in request.form:
            stds=(User.query.join(StudentProfile)
                  .filter(StudentProfile.branch==subject.branch,
                          StudentProfile.semester==subject.semester, User.is_active==True).all())
            for s in stds:
                status=request.form.get(f'status_{s.id}','absent')
                d=datetime.strptime(att_date,'%Y-%m-%d').date()
                ev_e=(EventEnrollment.query.join(Event)
                      .filter(EventEnrollment.student_id==s.id,
                              Event.event_date==d, Event.approval_status=='approved').first())
                existing=Attendance.query.filter_by(student_id=s.id, subject_id=subject_id, date=d).first()
                if existing:
                    existing.status=status; existing.event_id=ev_e.event_id if ev_e else None; existing.marked_by=uid
                else:
                    db.session.add(Attendance(student_id=s.id, subject_id=subject_id, date=d,
                                              status=status, event_id=ev_e.event_id if ev_e else None, marked_by=uid))
            db.session.commit(); flash('Attendance saved.', 'success')
            return redirect(url_for('teacher_attendance'))

        students=(User.query.join(StudentProfile)
                  .filter(StudentProfile.branch==subject.branch,
                          StudentProfile.semester==subject.semester, User.is_active==True)
                  .order_by(StudentProfile.roll_number).all())
        tslot=Timetable.query.filter_by(subject_id=subject_id).first()
        if tslot:
            d=datetime.strptime(att_date,'%Y-%m-%d').date()
            for s in students:
                ev=(EventEnrollment.query.join(Event)
                    .filter(EventEnrollment.student_id==s.id, Event.event_date==d,
                            Event.start_time<tslot.end_time, Event.end_time>tslot.start_time,
                            Event.approval_status=='approved').first())
                if ev: event_map[s.id]=ev.event.title

    return render_template('teacher/attendance.html', subjects=subjects,
                           students=students, subject=subject, att_date=att_date, event_map=event_map)


@app.route('/teacher/assignments', methods=['GET','POST'])
@teacher_required
def teacher_assignments():
    """Post assignments and view submission counts. Notifies students on creation."""
    uid=session['user_id']
    if request.method=='POST':
        a=Assignment(subject_id=int(request.form['subject_id']), teacher_id=uid,
                     title=request.form['title'], description=request.form.get('description',''),
                     deadline=datetime.strptime(request.form['deadline'],'%Y-%m-%dT%H:%M'),
                     max_marks=request.form.get('max_marks') or None)
        db.session.add(a); db.session.commit()
        subj=Subject.query.get(a.subject_id)
        for s in (User.query.join(StudentProfile)
                  .filter(StudentProfile.branch==subj.branch,
                          StudentProfile.semester==subj.semester, User.is_active==True).all()):
            send_notification(s.id, f'New Assignment: {a.title}',
                              f'Due: {a.deadline.strftime("%d %b %Y %H:%M")}', 'assignment', sender_id=uid)
        flash('Assignment posted.', 'success')
        return redirect(url_for('teacher_assignments'))
    assignments=(Assignment.query.join(Subject).filter(Subject.teacher_id==uid)
                 .order_by(Assignment.deadline.desc()).all())
    subjects=Subject.query.filter_by(teacher_id=uid).all()
    return render_template('teacher/assignments.html', assignments=assignments, subjects=subjects)


@app.route('/teacher/assignments/<int:aid>/submissions')
@teacher_required
def teacher_submissions(aid):
    """View all submissions for an assignment with inline grading."""
    assignment=Assignment.query.get_or_404(aid)
    subs=Submission.query.filter_by(assignment_id=aid).order_by(Submission.submitted_at).all()
    return render_template('teacher/submissions.html', assignment=assignment, submissions=subs)


@app.route('/teacher/submissions/<int:sid>/grade', methods=['POST'])
@teacher_required
def teacher_grade(sid):
    """Grade a submission: set marks, feedback, status='graded'. Notify student."""
    sub=Submission.query.get_or_404(sid)
    sub.marks_obtained=request.form['marks']
    sub.feedback=request.form.get('feedback','')
    sub.status='graded'
    db.session.commit()
    send_notification(sub.student_id, 'Assignment Graded',
                      f"Marks: {sub.marks_obtained}. {sub.feedback}", 'assignment', sender_id=session['user_id'])
    flash('Graded.', 'success')
    return redirect(request.referrer or url_for('teacher_assignments'))


@app.route('/teacher/events', methods=['GET','POST'])
@teacher_required
def teacher_events():
    """
    Create college-wide events (Organiser privilege required).
    Organiser events skip the approval chain and are immediately 'approved'.
    Non-organisers can view their event history but not create.
    """
    uid=session['user_id']
    if request.method=='POST':
        if not session.get('is_organiser'):
            flash('You need Organiser privileges to create events. Contact Admin.', 'danger')
            return redirect(url_for('teacher_events'))
        e=Event(title=request.form['title'], description=request.form.get('description',''),
                event_date=datetime.strptime(request.form['event_date'],'%Y-%m-%d').date(),
                start_time=request.form['start_time'], end_time=request.form['end_time'],
                venue=request.form.get('venue',''), created_by=uid,
                approval_status='approved')  # organisers bypass approval
        db.session.add(e); db.session.commit()
        flash('Event published.', 'success')
        return redirect(url_for('teacher_events'))
    events=Event.query.filter_by(created_by=uid).order_by(Event.created_at.desc()).all()
    return render_template('teacher/events.html', events=events, is_organiser=session.get('is_organiser'))


@app.route('/teacher/my-clubs')
@teacher_required
def teacher_my_clubs():
    """Clubs where this teacher is Club Admin. Links to each club's dashboard."""
    clubs=Club.query.filter_by(club_admin_id=session['user_id']).all()
    return render_template('teacher/my_clubs.html', clubs=clubs)


@app.route('/teacher/complaints')
@teacher_required
def teacher_complaints():
    """Complaints filed against this teacher (against_role='teacher', target_id=this user)."""
    complaints=(Complaint.query
                .filter_by(target_id=session['user_id'], against_role='teacher')
                .order_by(Complaint.created_at.desc()).all())
    return render_template('teacher/complaints.html', complaints=complaints)


@app.route('/teacher/notifications')
@teacher_required
def teacher_notifications():
    """Notification inbox. Marks all as read on visit."""
    uid=session['user_id']
    notifs=(Notification.query
            .filter((Notification.recipient_id==uid)|(Notification.recipient_id==None))
            .order_by(Notification.created_at.desc()).limit(50).all())
    Notification.query.filter_by(recipient_id=uid, is_read=False).update({'is_read':True})
    db.session.commit()
    return render_template('teacher/notifications.html', notifications=notifs)


# =============================================================
# STUDENT ROUTES  (/student/*)
# =============================================================

@app.route('/student/dashboard')
@student_required
def student_dashboard():
    """
    Student overview: upcoming deadlines, today's classes,
    attendance summary per subject, club memberships.
    """
    uid=session['user_id']; profile=StudentProfile.query.filter_by(user_id=uid).first()
    upcoming=(Assignment.query.join(Subject)
              .filter(Subject.branch==profile.branch, Subject.semester==profile.semester,
                      Assignment.deadline>=datetime.utcnow())
              .order_by(Assignment.deadline).limit(5).all())
    today_day=date.today().strftime('%A')
    today_slots=(Timetable.query.join(Subject)
                 .filter(Subject.branch==profile.branch, Subject.semester==profile.semester,
                         Timetable.day_of_week==today_day).order_by(Timetable.start_time).all())
    subjects=Subject.query.filter_by(branch=profile.branch, semester=profile.semester).all()
    att_summary=[]
    for subj in subjects:
        total=Attendance.query.filter_by(student_id=uid, subject_id=subj.id).count()
        present=Attendance.query.filter(Attendance.student_id==uid, Attendance.subject_id==subj.id,
                    Attendance.status.in_(['present','event_excused','late'])).count()
        att_summary.append({'subject':subj,'present':present,'total':total,
                            'pct':round(present/total*100) if total else 0})
    memberships=ClubMembership.query.filter_by(student_id=uid, status='active').all()
    unread=Notification.query.filter_by(recipient_id=uid, is_read=False).count()
    submitted_ids={s.assignment_id for s in Submission.query.filter_by(student_id=uid).all()}
    return render_template('student/dashboard.html', profile=profile, upcoming=upcoming,
                           today_slots=today_slots, att_summary=att_summary,
                           memberships=memberships, unread=unread, submitted_ids=submitted_ids)


@app.route('/student/schedule')
@student_required
def student_schedule():
    """Weekly timetable grouped by day + upcoming enrolled events."""
    uid=session['user_id']; profile=StudentProfile.query.filter_by(user_id=uid).first()
    days=['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday']
    slots=(Timetable.query.join(Subject)
           .filter(Subject.branch==profile.branch, Subject.semester==profile.semester).all())
    timetable={d:[] for d in days}
    for s in slots: timetable[s.day_of_week].append(s)
    enrolled=(EventEnrollment.query.join(Event)
              .filter(EventEnrollment.student_id==uid, Event.approval_status=='approved',
                      Event.event_date>=date.today())
              .order_by(Event.event_date, Event.start_time).all())
    return render_template('student/schedule.html', timetable=timetable,
                           days=days, enrolled=enrolled, profile=profile)


@app.route('/student/attendance')
@student_required
def student_attendance():
    """Per-subject attendance breakdown: counts, percentage, individual records."""
    uid=session['user_id']; profile=StudentProfile.query.filter_by(user_id=uid).first()
    subjects=Subject.query.filter_by(branch=profile.branch, semester=profile.semester).all()
    summary=[]
    for subj in subjects:
        records=Attendance.query.filter_by(student_id=uid, subject_id=subj.id).order_by(Attendance.date.desc()).all()
        total=len(records)
        present=sum(1 for r in records if r.status in ['present','event_excused','late'])
        absent =sum(1 for r in records if r.status=='absent')
        excused=sum(1 for r in records if r.status=='event_excused')
        pct=round(present/total*100) if total else 0
        summary.append({'subject':subj,'records':records,'total':total,
                        'present':present,'absent':absent,'excused':excused,'pct':pct})
    return render_template('student/attendance.html', summary=summary)


@app.route('/student/assignments')
@student_required
def student_assignments():
    """Assignments list with submission status. submission_map avoids N+1 queries."""
    uid=session['user_id']; profile=StudentProfile.query.filter_by(user_id=uid).first()
    assignments=(Assignment.query.join(Subject)
                 .filter(Subject.branch==profile.branch, Subject.semester==profile.semester)
                 .order_by(Assignment.deadline).all())
    submission_map={s.assignment_id:s for s in Submission.query.filter_by(student_id=uid).all()}
    return render_template('student/assignments.html', assignments=assignments,
                           submission_map=submission_map, now=datetime.utcnow())


@app.route('/student/assignments/<int:aid>/submit', methods=['POST'])
@student_required
def student_submit(aid):
    """
    Submit an assignment with optional file upload.
    Marks 'late' if submitted after deadline.
    Prevents double submission via DB UniqueConstraint.
    """
    uid=session['user_id']; assignment=Assignment.query.get_or_404(aid)
    file_path=None
    if 'file' in request.files:
        f=request.files['file']
        if f and f.filename and allowed_file(f.filename):
            fn=secure_filename(f.filename)
            sd=os.path.join(app.config['UPLOAD_FOLDER'], str(uid), str(aid))
            os.makedirs(sd, exist_ok=True); f.save(os.path.join(sd, fn))
            file_path=os.path.join('uploads', str(uid), str(aid), fn)
    status='late' if datetime.utcnow()>assignment.deadline else 'submitted'
    try:
        db.session.add(Submission(assignment_id=aid, student_id=uid, file_path=file_path, status=status))
        db.session.commit(); flash('Assignment submitted.', 'success')
    except Exception:
        db.session.rollback(); flash('Already submitted.', 'warning')
    return redirect(url_for('student_assignments'))


@app.route('/student/events')
@student_required
def student_events():
    """Browse approved upcoming events. enrolled_ids set for fast template checks."""
    uid=session['user_id']
    events=(Event.query.filter_by(approval_status='approved')
            .filter(Event.event_date>=date.today())
            .order_by(Event.event_date, Event.start_time).all())
    enrolled_ids={e.event_id for e in EventEnrollment.query.filter_by(student_id=uid).all()}
    return render_template('student/events.html', events=events, enrolled_ids=enrolled_ids)


@app.route('/student/events/<int:eid>/enroll', methods=['POST'])
@student_required
def student_enroll(eid):
    """
    Enroll in an event after passing the schedule clash check.
    On success, the teacher sees 'Event Excused' badge during attendance on that day.
    """
    uid=session['user_id']; event=Event.query.get_or_404(eid)
    clash, reason = check_schedule_clash(uid, event)
    if clash:
        flash(f'Cannot enroll: {reason}', 'danger')
        return redirect(url_for('student_events'))
    try:
        db.session.add(EventEnrollment(event_id=eid, student_id=uid))
        db.session.commit(); flash('Enrolled! Your schedule has been updated.', 'success')
    except Exception:
        db.session.rollback(); flash('Already enrolled.', 'warning')
    return redirect(url_for('student_events'))


@app.route('/student/events/<int:eid>/unenroll', methods=['POST'])
@student_required
def student_unenroll(eid):
    """Remove event enrollment."""
    e=EventEnrollment.query.filter_by(event_id=eid, student_id=session['user_id']).first()
    if e: db.session.delete(e); db.session.commit(); flash('Unenrolled.', 'info')
    return redirect(url_for('student_events'))


@app.route('/student/clubs', methods=['GET','POST'])
@student_required
def student_clubs():
    """
    Club browser. POST submits a new club creation request to admin.
    GET shows all clubs, student's own requests, and membership status.
    membership_map is {club_id: ClubMembership} for fast template lookups.
    """
    uid=session['user_id']
    if request.method=='POST':
        name=request.form['name'].strip()
        if ClubRequest.query.filter_by(name=name, status='pending').first():
            flash('A request for this club name is already pending.', 'warning')
        else:
            db.session.add(ClubRequest(name=name, description=request.form.get('description',''), requested_by=uid))
            db.session.commit()
            for adm in User.query.filter_by(role='admin', is_active=True).all():
                send_notification(adm.id, f'New Club Request: {name}', f'By {session["name"]}', 'club', sender_id=uid)
            flash('Club request submitted.', 'success')
        return redirect(url_for('student_clubs'))
    clubs=Club.query.order_by(Club.name).all()
    my_count=ClubMembership.query.filter_by(student_id=uid, status='active').count()
    my_requests=ClubRequest.query.filter_by(requested_by=uid).order_by(ClubRequest.created_at.desc()).all()
    membership_map={m.club_id:m for m in ClubMembership.query.filter_by(student_id=uid).all()}
    return render_template('student/clubs.html', clubs=clubs, my_count=my_count,
                           my_requests=my_requests, membership_map=membership_map)


@app.route('/student/clubs/<int:cid>/join', methods=['POST'])
@student_required
def student_join_club(cid):
    """Request to join a club (creates pending membership). Club Admin must approve."""
    uid=session['user_id']
    ok, err=check_club_eligibility(uid, cid)
    if not ok: flash(err, 'danger'); return redirect(url_for('student_clubs'))
    db.session.add(ClubMembership(club_id=cid, student_id=uid, status='pending'))
    db.session.commit()
    club=Club.query.get(cid)
    if club.club_admin_id:
        send_notification(club.club_admin_id, f'New Join Request for {club.name}',
                          f'{session["name"]} wants to join.', 'club', sender_id=uid)
    flash('Join request sent. Awaiting approval.', 'success')
    return redirect(url_for('student_clubs'))


@app.route('/student/complaints', methods=['GET','POST'])
@student_required
def student_complaints():
    """
    Raise a complaint. Categories: general / against teacher / club / administration.
    When 'against teacher' is chosen, a teacher dropdown appears in the form.
    """
    uid=session['user_id']
    if request.method=='POST':
        db.session.add(Complaint(raised_by=uid,
            against_role=request.form.get('against_role','general'),
            target_id=request.form.get('target_id') or None,
            title=request.form['title'], description=request.form['description']))
        db.session.commit(); flash('Complaint submitted.', 'success')
        return redirect(url_for('student_complaints'))
    complaints=Complaint.query.filter_by(raised_by=uid).order_by(Complaint.created_at.desc()).all()
    teachers=User.query.filter_by(role='teacher', is_active=True).all()
    return render_template('student/complaints.html', complaints=complaints, teachers=teachers)


@app.route('/student/notifications')
@student_required
def student_notifications():
    """Student notification inbox. Marks all as read on visit."""
    uid=session['user_id']
    notifs=(Notification.query
            .filter((Notification.recipient_id==uid)|(Notification.recipient_id==None))
            .order_by(Notification.created_at.desc()).limit(50).all())
    Notification.query.filter_by(recipient_id=uid, is_read=False).update({'is_read':True})
    db.session.commit()
    return render_template('student/notifications.html', notifications=notifs)


# =============================================================
# CLUB ROUTES  (/club/<cid>/*)
# Accessible to: Club Admin (teacher) OR active club member (student)
# =============================================================

@app.route('/club/<int:cid>')
@login_required
def club_dashboard(cid):
    """
    Main club page. One page with all club management:
      - Member list + approve/remove/role assignment controls
      - Custom role creator (Club Admin only)
      - Event requests with approval stepper
      - Club message thread (chat)
      - Announcement sender
    """
    club=Club.query.get_or_404(cid); uid=session['user_id']
    is_club_admin=(session['role']=='teacher' and club.club_admin_id==uid)
    membership=ClubMembership.query.filter_by(club_id=cid, student_id=uid, status='active').first()
    # Redirect non-members away
    if not is_club_admin and not membership:
        flash('You are not a member of this club.', 'warning')
        return redirect(url_for('teacher_my_clubs') if session['role']=='teacher' else url_for('student_clubs'))
    members =ClubMembership.query.filter_by(club_id=cid).order_by(ClubMembership.status).all()
    events  =Event.query.filter_by(club_id=cid).order_by(Event.created_at.desc()).all()
    messages=ClubMessage.query.filter_by(club_id=cid).order_by(ClubMessage.sent_at.asc()).limit(30).all()
    roles   =ClubRole.query.filter_by(club_id=cid).all()
    is_title=membership and membership.role and membership.role.is_title_role
    return render_template('club/dashboard.html', club=club, members=members, events=events,
                           messages=messages, roles=roles, is_club_admin=is_club_admin,
                           is_title=is_title, membership=membership, uid=uid)


@app.route('/club/<int:cid>/role/create', methods=['POST'])
@login_required
def club_create_role(cid):
    """Create a custom club role (Club Admin only). is_title_role=True = single-club restriction."""
    club=Club.query.get_or_404(cid)
    if club.club_admin_id!=session['user_id']:
        flash('Only Club Admin can create roles.', 'danger'); return redirect(url_for('club_dashboard', cid=cid))
    try:
        db.session.add(ClubRole(club_id=cid, role_name=request.form['role_name'].strip(),
                                is_title_role=bool(request.form.get('is_title_role'))))
        db.session.commit(); flash('Role created.', 'success')
    except Exception:
        db.session.rollback(); flash('Role already exists.', 'warning')
    return redirect(url_for('club_dashboard', cid=cid))


@app.route('/club/<int:cid>/member/<int:cm_id>/approve', methods=['POST'])
@login_required
def club_approve_member(cid, cm_id):
    """Approve a pending join request. Club Admin or any title holder can approve."""
    club=Club.query.get_or_404(cid); uid=session['user_id']
    is_head=(ClubMembership.query.join(ClubRole)
             .filter(ClubMembership.club_id==cid, ClubMembership.student_id==uid,
                     ClubMembership.status=='active', ClubRole.is_title_role==True).first())
    if club.club_admin_id!=uid and not is_head:
        flash('Not authorised.', 'danger'); return redirect(url_for('club_dashboard', cid=cid))
    mem=ClubMembership.query.get_or_404(cm_id); mem.status='active'; db.session.commit()
    send_notification(mem.student_id, f'Welcome to {club.name}!', 'Your join request was approved.', 'club', sender_id=uid)
    flash('Member approved.', 'success'); return redirect(url_for('club_dashboard', cid=cid))


@app.route('/club/<int:cid>/member/<int:cm_id>/remove', methods=['POST'])
@login_required
def club_remove_member(cid, cm_id):
    """Remove a member from the club (Club Admin only). Sets status to 'removed'."""
    club=Club.query.get_or_404(cid)
    if club.club_admin_id!=session['user_id']:
        flash('Only Club Admin can remove members.', 'danger'); return redirect(url_for('club_dashboard', cid=cid))
    mem=ClubMembership.query.get_or_404(cm_id); mem.status='removed'; db.session.commit()
    flash('Member removed.', 'success'); return redirect(url_for('club_dashboard', cid=cid))


@app.route('/club/<int:cid>/member/<int:cm_id>/assign-role', methods=['POST'])
@login_required
def club_assign_role(cid, cm_id):
    """
    Assign a role to a member (Club Admin only).
    If assigning a title role, checks that the student doesn't hold a title elsewhere.
    """
    club=Club.query.get_or_404(cid)
    if club.club_admin_id!=session['user_id']:
        flash('Only Club Admin can assign roles.', 'danger'); return redirect(url_for('club_dashboard', cid=cid))
    mem=ClubMembership.query.get_or_404(cm_id); role_id=request.form.get('role_id') or None
    if role_id:
        r=ClubRole.query.get(int(role_id))
        if r and r.is_title_role:
            # Title role conflict check: student already holds a title in another club?
            conflict=(ClubMembership.query.join(ClubRole)
                      .filter(ClubMembership.student_id==mem.student_id,
                              ClubMembership.status=='active', ClubRole.is_title_role==True,
                              ClubMembership.id!=cm_id).first())
            if conflict: flash('Student already holds a title role in another club.', 'danger'); return redirect(url_for('club_dashboard', cid=cid))
    mem.club_role_id=int(role_id) if role_id else None; db.session.commit()
    flash('Role assigned.', 'success'); return redirect(url_for('club_dashboard', cid=cid))


@app.route('/club/<int:cid>/event/create', methods=['POST'])
@login_required
def club_create_event(cid):
    """
    Create a club event request.
    Club Admin creates -> goes straight to 'pending_main_admin'.
    Title holder (student) creates -> goes to 'pending_club_admin' first.
    Approval flow: pending_club_admin -> pending_main_admin -> approved/rejected.
    """
    club=Club.query.get_or_404(cid); uid=session['user_id']
    is_club_admin=(session['role']=='teacher' and club.club_admin_id==uid)
    is_title=(ClubMembership.query.join(ClubRole)
              .filter(ClubMembership.club_id==cid, ClubMembership.student_id==uid,
                      ClubMembership.status=='active', ClubRole.is_title_role==True).first())
    if not is_club_admin and not is_title:
        flash('Only title-role members can submit event requests.', 'danger'); return redirect(url_for('club_dashboard', cid=cid))
    e=Event(title=request.form['title'], description=request.form.get('description',''),
            event_date=datetime.strptime(request.form['event_date'],'%Y-%m-%d').date(),
            start_time=request.form['start_time'], end_time=request.form['end_time'],
            venue=request.form.get('venue',''), created_by=uid, club_id=cid,
            approval_status='pending_main_admin' if is_club_admin else 'pending_club_admin')
    db.session.add(e); db.session.commit()
    if club.club_admin_id and not is_club_admin:
        send_notification(club.club_admin_id, f'New Event Request: {e.title}',
                          f'Review and forward in {club.name}.', 'event', sender_id=uid)
    flash('Event request submitted.', 'success'); return redirect(url_for('club_dashboard', cid=cid))


@app.route('/club/<int:cid>/event/<int:eid>/forward', methods=['POST'])
@login_required
def club_forward_event(cid, eid):
    """Club Admin forwards event from 'pending_club_admin' to 'pending_main_admin'. Notifies all admins."""
    club=Club.query.get_or_404(cid)
    if club.club_admin_id!=session['user_id']:
        flash('Only Club Admin can forward events.', 'danger'); return redirect(url_for('club_dashboard', cid=cid))
    event=Event.query.get_or_404(eid); event.approval_status='pending_main_admin'; db.session.commit()
    for adm in User.query.filter_by(role='admin', is_active=True).all():
        send_notification(adm.id, f'Club Event Pending: {event.title}',
                          f'Forwarded from {club.name}.', 'event', sender_id=session['user_id'])
    flash('Event forwarded to Main Admin.', 'success'); return redirect(url_for('club_dashboard', cid=cid))


@app.route('/club/<int:cid>/event/<int:eid>/reject', methods=['POST'])
@login_required
def club_reject_event(cid, eid):
    """Club Admin rejects an event at their level. Creator is notified with reason."""
    club=Club.query.get_or_404(cid)
    if club.club_admin_id!=session['user_id']:
        flash('Only Club Admin can reject events.', 'danger'); return redirect(url_for('club_dashboard', cid=cid))
    event=Event.query.get_or_404(eid)
    event.approval_status='rejected'; event.rejection_note=request.form.get('rejection_note','')
    event.reviewed_by=session['user_id']; db.session.commit()
    send_notification(event.created_by, f"Event Rejected: {event.title}",
                      event.rejection_note, 'event', sender_id=session['user_id'])
    flash('Event rejected.', 'info'); return redirect(url_for('club_dashboard', cid=cid))


@app.route('/club/<int:cid>/message', methods=['POST'])
@login_required
def club_send_message(cid):
    """Add a message to the club thread (visible to all members + Club Admin)."""
    msg=request.form['message'].strip()
    if msg:
        db.session.add(ClubMessage(club_id=cid, sender_id=session['user_id'], message=msg))
        db.session.commit()
    return redirect(url_for('club_dashboard', cid=cid))


@app.route('/club/<int:cid>/announce', methods=['POST'])
@login_required
def club_announce(cid):
    """Send an announcement notification to all active club members. Club Admin or title holders only."""
    club=Club.query.get_or_404(cid); uid=session['user_id']
    is_club_admin=(session['role']=='teacher' and club.club_admin_id==uid)
    is_title=(ClubMembership.query.join(ClubRole)
              .filter(ClubMembership.club_id==cid, ClubMembership.student_id==uid,
                      ClubMembership.status=='active', ClubRole.is_title_role==True).first())
    if not is_club_admin and not is_title:
        flash('Not authorised.', 'danger'); return redirect(url_for('club_dashboard', cid=cid))
    for m in ClubMembership.query.filter_by(club_id=cid, status='active').all():
        send_notification(m.student_id, request.form['title'], request.form['body'], 'club', sender_id=uid)
    flash('Announcement sent to all club members.', 'success')
    return redirect(url_for('club_dashboard', cid=cid))


# =============================================================
# ERROR HANDLERS
# =============================================================

@app.errorhandler(403)
def forbidden(e):
    """403 Forbidden — wrong role accessed a protected route."""
    return render_template('403.html'), 403


@app.errorhandler(404)
def not_found(e):
    """404 Not Found — URL doesn't exist."""
    return render_template('404.html'), 404


# =============================================================
# RUN
# debug=True: auto-reloads on file changes, shows error tracebacks.
# Set debug=False before deploying to production.
# =============================================================

if __name__ == '__main__':
    app.run(debug=True)
