import os
import re
import zipfile
import uuid
import tempfile
import secrets
import hashlib
import hmac
import smtplib

from email.message import EmailMessage
from pathlib import Path
from datetime import datetime
from time import time as current_time
from decimal import Decimal, InvalidOperation
from functools import wraps
from urllib.parse import quote_plus, urlparse

from dotenv import load_dotenv

from flask import (
    Flask,
    render_template,
    render_template_string,  
    request,
    redirect,
    url_for,
    flash,
    session,
    send_from_directory,
    abort,
    jsonify,
)

from flask_sqlalchemy import SQLAlchemy

from flask_login import (
    LoginManager,
    UserMixin,
    login_user,
    logout_user,
    login_required,
    current_user,
)

from flask_wtf import FlaskForm, CSRFProtect

from wtforms import StringField, PasswordField, SubmitField
from wtforms.validators import DataRequired, Email, Length

from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash



# =========================================================
# ENVIRONMENT CONFIGURATION
# =========================================================

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env", override=True)

app = Flask(__name__)

app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")

if not app.config["SECRET_KEY"]:
    raise RuntimeError("Set SECRET_KEY in your .env file.")

app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = (
    os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"
)

app.config["REMEMBER_COOKIE_HTTPONLY"] = True
app.config["REMEMBER_COOKIE_SAMESITE"] = "Lax"
app.config["REMEMBER_COOKIE_SECURE"] = (
    os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"
)

# Gmail SMTP configuration
MAIL_SERVER = os.getenv("MAIL_SERVER", "smtp.gmail.com")
MAIL_PORT = int(os.getenv("MAIL_PORT", "587"))
MAIL_USERNAME = os.getenv("MAIL_USERNAME", "").strip()
MAIL_PASSWORD = os.getenv("MAIL_PASSWORD", "")
MAIL_USE_TLS = os.getenv("MAIL_USE_TLS", "true").lower() == "true"

 


# =========================================================
# UPLOAD DIRECTORIES
# =========================================================

UPLOAD_FOLDER = Path(app.root_path) / "uploads" / "projects"
UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)

PROJECT_IMAGE_FOLDER = (
    Path(app.root_path) / "static" / "uploads" / "project_covers"
)

PROJECT_IMAGE_FOLDER.mkdir(parents=True, exist_ok=True)

ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}


# =========================================================
# PROJECT COVER IMAGE FUNCTIONS
# =========================================================

def save_project_cover(uploaded_file):

    if not uploaded_file or not uploaded_file.filename:
        return None

    original_name = secure_filename(uploaded_file.filename)

    if not original_name or "." not in original_name:
        raise ValueError("Please choose a valid image file.")

    extension = original_name.rsplit(".", 1)[1].lower()

    if extension not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError(
            "Only PNG, JPG, JPEG and WEBP images are allowed."
        )

    header = uploaded_file.stream.read(12)
    uploaded_file.stream.seek(0)

    valid = (
        (
            extension in {"jpg", "jpeg"}
            and header.startswith(b"\xff\xd8\xff")
        )
        or (
            extension == "png"
            and header.startswith(b"\x89PNG\r\n\x1a\n")
        )
        or (
            extension == "webp"
            and len(header) >= 12
            and header[:4] == b"RIFF"
            and header[8:12] == b"WEBP"
        )
    )

    if not valid:
        raise ValueError(
            "The uploaded file does not match its image extension."
        )

    filename = f"{uuid.uuid4().hex}.{extension}"

    uploaded_file.save(PROJECT_IMAGE_FOLDER / filename)

    return filename


def delete_project_cover(filename):

    if not filename or secure_filename(filename) != filename:
        return

    image_path = PROJECT_IMAGE_FOLDER / filename

    if image_path.is_file():
        image_path.unlink()
 
# =========================================================
# RAILWAY MYSQL DATABASE CONFIGURATION
# =========================================================

db_user = os.getenv("DB_USER", "root").strip()
db_password = os.getenv("DB_PASSWORD", "")
db_host = os.getenv("DB_HOST", "").strip()
db_port = os.getenv("DB_PORT", "").strip()
db_name = os.getenv("DB_NAME", "").strip()

if not all([db_user, db_password, db_host, db_port, db_name]):
    raise RuntimeError(
        "Check DB_USER, DB_PASSWORD, DB_HOST, DB_PORT and DB_NAME."
    )

app.config["SQLALCHEMY_DATABASE_URI"] = (
    f"mysql+pymysql://{quote_plus(db_user)}:"
    f"{quote_plus(db_password)}@{db_host}:{db_port}/"
    f"{db_name}?charset=utf8mb4"
)

app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
    "pool_pre_ping": True,
    "pool_recycle": 280,
    "connect_args": {
        "ssl_ca": str(BASE_DIR / "railway-ca.pem"),
        "ssl_verify_cert": True,
        "ssl_verify_identity": False,
    },
}

app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
csrf = CSRFProtect(app)
db = SQLAlchemy(app)

 

# =========================================================
# DATABASE MODELS
# =========================================================

class Student(UserMixin, db.Model):

    __tablename__ = "student"

    id = db.Column(db.Integer, primary_key=True)

    name = db.Column(db.String(100), nullable=False)

    email = db.Column(
        db.String(150),
        unique=True,
        nullable=False
    )

    phone = db.Column(db.String(20), nullable=False)

    college = db.Column(db.String(150), nullable=False)

    course = db.Column(db.String(100), nullable=False)

    password_hash = db.Column(db.String(255), nullable=False)


class Project(db.Model):

    __tablename__ = "project"

    id = db.Column(db.Integer, primary_key=True)

    title = db.Column(db.String(150), nullable=False)

    category = db.Column(
        db.String(100),
        nullable=False,
        default="Web Development"
    )

    description = db.Column(db.Text, nullable=False)

    price = db.Column(db.Numeric(10, 2), nullable=False)

    is_active = db.Column(
        db.Boolean,
        default=True,
        nullable=False
    )

    cover_image = db.Column(db.String(255), nullable=True)


class Admin(UserMixin, db.Model):

    __tablename__ = "admin"

    id = db.Column(db.Integer, primary_key=True)

    username = db.Column(
        db.String(100),
        unique=True,
        nullable=False
    )

    password_hash = db.Column(db.String(255), nullable=False)


class ProjectRequest(db.Model):

    __tablename__ = "project_request"

    id = db.Column(db.Integer, primary_key=True)

    student_id = db.Column(
        db.Integer,
        db.ForeignKey("student.id"),
        nullable=False
    )

    project_id = db.Column(
        db.Integer,
        db.ForeignKey("project.id"),
        nullable=False
    )

    status = db.Column(
        db.String(30),
        default="Pending",
        nullable=False
    )

    payment_reference = db.Column(db.String(120))

    payment_verified = db.Column(
        db.Boolean,
        default=False,
        nullable=False
    )

    delivery_link = db.Column(db.String(1000), nullable=True)

    delivery_filename = db.Column(db.String(255), nullable=True)

    delivered_at = db.Column(db.DateTime, nullable=True)


 # =========================================================
# ADMIN SECURITY CONFIGURATION
# =========================================================

ADMIN_IDLE_TIMEOUT = 10 * 60

ADMIN_MAX_SESSION_AGE = 30 * 60


# =========================================================
# ADMIN PAGE CACHE PROTECTION
# =========================================================

@app.after_request
def admin_no_cache(response):

    if (
        request.path == "/admin"
        or request.path.startswith("/admin/")
    ):

        response.headers["Cache-Control"] = (
            "no-store, no-cache, must-revalidate, private, max-age=0"
        )

        response.headers["Pragma"] = "no-cache"

        response.headers["Expires"] = "0"

    return response


# =========================================================
# ADMIN SESSION TIMEOUT
# =========================================================

@app.before_request
def check_admin_session():

    if not (
        request.path == "/admin"
        or request.path.startswith("/admin/")
    ):
        return None

    if request.endpoint == "admin_login":
        return None

    admin_id = session.get("admin_id")

    if not admin_id:
        return None

    created_at = session.get("_admin_created_at")
    last_activity = session.get("_admin_last_activity")

    now = current_time()

    valid_timestamps = (
        isinstance(created_at, (int, float))
        and isinstance(last_activity, (int, float))
    )

    if not valid_timestamps:

        session.clear()

        flash(
            "Your admin session expired. Please log in again.",
            "error"
        )

        return redirect(url_for("admin_login"))

    idle_expired = (
        now - last_activity >= ADMIN_IDLE_TIMEOUT
    )

    maximum_expired = (
        now - created_at >= ADMIN_MAX_SESSION_AGE
    )

    if idle_expired or maximum_expired:

        session.clear()

        flash(
            "Your admin session expired. Please log in again.",
            "error"
        )

        return redirect(url_for("admin_login"))

    admin = db.session.get(Admin, admin_id)

    if admin is None:

        session.clear()

        flash(
            "Invalid admin session. Please log in again.",
            "error"
        )

        return redirect(url_for("admin_login"))

    session["_admin_last_activity"] = now

    return None

# =========================================================
# ADMIN AUTHORIZATION DECORATOR
# =========================================================

def admin_required(view_function):

    @wraps(view_function)
    def wrapped_view(*args, **kwargs):

        admin_id = session.get("admin_id")

        if not admin_id:

            flash(
                "Please log in as admin first.",
                "error"
            )

            return redirect(url_for("admin_login"))

        admin = db.session.get(Admin, admin_id)

        if admin is None:

            session.clear()

            flash(
                "Admin session is invalid. Please log in again.",
                "error"
            )

            return redirect(url_for("admin_login"))

        return view_function(*args, **kwargs)

    return wrapped_view

# =========================================================
# ADMIN LOGIN
# =========================================================

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():

    admin_id = session.get("admin_id")

    if admin_id:

        admin = db.session.get(Admin, admin_id)

        created_at = session.get("_admin_created_at")
        last_activity = session.get("_admin_last_activity")

        now = current_time()

        valid_timestamps = (
            isinstance(created_at, (int, float))
            and isinstance(last_activity, (int, float))
        )

        if admin and valid_timestamps:

            idle_expired = (
                now - last_activity >= ADMIN_IDLE_TIMEOUT
            )

            maximum_expired = (
                now - created_at >= ADMIN_MAX_SESSION_AGE
            )

            if not idle_expired and not maximum_expired:

                session["_admin_last_activity"] = now

                return redirect(url_for("admin_dashboard"))

        session.clear()

    if request.method == "POST":

        username = request.form.get(
            "username", ""
        ).strip()

        password = request.form.get("password", "")

        admin = db.session.execute(
            db.select(Admin).filter_by(username=username)
        ).scalar_one_or_none()

        if admin and check_password_hash(
            admin.password_hash,
            password
        ):

            session.clear()

            session.permanent = False

            session["admin_id"] = admin.id
            session["admin_username"] = admin.username

            now = current_time()

            session["_admin_created_at"] = now
            session["_admin_last_activity"] = now

            flash(
                "Admin login successful.",
                "success"
            )

            return redirect(url_for("admin_dashboard"))

        flash(
            "Invalid admin username or password.",
            "error"
        )

    return render_template("admin_login.html")

# =========================================================
# ADD PROJECT
# =========================================================

@app.route("/admin/projects/add", methods=["GET", "POST"])
@admin_required
def add_project():

    return save_project_form()


# =========================================================
# EDIT PROJECT
# =========================================================

@app.route(
    "/admin/projects/<int:project_id>/edit",
    methods=["GET", "POST"]
)
@admin_required
def edit_project(project_id):

    project = db.get_or_404(Project, project_id)

    return save_project_form(project)

# =========================================================
# PROJECT FORM
# =========================================================

def save_project_form(project=None):

    is_edit = project is not None

    allowed_categories = {
        "Web Development",
        "Python",
        "Java",
        "Cloud Computing",
        "Cybersecurity",
        "Data Science",
        "Android Development",
        "Other",
    }

    if request.method == "POST":

        title = request.form.get("title", "").strip()
        category = request.form.get("category", "").strip()

        description = request.form.get(
            "description", ""
        ).strip()

        price_text = request.form.get(
            "price", ""
        ).strip()

        is_active = (
            request.form.get("is_active") == "on"
        )

        if (
            not title
            or len(title) > 150
            or not description
            or category not in allowed_categories
        ):

            flash(
                "Please enter a title, description and valid category.",
                "error"
            )

            return render_template(
                "add_project.html",
                project=project
            )

        try:

            price = Decimal(price_text)

            if (
                not price.is_finite()
                or price < 0
                or price > Decimal("99999999.99")
            ):
                raise InvalidOperation

            price = price.quantize(Decimal("0.01"))

        except (InvalidOperation, ValueError):

            flash(
                "Please enter a valid project price.",
                "error"
            )

            return render_template(
                "add_project.html",
                project=project
            )

        new_cover = None

        uploaded_image = request.files.get("cover_image")

        try:

            if uploaded_image and uploaded_image.filename:

                new_cover = save_project_cover(uploaded_image)

        except ValueError as error:

            flash(str(error), "error")

            return render_template(
                "add_project.html",
                project=project
            )

        old_cover = (
            project.cover_image
            if is_edit and new_cover
            else None
        )

        if is_edit:

            project.title = title
            project.category = category
            project.description = description
            project.price = price
            project.is_active = is_active

            if new_cover:
                project.cover_image = new_cover

        else:

            project = Project(
                title=title,
                category=category,
                description=description,
                price=price,
                is_active=is_active,
                cover_image=new_cover,
            )

            db.session.add(project)

        try:

            db.session.commit()

            if old_cover:
                delete_project_cover(old_cover)

            flash(
                "Project updated successfully."
                if is_edit
                else "Project added successfully.",
                "success"
            )

            return redirect(url_for("admin_dashboard"))

        except Exception:

            db.session.rollback()

            if new_cover:
                delete_project_cover(new_cover)

            app.logger.exception("Could not save project")

            flash(
                "Project could not be saved. Please try again.",
                "error"
            )

    return render_template(
        "add_project.html",
        project=project
    )

# =========================================================
# DELETE PROJECT
# =========================================================

@app.route(
    "/admin/projects/<int:project_id>/delete",
    methods=["POST"]
)
@admin_required
def delete_project(project_id):

    project = db.get_or_404(Project, project_id)

    has_requests = db.session.execute(
        db.select(ProjectRequest.id)
        .filter_by(project_id=project_id)
        .limit(1)
    ).first()

    if has_requests:

        flash(
            "This project has student requests and cannot be deleted. "
            "Mark it inactive instead.",
            "error"
        )

        return redirect(url_for("admin_dashboard"))

    old_cover = project.cover_image

    try:

        db.session.delete(project)
        db.session.commit()

        if old_cover:
            delete_project_cover(old_cover)

        flash(
            "Project deleted successfully.",
            "success"
        )

    except Exception:

        db.session.rollback()

        app.logger.exception("Could not delete project")

        flash(
            "Project could not be deleted. Please try again.",
            "error"
        )

    return redirect(url_for("admin_dashboard"))


# =========================================================
# ADMIN DASHBOARD
# =========================================================

@app.route("/admin/dashboard")
@admin_required
def admin_dashboard():

    projects = db.session.execute(
        db.select(Project)
        .order_by(Project.id.desc())
    ).scalars().all()

    students = db.session.execute(
        db.select(Student)
        .order_by(Student.id.desc())
    ).scalars().all()

    return render_template(
        "admin_dashboard.html",
        projects=projects,
        students=students,
        total_students=len(students),
        admin_username=session.get("admin_username"),
    )
 
 # =========================================================
# ADMIN LOGOUT
# =========================================================

@app.route("/admin/logout", methods=["POST"])
@admin_required
def admin_logout():

    session.clear()

    flash(
        "Admin logged out successfully.",
        "success"
    )

    return redirect(url_for("home"))


  
# ===================================================
# HOME PAGE
# =========================================================

@app.route("/")
def home():

    projects = db.session.execute(
        db.select(Project)
        .filter_by(is_active=True)
        .order_by(Project.id.desc())
    ).scalars().all()

    return render_template(
        "index.html",
        projects=projects
    )


  
 

 

          
# =========================================================
# HEALTH CHECK
# =========================================================

@app.get("/health")
def health():

    try:

        db.session.execute(db.text("SELECT 1"))

        return {
            "status": "ok",
            "database": "connected"
        }

    except Exception:

        db.session.rollback()

        app.logger.exception("Database health check failed")

        return {
            "status": "error",
            "database": "disconnected"
        }, 500


# =========================================================
# APPLICATION START
# =========================================================

if __name__ == "__main__":

    with app.app_context():
        db.create_all()

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=os.getenv("FLASK_DEBUG", "false").lower() == "true"
    )
