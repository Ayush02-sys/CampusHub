from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime

db = SQLAlchemy()


class User(db.Model):
    __tablename__ = 'users'
    id            = db.Column(db.Integer, primary_key=True)
    full_name     = db.Column(db.String(120), nullable=False)
    email         = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    role          = db.Column(db.String(20), nullable=False)   # admin/teacher/student
    is_active     = db.Column(db.Boolean, default=False)       # False until admin approves
    is_approved   = db.Column(db.Boolean, default=False)       # admin approval flag
    created_at    = db.Column(db.DateTime, default=datetime.utcnow)

    student_profile = db.relationship('StudentProfile', backref='user', uselist=False, cascade='all,delete')
    teacher_profile = db.relationship('TeacherProfile', backref='user', uselist=False, cascade='all,delete')
    notifications   = db.relationship('Notification', foreign_keys='Notification.recipient_id',
                                      backref='recipient', cascade='all,delete')

    def set_password(self, pw):   self.password_hash = generate_password_hash(pw)
    def check_password(self, pw): return check_password_hash(self.password_hash, pw)
    def __repr__(self): return f'<User {self.email}>'


class StudentProfile(db.Model):
    __tablename__ = 'student_profiles'
    id          = db.Column(db.Integer, primary_key=True)
    user_id     = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), unique=True)
    roll_number = db.Column(db.String(30), unique=True, nullable=True)   # assigned by admin
    branch      = db.Column(db.String(50), nullable=False)
    semester    = db.Column(db.Integer, nullable=False)
    year        = db.Column(db.Integer, nullable=False)


class TeacherProfile(db.Model):
    __tablename__ = 'teacher_profiles'
    id           = db.Column(db.Integer, primary_key=True)
    user_id      = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), unique=True)
    employee_id  = db.Column(db.String(30), unique=True, nullable=True)  # assigned by admin
    department   = db.Column(db.String(100), nullable=False)
    is_organiser = db.Column(db.Boolean, default=False)


class Subject(db.Model):
    __tablename__ = 'subjects'
    id         = db.Column(db.Integer, primary_key=True)
    name       = db.Column(db.String(120), nullable=False)
    code       = db.Column(db.String(20), unique=True, nullable=False)
    branch     = db.Column(db.String(50), nullable=False)
    semester   = db.Column(db.Integer, nullable=False)
    teacher_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    teacher    = db.relationship('User', backref='subjects')
    timetable  = db.relationship('Timetable', backref='subject', cascade='all,delete')
    assignments= db.relationship('Assignment', backref='subject', cascade='all,delete')


class Timetable(db.Model):
    __tablename__ = 'timetable'
    id          = db.Column(db.Integer, primary_key=True)
    subject_id  = db.Column(db.Integer, db.ForeignKey('subjects.id', ondelete='CASCADE'))
    day_of_week = db.Column(db.String(15), nullable=False)
    start_time  = db.Column(db.String(5), nullable=False)
    end_time    = db.Column(db.String(5), nullable=False)
    room        = db.Column(db.String(50))


class Event(db.Model):
    __tablename__ = 'events'
    id              = db.Column(db.Integer, primary_key=True)
    title           = db.Column(db.String(200), nullable=False)
    description     = db.Column(db.Text)
    event_date      = db.Column(db.Date, nullable=False)
    start_time      = db.Column(db.String(5), nullable=False)
    end_time        = db.Column(db.String(5), nullable=False)
    venue           = db.Column(db.String(100))
    created_by      = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'))
    club_id         = db.Column(db.Integer, db.ForeignKey('clubs.id', ondelete='SET NULL'), nullable=True)
    approval_status = db.Column(db.String(30), default='pending')
    reviewed_by     = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    reviewed_at     = db.Column(db.DateTime)
    rejection_note  = db.Column(db.Text)
    created_at      = db.Column(db.DateTime, default=datetime.utcnow)

    creator     = db.relationship('User', foreign_keys=[created_by], backref='created_events')
    club        = db.relationship('Club', backref='events')
    enrollments = db.relationship('EventEnrollment', backref='event', cascade='all,delete')


class EventEnrollment(db.Model):
    __tablename__ = 'event_enrollments'
    id          = db.Column(db.Integer, primary_key=True)
    event_id    = db.Column(db.Integer, db.ForeignKey('events.id', ondelete='CASCADE'))
    student_id  = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'))
    enrolled_at = db.Column(db.DateTime, default=datetime.utcnow)
    student     = db.relationship('User', backref='event_enrollments')
    __table_args__ = (db.UniqueConstraint('event_id', 'student_id'),)


class Attendance(db.Model):
    __tablename__ = 'attendance'
    id          = db.Column(db.Integer, primary_key=True)
    student_id  = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'))
    subject_id  = db.Column(db.Integer, db.ForeignKey('subjects.id', ondelete='CASCADE'))
    date        = db.Column(db.Date, nullable=False)
    status      = db.Column(db.String(20), nullable=False)
    event_id    = db.Column(db.Integer, db.ForeignKey('events.id', ondelete='SET NULL'), nullable=True)
    marked_by   = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    marked_at   = db.Column(db.DateTime, default=datetime.utcnow)
    student     = db.relationship('User', foreign_keys=[student_id], backref='attendance_records')
    subject     = db.relationship('Subject', backref='attendance_records')
    event       = db.relationship('Event', backref='excused_attendance')
    __table_args__ = (db.UniqueConstraint('student_id', 'subject_id', 'date'),)


class Assignment(db.Model):
    __tablename__ = 'assignments'
    id          = db.Column(db.Integer, primary_key=True)
    subject_id  = db.Column(db.Integer, db.ForeignKey('subjects.id', ondelete='CASCADE'))
    teacher_id  = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'))
    title       = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    deadline    = db.Column(db.DateTime, nullable=False)
    max_marks   = db.Column(db.Integer)
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)
    teacher     = db.relationship('User', backref='assignments')
    submissions = db.relationship('Submission', backref='assignment', cascade='all,delete')


class Submission(db.Model):
    __tablename__ = 'submissions'
    id             = db.Column(db.Integer, primary_key=True)
    assignment_id  = db.Column(db.Integer, db.ForeignKey('assignments.id', ondelete='CASCADE'))
    student_id     = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'))
    file_path      = db.Column(db.String(300))
    submitted_at   = db.Column(db.DateTime, default=datetime.utcnow)
    marks_obtained = db.Column(db.Integer)
    feedback       = db.Column(db.Text)
    status         = db.Column(db.String(20), default='submitted')
    student        = db.relationship('User', backref='submissions')
    __table_args__ = (db.UniqueConstraint('assignment_id', 'student_id'),)


class Club(db.Model):
    __tablename__ = 'clubs'
    id            = db.Column(db.Integer, primary_key=True)
    name          = db.Column(db.String(100), unique=True, nullable=False)
    description   = db.Column(db.Text)
    club_admin_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    created_at    = db.Column(db.DateTime, default=datetime.utcnow)
    admin         = db.relationship('User', backref='administered_clubs')
    roles         = db.relationship('ClubRole', backref='club', cascade='all,delete')
    memberships   = db.relationship('ClubMembership', backref='club', cascade='all,delete')
    messages      = db.relationship('ClubMessage', backref='club', cascade='all,delete')


class ClubRole(db.Model):
    __tablename__ = 'club_roles'
    id            = db.Column(db.Integer, primary_key=True)
    club_id       = db.Column(db.Integer, db.ForeignKey('clubs.id', ondelete='CASCADE'))
    role_name     = db.Column(db.String(80), nullable=False)
    is_title_role = db.Column(db.Boolean, default=False)
    __table_args__ = (db.UniqueConstraint('club_id', 'role_name'),)


class ClubMembership(db.Model):
    __tablename__ = 'club_memberships'
    id           = db.Column(db.Integer, primary_key=True)
    club_id      = db.Column(db.Integer, db.ForeignKey('clubs.id', ondelete='CASCADE'))
    student_id   = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'))
    club_role_id = db.Column(db.Integer, db.ForeignKey('club_roles.id', ondelete='SET NULL'), nullable=True)
    status       = db.Column(db.String(20), default='pending')
    joined_at    = db.Column(db.DateTime, default=datetime.utcnow)
    student      = db.relationship('User', backref='club_memberships')
    role         = db.relationship('ClubRole', backref='members')
    __table_args__ = (db.UniqueConstraint('club_id', 'student_id'),)


class ClubRequest(db.Model):
    __tablename__ = 'club_requests'
    id           = db.Column(db.Integer, primary_key=True)
    name         = db.Column(db.String(100), nullable=False)
    description  = db.Column(db.Text)
    requested_by = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'))
    status       = db.Column(db.String(20), default='pending')
    reviewed_by  = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    created_at   = db.Column(db.DateTime, default=datetime.utcnow)
    requester    = db.relationship('User', foreign_keys=[requested_by], backref='club_requests')


class Complaint(db.Model):
    __tablename__ = 'complaints'
    id           = db.Column(db.Integer, primary_key=True)
    raised_by    = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'))
    against_role = db.Column(db.String(20))
    target_id    = db.Column(db.Integer, nullable=True)
    title        = db.Column(db.String(200), nullable=False)
    description  = db.Column(db.Text, nullable=False)
    status       = db.Column(db.String(20), default='pending')
    response     = db.Column(db.Text)
    resolved_by  = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    created_at   = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at   = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    raiser       = db.relationship('User', foreign_keys=[raised_by], backref='complaints')


class Notification(db.Model):
    __tablename__ = 'notifications'
    id           = db.Column(db.Integer, primary_key=True)
    recipient_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=True)
    sender_id    = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    type         = db.Column(db.String(30), nullable=False)
    title        = db.Column(db.String(200), nullable=False)
    body         = db.Column(db.Text)
    is_read      = db.Column(db.Boolean, default=False)
    created_at   = db.Column(db.DateTime, default=datetime.utcnow)
    sender       = db.relationship('User', foreign_keys=[sender_id], backref='sent_notifications')


class ClubMessage(db.Model):
    __tablename__ = 'club_messages'
    id        = db.Column(db.Integer, primary_key=True)
    club_id   = db.Column(db.Integer, db.ForeignKey('clubs.id', ondelete='CASCADE'))
    sender_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'))
    message   = db.Column(db.Text, nullable=False)
    sent_at   = db.Column(db.DateTime, default=datetime.utcnow)
    sender    = db.relationship('User', backref='club_messages')
