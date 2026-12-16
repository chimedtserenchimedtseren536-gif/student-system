import os
from datetime import datetime
from functools import wraps
from urllib.parse import urlparse

from flask import Flask, render_template, request, redirect, url_for, flash, session, abort
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-secret-before-deploying")
db_url = os.environ.get("DATABASE_URL", "sqlite:///student_system_pro.db")
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql://", 1)
if db_url.startswith("postgresql://"):
    db_url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = db_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db = SQLAlchemy(app)

COURSES = [
    "Үйлдлийн системийн аюулгүй байдал",
    "Компьютерийн сүлжээ",
    "Англи хэл",
    "Веб программчлал ба аюулгүй байдал",
]

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False)  # teacher / student
    student_id = db.Column(db.String(40), db.ForeignKey("student.student_id"), nullable=True)
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class Student(db.Model):
    student_id = db.Column(db.String(40), primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    group_name = db.Column(db.String(80))
    grades = db.relationship("Grade", backref="student", cascade="all, delete-orphan")

class Grade(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.String(40), db.ForeignKey("student.student_id"), nullable=False)
    course = db.Column(db.String(160), nullable=False)
    score = db.Column(db.Float, nullable=False)
    updated_at = db.Column(db.String(30))
    __table_args__ = (db.UniqueConstraint("student_id", "course"),)

class GradeHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.String(40))
    course = db.Column(db.String(160))
    old_score = db.Column(db.Float)
    new_score = db.Column(db.Float)
    changed_at = db.Column(db.String(30))

class Exam(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    course = db.Column(db.String(160))
    exam_date = db.Column(db.String(20))
    exam_time = db.Column(db.String(20))
    room = db.Column(db.String(80))

class Assignment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    course = db.Column(db.String(160))
    title = db.Column(db.String(160))
    deadline = db.Column(db.String(60))
    description = db.Column(db.Text)

class Material(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    course = db.Column(db.String(160))
    title = db.Column(db.String(160))
    link = db.Column(db.Text)

class Selection(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.String(40))
    course = db.Column(db.String(160))
    __table_args__ = (db.UniqueConstraint("student_id", "course"),)

class ActivityLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    action = db.Column(db.String(120))
    details = db.Column(db.Text)
    created_at = db.Column(db.String(30))

def log(action, details):
    db.session.add(ActivityLog(action=action, details=details,
                               created_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    db.session.commit()

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

def teacher_required(fn):
    @wraps(fn)
    @login_required
    def wrapper(*args, **kwargs):
        user = db.session.get(User, session["user_id"])
        if not user or user.role != "teacher":
            abort(403)
        return fn(*args, **kwargs)
    return wrapper

@app.context_processor
def inject_globals():
    return {"current_user": db.session.get(User, session["user_id"]) if session.get("user_id") else None,
            "courses": COURSES}

@app.route("/")
def index():
    if "user_id" not in session:
        return redirect(url_for("login"))
    user = db.session.get(User, session["user_id"])
    return redirect(url_for("teacher_dashboard" if user.role == "teacher" else "student_dashboard"))

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password):
            session.clear()
            session["user_id"] = user.id
            log("Нэвтэрсэн", f"{username} ({user.role})")
            return redirect(url_for("index"))
        flash("Нэвтрэх нэр эсвэл нууц үг буруу байна.", "danger")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/teacher")
@teacher_required
def teacher_dashboard():
    return render_template("teacher.html",
        students=Student.query.order_by(Student.student_id).all(),
        grades=Grade.query.order_by(Grade.updated_at.desc()).all(),
        history=GradeHistory.query.order_by(GradeHistory.id.desc()).limit(100).all(),
        exams=Exam.query.order_by(Exam.exam_date).all(),
        assignments=Assignment.query.order_by(Assignment.id.desc()).all(),
        materials=Material.query.order_by(Material.id.desc()).all(),
        selections=Selection.query.order_by(Selection.id.desc()).all(),
        logs=ActivityLog.query.order_by(ActivityLog.id.desc()).limit(100).all())

@app.route("/student")
@login_required
def student_dashboard():
    user = db.session.get(User, session["user_id"])
    if user.role != "student" or not user.student_id:
        return redirect(url_for("teacher_dashboard"))
    student = db.session.get(Student, user.student_id)
    return render_template("student.html", student=student,
        grades=Grade.query.filter_by(student_id=user.student_id).all(),
        exams=Exam.query.order_by(Exam.exam_date).all(),
        assignments=Assignment.query.order_by(Assignment.id.desc()).all(),
        materials=Material.query.order_by(Material.id.desc()).all(),
        selections=Selection.query.filter_by(student_id=user.student_id).all())

@app.route("/students/add", methods=["POST"])
@teacher_required
def add_student():
    sid = request.form.get("student_id", "").strip()
    name = request.form.get("name", "").strip()
    group_name = request.form.get("group_name", "").strip()
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    if not all([sid, name, username, password]):
        flash("Оюутны код, нэр, нэвтрэх нэр, нууц үгийг бөглөнө үү.", "warning")
    elif len(password) < 8:
        flash("Нууц үг хамгийн багадаа 8 тэмдэгт байна.", "warning")
    elif Student.query.get(sid) or User.query.filter_by(username=username).first():
        flash("Оюутны код эсвэл нэвтрэх нэр давхцаж байна.", "danger")
    else:
        db.session.add(Student(student_id=sid, name=name, group_name=group_name))
        db.session.flush()
        user = User(username=username, role="student", student_id=sid)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        log("Оюутан бүртгэсэн", f"{name} ({sid})")
        flash("Оюутан болон нэвтрэх эрх амжилттай үүслээ.", "success")
    return redirect(url_for("teacher_dashboard") + "#students")

@app.route("/grades/save", methods=["POST"])
@teacher_required
def save_grade():
    sid = request.form.get("student_id", "").strip()
    course = request.form.get("course", "")
    try:
        score = float(request.form.get("score", ""))
        if not 0 <= score <= 100: raise ValueError()
    except ValueError:
        flash("Дүн 0–100 хооронд байх ёстой.", "danger")
        return redirect(url_for("teacher_dashboard") + "#grades")
    student = db.session.get(Student, sid)
    if not student or course not in COURSES:
        flash("Оюутан эсвэл хичээлийн мэдээлэл буруу байна.", "danger")
        return redirect(url_for("teacher_dashboard") + "#grades")
    grade = Grade.query.filter_by(student_id=sid, course=course).first()
    old = grade.score if grade else None
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if grade:
        grade.score, grade.updated_at = score, now
    else:
        db.session.add(Grade(student_id=sid, course=course, score=score, updated_at=now))
    db.session.add(GradeHistory(student_id=sid, course=course, old_score=old, new_score=score, changed_at=now))
    db.session.commit()
    log("Дүн шинэчилсэн" if old is not None else "Дүн бүртгэсэн", f"{student.name} - {course}: {score}")
    flash("Дүн хадгалагдлаа.", "success")
    return redirect(url_for("teacher_dashboard") + "#grades")

@app.route("/exams/add", methods=["POST"])
@teacher_required
def add_exam():
    course, date, time, room = [request.form.get(k, "").strip() for k in ("course","exam_date","exam_time","room")]
    try: datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        flash("Огноог YYYY-MM-DD хэлбэрээр оруулна уу.", "warning")
        return redirect(url_for("teacher_dashboard") + "#exams")
    if course not in COURSES or not time or not room:
        flash("Бүх талбарыг зөв бөглөнө үү.", "warning")
    else:
        db.session.add(Exam(course=course, exam_date=date, exam_time=time, room=room)); db.session.commit()
        log("Шалгалтын хуваарь нэмсэн", f"{course} - {date}")
        flash("Шалгалтын хуваарь хадгалагдлаа.", "success")
    return redirect(url_for("teacher_dashboard") + "#exams")

@app.route("/assignments/add", methods=["POST"])
@teacher_required
def add_assignment():
    course, title, deadline, desc = [request.form.get(k, "").strip() for k in ("course","title","deadline","description")]
    if course not in COURSES or not title or not deadline:
        flash("Хичээл, даалгаврын нэр, хугацааг бөглөнө үү.", "warning")
    else:
        db.session.add(Assignment(course=course, title=title, deadline=deadline, description=desc)); db.session.commit()
        log("Даалгавар нэмсэн", title); flash("Даалгавар нэмэгдлээ.", "success")
    return redirect(url_for("teacher_dashboard") + "#assignments")

@app.route("/materials/add", methods=["POST"])
@teacher_required
def add_material():
    course, title, link = [request.form.get(k, "").strip() for k in ("course","title","link")]
    if course not in COURSES or not title or not link:
        flash("Бүх талбарыг бөглөнө үү.", "warning")
    else:
        db.session.add(Material(course=course, title=title, link=link)); db.session.commit()
        log("Материал нэмсэн", title); flash("Материал хадгалагдлаа.", "success")
    return redirect(url_for("teacher_dashboard") + "#materials")

@app.route("/selections/add", methods=["POST"])
@login_required
def add_selection():
    user = db.session.get(User, session["user_id"])
    sid = user.student_id if user.role == "student" else request.form.get("student_id", "").strip()
    course = request.form.get("course", "")
    if not sid or not db.session.get(Student, sid) or course not in COURSES:
        flash("Оюутан эсвэл хичээлийн мэдээлэл буруу байна.", "warning")
    elif Selection.query.filter_by(student_id=sid, course=course).first():
        flash("Энэ хичээлийг өмнө нь сонгосон байна.", "warning")
    else:
        db.session.add(Selection(student_id=sid, course=course)); db.session.commit()
        log("Хичээл сонгосон", f"{sid} - {course}"); flash("Хичээл сонгогдлоо.", "success")
    target = "student_dashboard" if user.role == "student" else "teacher_dashboard"
    return redirect(url_for(target) + "#selection")

@app.errorhandler(403)
def forbidden(_):
    return render_template("error.html", code=403, message="Энэ үйлдлийг хийх эрхгүй байна."), 403

@app.errorhandler(404)
def not_found(_):
    return render_template("error.html", code=404, message="Хуудас олдсонгүй."), 404

with app.app_context():
    db.create_all()
    # Анхны багшийн эрхийг environment variable-аар үүсгэнэ.
    admin_name = os.environ.get("ADMIN_USERNAME")
    admin_password = os.environ.get("ADMIN_PASSWORD")
    if admin_name and admin_password and not User.query.filter_by(username=admin_name).first():
        teacher = User(username=admin_name, role="teacher")
        teacher.set_password(admin_password)
        db.session.add(teacher)
        db.session.commit()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
