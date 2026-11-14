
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
# ENVIRONMENT
# =========================================================

load_dotenv()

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


# =========================================================
# GMAIL OTP CONFIGURATION
# =========================================================

MAIL_SERVER = os.getenv("MAIL_SERVER", "smtp.gmail.com")
MAIL_PORT = int(os.getenv("MAIL_PORT", "587"))

MAIL_USE_TLS = (
    os.getenv("MAIL_USE_TLS", "true").lower() == "true"
)

MAIL_USERNAME = os.getenv("MAIL_USERNAME", "").strip()

MAIL_PASSWORD = os.getenv(
    "MAIL_PASSWORD", ""
).replace(" ", "")

OTP_EXPIRY_SECONDS = 300
OTP_RESEND_SECONDS = 60
OTP_MAX_ATTEMPTS = 5

REGISTRATION_VERIFICATION_EXPIRY = 600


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
# DATABASE CONFIGURATION
# =========================================================

db_user = quote_plus(os.getenv("DB_USER", ""))
db_password = quote_plus(os.getenv("DB_PASSWORD", ""))
db_host = os.getenv("DB_HOST", "")
db_port = os.getenv("DB_PORT", "")
db_name = os.getenv("DB_NAME", "")

if not all([db_user, db_password, db_host, db_port, db_name]):
    raise RuntimeError(
        "Set DB_USER, DB_PASSWORD, DB_HOST, DB_PORT and DB_NAME."
    )

ca_cert = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "ca.pem"
)

connect_args = {}

if os.path.isfile(ca_cert):
    connect_args["ssl"] = {"ca": ca_cert}

app.config["SQLALCHEMY_DATABASE_URI"] = (
    f"mysql+pymysql://{db_user}:{db_password}"
    f"@{db_host}:{db_port}/{db_name}?charset=utf8mb4"
)

app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
    "connect_args": connect_args,
    "pool_pre_ping": True,
}

app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

csrf = CSRFProtect(app)

db = SQLAlchemy(app)


# =========================================================
# FLASK LOGIN
# =========================================================

login_manager = LoginManager()

login_manager.login_view = "login"

login_manager.init_app(app)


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
# STUDENT USER LOADER
# =========================================================

@login_manager.user_loader
def load_user(user_id):

    try:
        student = db.session.get(Student, int(user_id))

        if student is None:
            return None

        # Password બદલાયા પછી જૂના sessions reject થશે.
        session_password_hash = session.get("_auth_password_hash")

        if not session_password_hash:
            return None

        if not hmac.compare_digest(
            str(session_password_hash),
            str(student.password_hash)
        ):
            return None

        return student

    except (ValueError, TypeError):
        return None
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
# STUDENT PROJECT DOWNLOAD
# =========================================================

@app.route("/my-requests/<int:request_id>/download")
@login_required
def download_project_file(request_id):

    project_request = db.session.get(
        ProjectRequest,
        request_id
    )

    if (
        project_request is None
        or project_request.student_id != current_user.id
        or project_request.status != "Delivered"
        or project_request.delivered_at is None
        or not project_request.payment_verified
        or not project_request.delivery_filename
    ):

        abort(404)

    return send_from_directory(
        UPLOAD_FOLDER,
        project_request.delivery_filename,
        as_attachment=True,
        download_name="Brightline-Project.zip",
    )


# =========================================================
# ADMIN REQUESTS
# =========================================================

@app.route("/admin/requests")
@admin_required
def admin_requests():

    requests_list = db.session.execute(
        db.select(
            ProjectRequest,
            Student,
            Project
        )
        .join(
            Student,
            ProjectRequest.student_id == Student.id
        )
        .join(
            Project,
            ProjectRequest.project_id == Project.id
        )
        .filter(
            ProjectRequest.status != "Cart"
        )
        .order_by(
            ProjectRequest.id.desc()
        )
    ).all()

    return render_template(
        "admin_requests.html",
        requests_list=requests_list,
    )


# =========================================================
# ADMIN PROJECT ZIP UPLOAD
# =========================================================

@app.route(
    "/admin/requests/<int:request_id>/upload",
    methods=["POST"]
)
@admin_required
def upload_project_file(request_id):

    project_request = db.session.get(
        ProjectRequest,
        request_id
    )

    if (
        project_request is None
        or project_request.status == "Cart"
    ):

        flash(
            "Project request not found.",
            "error"
        )

        return redirect(url_for("admin_requests"))

    if not project_request.payment_verified:

        flash(
            "Verify payment before uploading the project.",
            "error"
        )

        return redirect(url_for("admin_requests"))

    if project_request.delivered_at is not None:

        flash(
            "This project is already delivered and locked.",
            "error"
        )

        return redirect(url_for("admin_requests"))

    uploaded_file = request.files.get("delivery_file")

    if not uploaded_file or not uploaded_file.filename:

        flash(
            "Please select a ZIP file.",
            "error"
        )

        return redirect(url_for("admin_requests"))

    original_name = secure_filename(uploaded_file.filename)

    if not original_name.lower().endswith(".zip"):

        flash(
            "Only ZIP files are allowed.",
            "error"
        )

        return redirect(url_for("admin_requests"))

    UPLOAD_FOLDER.mkdir(
        parents=True,
        exist_ok=True
    )

    temp_path = None

    try:

        with tempfile.NamedTemporaryFile(
            dir=UPLOAD_FOLDER,
            suffix=".tmp",
            delete=False,
        ) as temp_file:

            temp_path = Path(temp_file.name)

            uploaded_file.save(temp_path)

        if not zipfile.is_zipfile(temp_path):

            flash(
                "The selected file is not a valid ZIP archive.",
                "error"
            )

            return redirect(url_for("admin_requests"))

        saved_name = f"request_{request_id}.zip"

        destination = UPLOAD_FOLDER / saved_name

        os.replace(temp_path, destination)

        temp_path = None

        project_request.delivery_filename = saved_name
        project_request.delivery_link = None
        project_request.status = "Ready for Delivery"

        db.session.commit()

        flash(
            "Project ZIP uploaded successfully.",
            "success"
        )

    except Exception:

        db.session.rollback()

        app.logger.exception("Project ZIP upload failed")

        flash(
            "Could not upload the project ZIP.",
            "error"
        )

    finally:

        if temp_path and temp_path.exists():
            temp_path.unlink()

    return redirect(url_for("admin_requests"))


# =========================================================
# ADMIN DELIVERY LINK
# =========================================================

@app.route(
    "/admin/requests/<int:request_id>/delivery",
    methods=["POST"]
)
@admin_required
def update_delivery_link(request_id):

    project_request = db.session.get(
        ProjectRequest,
        request_id
    )

    if (
        project_request is None
        or project_request.status == "Cart"
    ):

        flash(
            "Project request not found.",
            "error"
        )

        return redirect(url_for("admin_requests"))

    if not project_request.payment_verified:

        flash(
            "Verify the demo payment before providing delivery.",
            "error"
        )

        return redirect(url_for("admin_requests"))

    if project_request.delivered_at is not None:

        flash(
            "This project is already delivered and locked.",
            "error"
        )

        return redirect(url_for("admin_requests"))

    delivery_link = request.form.get(
        "delivery_link",
        ""
    ).strip()

    if len(delivery_link) > 1000:

        flash(
            "Delivery link is too long.",
            "error"
        )

        return redirect(url_for("admin_requests"))

    if delivery_link:

        parsed = urlparse(delivery_link)

        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
        ):

            flash(
                "Enter a valid HTTP or HTTPS delivery link.",
                "error"
            )

            return redirect(url_for("admin_requests"))

    project_request.delivery_link = delivery_link or None

    if delivery_link:
        project_request.status = "Ready for Delivery"

    try:

        db.session.commit()

        flash(
            "Delivery details updated successfully.",
            "success"
        )

    except Exception:

        db.session.rollback()

        app.logger.exception("Delivery update failed")

        flash(
            "Could not update delivery details.",
            "error"
        )

    return redirect(url_for("admin_requests"))


# =========================================================
# MARK REQUEST DELIVERED
# =========================================================

@app.route(
    "/admin/requests/<int:request_id>/mark-delivered",
    methods=["POST"]
)
@admin_required
def mark_request_delivered(request_id):

    project_request = db.session.get(
        ProjectRequest,
        request_id
    )

    if (
        project_request is None
        or project_request.status == "Cart"
    ):

        flash(
            "Project request not found.",
            "error"
        )

        return redirect(url_for("admin_requests"))

    if project_request.delivered_at is not None:

        flash(
            "This project is already delivered and locked.",
            "error"
        )

        return redirect(url_for("admin_requests"))

    if not project_request.payment_verified:

        flash(
            "Verify payment before delivering the project.",
            "error"
        )

        return redirect(url_for("admin_requests"))

    if (
        not project_request.delivery_filename
        and not project_request.delivery_link
    ):

        flash(
            "Upload a ZIP file or save a delivery link "
            "before marking as delivered.",
            "error"
        )

        return redirect(url_for("admin_requests"))

    project_request.status = "Delivered"
    project_request.delivered_at = datetime.utcnow()

    try:

        db.session.commit()

        flash(
            "Project delivered successfully. Request is now locked.",
            "success"
        )

    except Exception:

        db.session.rollback()

        app.logger.exception(
            "Could not mark project as delivered"
        )

        flash(
            "Could not mark the project as delivered.",
            "error"
        )

    return redirect(url_for("admin_requests"))


# =========================================================
# UPDATE REQUEST STATUS
# =========================================================

@app.route(
    "/admin/requests/<int:request_id>/status",
    methods=["POST"]
)
@admin_required
def update_request_status(request_id):

    project_request = db.session.get(
        ProjectRequest,
        request_id
    )

    if (
        project_request is None
        or project_request.status == "Cart"
    ):

        flash(
            "Project request not found.",
            "error"
        )

        return redirect(url_for("admin_requests"))

    if project_request.delivered_at is not None:

        flash(
            "This project is already delivered and locked.",
            "error"
        )

        return redirect(url_for("admin_requests"))

    new_status = request.form.get(
        "status",
        ""
    ).strip()

    allowed_statuses = {
        "Pending",
        "Payment Pending",
        "Verification Pending",
        "Confirmed",
        "In Progress",
        "Ready for Delivery",
        "Completed",
        "Rejected",
    }

    if new_status not in allowed_statuses:

        flash(
            "Invalid request status.",
            "error"
        )

        return redirect(url_for("admin_requests"))

    if new_status in {
        "Confirmed",
        "In Progress",
        "Ready for Delivery",
        "Completed",
    } and not project_request.payment_verified:

        flash(
            "Verify the payment before confirming this request.",
            "error"
        )

        return redirect(url_for("admin_requests"))

    project_request.status = new_status

    try:

        db.session.commit()

        flash(
            "Project request status updated.",
            "success"
        )

    except Exception:

        db.session.rollback()

        app.logger.exception(
            "Could not update project request status"
        )

        flash(
            "Could not update the status. Please try again.",
            "error"
        )

    return redirect(url_for("admin_requests"))


# =========================================================
# VERIFY PAYMENT
# =========================================================

@app.route(
    "/admin/requests/<int:request_id>/verify-payment",
    methods=["POST"]
)
@admin_required
def verify_request_payment(request_id):

    project_request = db.session.get(
        ProjectRequest,
        request_id
    )

    if (
        project_request is None
        or project_request.status == "Cart"
    ):

        flash(
            "Project request not found.",
            "error"
        )

        return redirect(url_for("admin_requests"))

    if project_request.delivered_at is not None:

        flash(
            "This project is already delivered and locked.",
            "error"
        )

        return redirect(url_for("admin_requests"))

    if not project_request.payment_reference:

        flash(
            "No payment reference has been submitted by the student.",
            "error"
        )

        return redirect(url_for("admin_requests"))

    project_request.payment_verified = True
    project_request.status = "Confirmed"

    try:

        db.session.commit()

        flash(
            "Payment marked as verified and request confirmed.",
            "success"
        )

    except Exception:

        db.session.rollback()

        app.logger.exception("Payment verification update failed")

        flash(
            "Could not update payment verification.",
            "error"
        )

    return redirect(url_for("admin_requests"))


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


# =========================================================
# STUDENT REGISTRATION FORM
# =========================================================

class RegistrationForm(FlaskForm):

    name = StringField(
        "Full Name",
        validators=[
            DataRequired(),
            Length(min=2, max=100)
        ]
    )

    email = StringField(
        "Email",
        validators=[
            DataRequired(),
            Email(),
            Length(max=150)
        ]
    )

    phone = StringField(
        "Phone Number",
        validators=[
            DataRequired(),
            Length(min=10, max=20)
        ]
    )

    college = StringField(
        "College",
        validators=[
            DataRequired(),
            Length(max=150)
        ]
    )

    course = StringField(
        "Course",
        validators=[
            DataRequired(),
            Length(max=100)
        ]
    )

    password = PasswordField(
        "Password",
        validators=[
            DataRequired(),
            Length(min=8, max=128)
        ]
    )

    submit = SubmitField("Register")


# =========================================================
# STUDENT LOGIN FORM
# =========================================================

class LoginForm(FlaskForm):

    email = StringField(
        "Email",
        validators=[
            DataRequired(),
            Email()
        ]
    )

    password = PasswordField(
        "Password",
        validators=[
            DataRequired()
        ]
    )

    submit = SubmitField("Login")


# =========================================================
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
# GMAIL OTP HELPERS
# =========================================================

def hash_otp(otp):

    return hmac.new(
        app.config["SECRET_KEY"].encode(),
        otp.encode(),
        hashlib.sha256
    ).hexdigest()


def is_valid_gmail(email):

    if not email or len(email) > 150:
        return False

    return bool(
        re.fullmatch(
            r"[A-Za-z0-9._%+-]+@gmail\.com",
            email,
            flags=re.IGNORECASE
        )
    )


def send_registration_otp(email, otp):

    if not MAIL_USERNAME or not MAIL_PASSWORD:
        raise RuntimeError(
            "Gmail SMTP credentials are not configured."
        )

    if not MAIL_USERNAME.lower().endswith("@gmail.com"):
        raise RuntimeError(
            "MAIL_USERNAME must be a Gmail address."
        )

    message = EmailMessage()

    message["Subject"] = "Brightline - Verify Your Email"
    message["From"] = MAIL_USERNAME
    message["To"] = email

    message.set_content(f"""
Hello,

Thank you for registering with Brightline.

Your email verification OTP is:

{otp}

This OTP expires in 5 minutes.

Do not share this OTP with anyone.

If you did not request this verification, ignore this email.

Regards,
Brightline Team
""")

    with smtplib.SMTP(
        MAIL_SERVER,
        MAIL_PORT,
        timeout=20
    ) as server:

        server.ehlo()

        if MAIL_USE_TLS:
            server.starttls()
            server.ehlo()

        server.login(MAIL_USERNAME, MAIL_PASSWORD)

        server.send_message(message)


def clear_registration_otp():

    for key in (
        "registration_otp_hash",
        "registration_otp_email",
        "registration_otp_created",
        "registration_otp_last_sent",
        "registration_otp_attempts",
    ):
        session.pop(key, None)


def clear_registration_verification():

    session.pop("verified_registration_email", None)
    session.pop("verified_registration_at", None)

# =========================================================
# FORGOT PASSWORD - CONFIGURATION
# =========================================================

PASSWORD_RESET_EXPIRY = 300
PASSWORD_RESET_RESEND_SECONDS = 60
PASSWORD_RESET_MAX_ATTEMPTS = 5
PASSWORD_RESET_VERIFICATION_EXPIRY = 600


# =========================================================
# PASSWORD RESET SESSION HELPERS
# =========================================================

def clear_password_reset_otp():

    for key in (
        "password_reset_otp_hash",
        "password_reset_email",
        "password_reset_created",
        "password_reset_last_sent",
        "password_reset_attempts",
    ):
        session.pop(key, None)


def clear_password_reset_verification():

    session.pop("password_reset_verified_email", None)
    session.pop("password_reset_verified_at", None)


def clear_password_reset():

    clear_password_reset_otp()
    clear_password_reset_verification()

def send_account_deletion_otp(email, otp):

    if not MAIL_USERNAME or not MAIL_PASSWORD:
        raise RuntimeError("Gmail SMTP credentials are not configured.")

    message = EmailMessage()
    message["Subject"] = "Brightline - Account Deletion Verification"
    message["From"] = MAIL_USERNAME
    message["To"] = email

    message.set_content(f"""
Hello,

We received a request to delete your Brightline account.

Your account deletion verification OTP is:

{otp}

This OTP expires in 5 minutes.

If you did not request account deletion, do not share this OTP
and secure your account.

Regards,
Brightline Team
""")

    with smtplib.SMTP(MAIL_SERVER, MAIL_PORT, timeout=20) as server:
        server.ehlo()

        if MAIL_USE_TLS:
            server.starttls()
            server.ehlo()

        server.login(MAIL_USERNAME, MAIL_PASSWORD)
        server.send_message(message)


def clear_account_deletion_session():

    for key in (
        "delete_account_otp_hash",
        "delete_account_email",
        "delete_account_student_id",
        "delete_account_created",
        "delete_account_last_sent",
        "delete_account_attempts",
    ):
        session.pop(key, None)


# =========================================================
# PASSWORD RESET EMAIL
# =========================================================

def send_password_reset_otp(email, otp):

    if not MAIL_USERNAME or not MAIL_PASSWORD:
        raise RuntimeError(
            "Gmail SMTP credentials are not configured."
        )

    if not MAIL_USERNAME.lower().endswith("@gmail.com"):
        raise RuntimeError(
            "MAIL_USERNAME must be a Gmail address."
        )

    message = EmailMessage()

    message["Subject"] = "Brightline - Password Reset OTP"
    message["From"] = MAIL_USERNAME
    message["To"] = email

    message.set_content(f"""
Hello,

We received a request to reset your Brightline account password.

Your password reset OTP is:

{otp}

This OTP expires in 5 minutes.

You can use this OTP only once.

Do not share this OTP with anyone.

If you did not request a password reset, please ignore this email.

Regards,
Brightline Team
""")

    with smtplib.SMTP(
        MAIL_SERVER,
        MAIL_PORT,
        timeout=20
    ) as server:

        server.ehlo()

        if MAIL_USE_TLS:
            server.starttls()
            server.ehlo()

        server.login(MAIL_USERNAME, MAIL_PASSWORD)

        server.send_message(message)


# =========================================================
# FORGOT PASSWORD PAGE
# =========================================================


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():

    if current_user.is_authenticated:
        return redirect(url_for("profile"))

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()

        if not is_valid_gmail(email):
            flash(
                "Please enter a valid Gmail address.",
                "error"
            )
            return render_template_string(FORGOT_PASSWORD_HTML)

        now = current_time()

        # Resend cooldown for the same browser session.
        last_sent = session.get("password_reset_last_sent")
        previous_email = session.get("password_reset_email")

        if (
            previous_email == email
            and isinstance(last_sent, (int, float))
            and now - last_sent < PASSWORD_RESET_RESEND_SECONDS
        ):
            remaining = int(
                PASSWORD_RESET_RESEND_SECONDS - (now - last_sent)
            ) + 1

            flash(
                f"Please wait {remaining} seconds before requesting another OTP.",
                "error"
            )
            return render_template_string(FORGOT_PASSWORD_HTML)

        student = db.session.execute(
            db.select(Student).filter_by(email=email)
        ).scalar_one_or_none()

        # Clear any previous password-reset session.
        clear_password_reset()

        if student:
            otp = f"{secrets.randbelow(1000000):06d}"

            try:
                send_password_reset_otp(email, otp)

                session["password_reset_otp_hash"] = hash_otp(otp)
                session["password_reset_email"] = email
                session["password_reset_created"] = now
                session["password_reset_last_sent"] = now
                session["password_reset_attempts"] = 0

            except Exception:
                app.logger.exception(
                    "Password reset email delivery failed"
                )

                flash(
                    "We could not process your request right now. Please try again later.",
                    "error"
                )
                return render_template_string(FORGOT_PASSWORD_HTML)

        else:
            # Store a dummy OTP hash to keep the response consistent.
            dummy_otp = f"{secrets.randbelow(1000000):06d}"

            session["password_reset_otp_hash"] = hash_otp(dummy_otp)
            session["password_reset_email"] = email
            session["password_reset_created"] = now
            session["password_reset_last_sent"] = now
            session["password_reset_attempts"] = 0

        flash(
            "If an account exists for this Gmail address, a password reset OTP has been sent.",
            "success"
        )

        return redirect(url_for("verify_reset_otp"))

    return render_template_string(FORGOT_PASSWORD_HTML)

# =========================================================
# VERIFY PASSWORD RESET OTP
# =========================================================

@app.route("/verify-reset-otp", methods=["GET", "POST"])
def verify_reset_otp():

    if current_user.is_authenticated:
        return redirect(url_for("profile"))

    if request.method == "POST":

        otp = request.form.get(
            "otp", ""
        ).strip()

        otp_hash = session.get(
            "password_reset_otp_hash"
        )

        email = session.get(
            "password_reset_email"
        )

        created_at = session.get(
            "password_reset_created"
        )

        attempts = session.get(
            "password_reset_attempts", 0
        )

        if (
            not otp_hash
            or not email
            or not isinstance(created_at, (int, float))
        ):

            clear_password_reset()

            flash(
                "Please request a new password reset OTP.",
                "error"
            )

            return redirect(url_for("forgot_password"))

        if current_time() - created_at > PASSWORD_RESET_EXPIRY:

            clear_password_reset()

            flash(
                "OTP expired. Please request a new OTP.",
                "error"
            )

            return redirect(url_for("forgot_password"))

        if (
            not isinstance(attempts, int)
            or attempts >= PASSWORD_RESET_MAX_ATTEMPTS
        ):

            clear_password_reset()

            flash(
                "Too many incorrect attempts. Please request a new OTP.",
                "error"
            )

            return redirect(url_for("forgot_password"))

        if not re.fullmatch(r"\d{6}", otp):

            session["password_reset_attempts"] = attempts + 1

            flash(
                "Enter a valid 6-digit OTP.",
                "error"
            )

            return render_template_string(VERIFY_RESET_OTP_HTML)

        if not hmac.compare_digest(
            hash_otp(otp),
            otp_hash
        ):

            session["password_reset_attempts"] = attempts + 1

            flash(
                "Incorrect OTP. Please try again.",
                "error"
            )

            return render_template_string(VERIFY_RESET_OTP_HTML)

        # Confirm account still exists.
        student = db.session.execute(
            db.select(Student).filter_by(email=email)
        ).scalar_one_or_none()

        if student is None:

            clear_password_reset()

            flash(
                "Password reset could not be completed. Please try again.",
                "error"
            )

            return redirect(url_for("forgot_password"))

        # Mark email verified before clearing OTP.
        session["password_reset_verified_email"] = email
        session["password_reset_verified_at"] = current_time()

        clear_password_reset_otp()

        return redirect(url_for("reset_password"))

    if not session.get("password_reset_otp_hash"):

        if not session.get("password_reset_verified_email"):

            flash(
                "Please request a password reset OTP first.",
                "error"
            )

            return redirect(url_for("forgot_password"))

    return render_template_string(VERIFY_RESET_OTP_HTML)


# =========================================================
# SET NEW PASSWORD
# =========================================================

@app.route("/reset-password", methods=["GET", "POST"])
def reset_password():

    if current_user.is_authenticated:
        return redirect(url_for("profile"))

    email = session.get(
        "password_reset_verified_email"
    )

    verified_at = session.get(
        "password_reset_verified_at"
    )

    valid_verification = (
        isinstance(verified_at, (int, float))
        and current_time() - verified_at
        <= PASSWORD_RESET_VERIFICATION_EXPIRY
    )

    if not email or not valid_verification:

        clear_password_reset()

        flash(
            "Your password reset verification has expired. Please start again.",
            "error"
        )

        return redirect(url_for("forgot_password"))

    if request.method == "POST":

        password = request.form.get(
            "password", ""
        )

        confirm_password = request.form.get(
            "confirm_password", ""
        )

        if len(password) < 8 or len(password) > 128:

            flash(
                "Password must be between 8 and 128 characters.",
                "error"
            )

            return render_template_string(RESET_PASSWORD_HTML)

        if password != confirm_password:

            flash(
                "Passwords do not match.",
                "error"
            )

            return render_template_string(RESET_PASSWORD_HTML)

        student = db.session.execute(
            db.select(Student).filter_by(email=email)
        ).scalar_one_or_none()

        if student is None:

            clear_password_reset()

            flash(
                "Password reset could not be completed.",
                "error"
            )

            return redirect(url_for("forgot_password"))

        student.password_hash = generate_password_hash(password)

        try:

            db.session.commit()

            # Remove reset verification and any current session.
            clear_password_reset()
            logout_user()
            session.clear()

            flash(
                "Your password has been reset successfully. Please log in with your new password.",
                "success"
            )

            return redirect(url_for("login"))

        except Exception:

            db.session.rollback()

            app.logger.exception(
                "Password reset database update failed"
            )

            flash(
                "Could not update your password. Please try again.",
                "error"
            )

    return render_template_string(RESET_PASSWORD_HTML)


DELETE_ACCOUNT_OTP_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Verify Account Deletion | Brightline</title>
    <style>
        body {
            margin: 0;
            min-height: 100vh;
            display: grid;
            place-items: center;
            padding: 20px;
            background: #f4f7fb;
            font-family: Arial, sans-serif;
        }
        .card {
            width: 100%;
            max-width: 420px;
            box-sizing: border-box;
            padding: 30px;
            background: white;
            border-radius: 14px;
            box-shadow: 0 8px 30px rgba(0,0,0,.08);
        }
        input, button {
            box-sizing: border-box;
            width: 100%;
            padding: 13px;
            margin-top: 12px;
            border-radius: 8px;
            font-size: 16px;
        }
        input {
            border: 1px solid #cbd5e1;
            text-align: center;
            letter-spacing: 5px;
        }
        button {
            border: 0;
            background: #dc2626;
            color: white;
            cursor: pointer;
        }
        .message { color: #b91c1c; }
    </style>
</head>
<body>
    <div class="card">
        <h2>Verify Account Deletion</h2>
        <p>Enter the 6-digit OTP sent to your registered Gmail.</p>

        {% with messages = get_flashed_messages(with_categories=true) %}
            {% for category, message in messages %}
                <p class="message">{{ message }}</p>
            {% endfor %}
        {% endwith %}

        <form method="POST">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">

            <input type="text"
                   name="otp"
                   inputmode="numeric"
                   pattern="[0-9]{6}"
                   minlength="6"
                   maxlength="6"
                   placeholder="000000"
                   autocomplete="one-time-code"
                   required>

            <button type="submit">Verify OTP</button>
        </form>
    </div>
</body>
</html>
"""


DELETE_ACCOUNT_CONFIRM_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Confirm Account Deletion | Brightline</title>
    <style>
        body {
            margin: 0;
            min-height: 100vh;
            display: grid;
            place-items: center;
            padding: 20px;
            background: #f4f7fb;
            font-family: Arial, sans-serif;
        }
        .card {
            width: 100%;
            max-width: 440px;
            box-sizing: border-box;
            padding: 30px;
            background: white;
            border-radius: 14px;
            box-shadow: 0 8px 30px rgba(0,0,0,.08);
        }
        h2 { color: #b91c1c; }
        p { color: #475569; line-height: 1.6; }
        input, button {
            width: 100%;
            box-sizing: border-box;
            padding: 13px;
            margin-top: 12px;
            border-radius: 8px;
        }
        input { border: 1px solid #cbd5e1; }
        button {
            border: 0;
            background: #dc2626;
            color: white;
            font-weight: bold;
            cursor: pointer;
        }
        .message { color: #b91c1c; }
    </style>
</head>
<body>
    <div class="card">
        <h2>Final Confirmation</h2>

        <p>
            Your email has been verified.
            Confirming will anonymize your personal profile
            and revoke your Brightline login access.
            Existing project and payment history will be preserved.
        </p>

        {% with messages = get_flashed_messages(with_categories=true) %}
            {% for category, message in messages %}
                <p class="message">{{ message }}</p>
            {% endfor %}
        {% endwith %}

        <form method="POST">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">

            <label for="confirmation">
                Type DELETE to confirm:
            </label>

            <input type="text"
                   id="confirmation"
                   name="confirmation"
                   placeholder="DELETE"
                   required>

            <button type="submit">
                Permanently Delete My Account
            </button>
        </form>
    </div>
</body>
</html>
"""

# =========================================================
# FORGOT PASSWORD - INLINE HTML
# No separate HTML files required
# =========================================================

FORGOT_PASSWORD_HTML ="""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Forgot Password | Brightline</title>
    <style>
        * { box-sizing: border-box; }
        body {
            margin: 0;
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 20px;
            font-family: Arial, sans-serif;
            background: #f4f7fb;
        }
        .card {
            width: 100%;
            max-width: 420px;
            background: white;
            padding: 30px;
            border-radius: 14px;
            box-shadow: 0 8px 30px rgba(0,0,0,.08);
        }
        h2 { margin-top: 0; color: #172554; }
        p { color: #64748b; line-height: 1.5; }
        input {
            width: 100%;
            padding: 13px;
            margin: 10px 0 16px;
            border: 1px solid #cbd5e1;
            border-radius: 8px;
            font-size: 15px;
        }
        button {
            width: 100%;
            padding: 13px;
            border: 0;
            border-radius: 8px;
            background: #2563eb;
            color: white;
            font-size: 16px;
            cursor: pointer;
        }
        .message { margin-bottom: 12px; color: #b91c1c; }
        a { display: inline-block; margin-top: 18px; color: #2563eb; }
    </style>
</head>
<body>
    <div class="card">
        <h2>Forgot Password?</h2>
        <p>Enter your registered Gmail address. If an account exists, we will send a password reset OTP.</p>

        {% with messages = get_flashed_messages(with_categories=true) %}
            {% for category, message in messages %}
                <div class="message">{{ message }}</div>
            {% endfor %}
        {% endwith %}

        <form method="POST">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">

            <label>Registered Gmail</label>
            <input
                type="email"
                name="email"
                placeholder="example@gmail.com"
                maxlength="150"
                required
            >

            <button type="submit">Send Reset OTP</button>
        </form>

        <a href="{{ url_for('login') }}">Back to Login</a>
    </div>
</body>
</html>

"""

# =========================================================
# VERIFY RESET OTP - INLINE HTML
# =========================================================

VERIFY_RESET_OTP_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Verify Reset OTP | Brightline</title>
    <style>
        * { box-sizing: border-box; }
        body {
            margin: 0;
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 20px;
            font-family: Arial, sans-serif;
            background: #f4f7fb;
        }
        .card {
            width: 100%;
            max-width: 420px;
            background: white;
            padding: 30px;
            border-radius: 14px;
            box-shadow: 0 8px 30px rgba(0,0,0,.08);
        }
        h2 { color: #172554; margin-top: 0; }
        p { color: #64748b; line-height: 1.5; }
        input {
            width: 100%;
            padding: 13px;
            margin: 10px 0 16px;
            border: 1px solid #cbd5e1;
            border-radius: 8px;
            font-size: 18px;
            letter-spacing: 5px;
            text-align: center;
        }
        button {
            width: 100%;
            padding: 13px;
            border: 0;
            border-radius: 8px;
            background: #2563eb;
            color: white;
            font-size: 16px;
            cursor: pointer;
        }
        .message { margin-bottom: 12px; color: #b91c1c; }
        a { display: inline-block; margin-top: 18px; color: #2563eb; }
    </style>
</head>
<body>
    <div class="card">
        <h2>Verify OTP</h2>
        <p>Enter the 6-digit password reset OTP sent to your registered Gmail.</p>

        {% with messages = get_flashed_messages(with_categories=true) %}
            {% for category, message in messages %}
                <div class="message">{{ message }}</div>
            {% endfor %}
        {% endwith %}

        <form method="POST">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">

            <label>6-digit OTP</label>
            <input
                type="text"
                name="otp"
                inputmode="numeric"
                pattern="[0-9]{6}"
                minlength="6"
                maxlength="6"
                placeholder="000000"
                required
            >

            <button type="submit">Verify OTP</button>
        </form>

        <a href="{{ url_for('forgot_password') }}">Request another OTP</a>
    </div>
</body>
</html>
"""


# =========================================================
# RESET PASSWORD - INLINE HTML
# =========================================================

RESET_PASSWORD_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Reset Password | Brightline</title>
    <style>
        * { box-sizing: border-box; }
        body {
            margin: 0;
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 20px;
            font-family: Arial, sans-serif;
            background: #f4f7fb;
        }
        .card {
            width: 100%;
            max-width: 420px;
            background: white;
            padding: 30px;
            border-radius: 14px;
            box-shadow: 0 8px 30px rgba(0,0,0,.08);
        }
        h2 { color: #172554; margin-top: 0; }
        p { color: #64748b; line-height: 1.5; }
        input {
            width: 100%;
            padding: 13px;
            margin: 10px 0 16px;
            border: 1px solid #cbd5e1;
            border-radius: 8px;
            font-size: 15px;
        }
        button {
            width: 100%;
            padding: 13px;
            border: 0;
            border-radius: 8px;
            background: #2563eb;
            color: white;
            font-size: 16px;
            cursor: pointer;
        }
        .message { margin-bottom: 12px; color: #b91c1c; }
    </style>
</head>
<body>
    <div class="card">
        <h2>Create New Password</h2>
        <p>Choose a strong password with at least 8 characters.</p>

        {% with messages = get_flashed_messages(with_categories=true) %}
            {% for category, message in messages %}
                <div class="message">{{ message }}</div>
            {% endfor %}
        {% endwith %}

        <form method="POST">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">

            <label>New Password</label>
            <input
                type="password"
                name="password"
                minlength="8"
                maxlength="128"
                autocomplete="new-password"
                required
            >

            <label>Confirm New Password</label>
            <input
                type="password"
                name="confirm_password"
                minlength="8"
                maxlength="128"
                autocomplete="new-password"
                required
            >

            <button type="submit">Update Password</button>
        </form>
    </div>
</body>
</html>
"""

# =========================================================
# STUDENT REGISTRATION - GMAIL VERIFIED
# =========================================================

@app.route("/register", methods=["GET", "POST"])
def register():

    if current_user.is_authenticated:
        return redirect(url_for("profile"))

    form = RegistrationForm()

    if form.validate_on_submit():

        email = form.email.data.strip().lower()

        verified_email = session.get(
            "verified_registration_email"
        )

        verified_at = session.get(
            "verified_registration_at"
        )

        now = current_time()

        verification_valid = (
            isinstance(verified_at, (int, float))
            and now - verified_at <= REGISTRATION_VERIFICATION_EXPIRY
        )

        if (
            not verified_email
            or verified_email != email
            or not verification_valid
        ):

            clear_registration_verification()

            flash(
                "Please verify your Gmail address again before registration.",
                "error"
            )

            return render_template(
                "register.html",
                form=form
            )

        existing_student = db.session.execute(
            db.select(Student).filter_by(email=email)
        ).scalar_one_or_none()

        if existing_student:

            clear_registration_otp()
            clear_registration_verification()

            flash(
                "An account with this email already exists.",
                "error"
            )

            return render_template(
                "register.html",
                form=form
            )

        phone = form.phone.data.strip()

        student = Student(
            name=form.name.data.strip(),
            email=email,
            phone=phone,
            college=form.college.data.strip(),
            course=form.course.data.strip(),
            password_hash=generate_password_hash(
                form.password.data
            ),
        )

        try:

            db.session.add(student)
            db.session.commit()

            clear_registration_otp()
            clear_registration_verification()

            flash(
                "Registration successful! Your Gmail is verified. Please log in.",
                "success"
            )

            return redirect(url_for("login"))

        except Exception:

            db.session.rollback()

            app.logger.exception("Student registration failed")

            flash(
                "Registration failed. Please try again.",
                "error"
            )

    return render_template(
        "register.html",
        form=form
    )


# =========================================================
# SEND REGISTRATION OTP
# =========================================================

@app.route("/register/send-otp", methods=["POST"])
def send_registration_otp_route():

    if current_user.is_authenticated:

        return jsonify({
            "success": False,
            "message": "You are already logged in."
        }), 403

    email = request.form.get(
        "email", ""
    ).strip().lower()

    if not is_valid_gmail(email):

        return jsonify({
            "success": False,
            "message": "Enter a valid Gmail address ending in @gmail.com."
        }), 400

    existing_student = db.session.execute(
        db.select(Student).filter_by(email=email)
    ).scalar_one_or_none()

    if existing_student:

        clear_registration_otp()
        clear_registration_verification()

        return jsonify({
            "success": False,
            "message": "An account with this email already exists."
        }), 409

    now = current_time()

    if session.get("registration_otp_email") == email:

        last_sent = session.get(
            "registration_otp_last_sent", 0
        )

        if (
            isinstance(last_sent, (int, float))
            and now - last_sent < OTP_RESEND_SECONDS
        ):

            remaining = int(
                OTP_RESEND_SECONDS - (now - last_sent)
            ) + 1

            return jsonify({
                "success": False,
                "message": (
                    f"Please wait {remaining} seconds before requesting another OTP."
                )
            }), 429

    otp = f"{secrets.randbelow(1000000):06d}"

    try:

        send_registration_otp(email, otp)

    except Exception:

        app.logger.exception("Gmail OTP delivery failed")

        return jsonify({
            "success": False,
            "message": (
                "Unable to send OTP. Please check Gmail SMTP settings "
                "and try again."
            )
        }), 500

    # Save OTP details only after the email has been sent successfully.
    clear_registration_otp()
    clear_registration_verification()

    session["registration_otp_hash"] = hash_otp(otp)
    session["registration_otp_email"] = email
    session["registration_otp_created"] = now
    session["registration_otp_last_sent"] = now
    session["registration_otp_attempts"] = 0

    return jsonify({
        "success": True,
        "message": (
            "OTP sent successfully. Check your Gmail Inbox and Spam folder."
        )
    }), 200


# =========================================================
# VERIFY REGISTRATION OTP
# =========================================================

@app.route("/register/verify-otp", methods=["POST"])
def verify_registration_otp():

    if current_user.is_authenticated:

        return jsonify({
            "success": False,
            "message": "You are already logged in."
        }), 403

    email = request.form.get(
        "email", ""
    ).strip().lower()

    otp = request.form.get(
        "otp", ""
    ).strip()

    if not is_valid_gmail(email):

        return jsonify({
            "success": False,
            "message": "Enter a valid Gmail address."
        }), 400

    otp_hash = session.get("registration_otp_hash")
    otp_email = session.get("registration_otp_email")
    created_at = session.get("registration_otp_created")

    attempts = session.get(
        "registration_otp_attempts", 0
    )

    if (
        not otp_hash
        or not otp_email
        or email != otp_email
    ):

        return jsonify({
            "success": False,
            "message": "Please request a new OTP for this email."
        }), 400

    if not isinstance(created_at, (int, float)):

        clear_registration_otp()

        return jsonify({
            "success": False,
            "message": "OTP expired. Please request a new OTP."
        }), 400

    if current_time() - created_at > OTP_EXPIRY_SECONDS:

        clear_registration_otp()

        return jsonify({
            "success": False,
            "message": "OTP expired. Please request a new OTP."
        }), 400

    if not isinstance(attempts, int) or attempts >= OTP_MAX_ATTEMPTS:

        clear_registration_otp()

        return jsonify({
            "success": False,
            "message": "Too many attempts. Please request a new OTP."
        }), 429

    if not re.fullmatch(r"\d{6}", otp):

        session["registration_otp_attempts"] = attempts + 1

        return jsonify({
            "success": False,
            "message": "Enter a valid 6-digit OTP."
        }), 400

    if not hmac.compare_digest(
        hash_otp(otp),
        otp_hash
    ):

        session["registration_otp_attempts"] = attempts + 1

        return jsonify({
            "success": False,
            "message": "Incorrect OTP. Please try again."
        }), 400

    existing_student = db.session.execute(
        db.select(Student).filter_by(email=email)
    ).scalar_one_or_none()

    if existing_student:

        clear_registration_otp()
        clear_registration_verification()

        return jsonify({
            "success": False,
            "message": "This email is already registered."
        }), 409

    # Set verification details BEFORE clearing OTP.
    session["verified_registration_email"] = email
    session["verified_registration_at"] = current_time()

    # This function deliberately preserves verified email and timestamp.
    clear_registration_otp()

    return jsonify({
        "success": True,
        "message": "Gmail verified successfully."
    }), 200


# =========================================================
# STUDENT LOGIN
# =========================================================

@app.route("/login", methods=["GET", "POST"])
def login():

    if current_user.is_authenticated:
        return redirect(url_for("profile"))

    form = LoginForm()

    if form.validate_on_submit():

        email = form.email.data.strip().lower()

        student = db.session.execute(
            db.select(Student).filter_by(email=email)
        ).scalar_one_or_none()

        if student and check_password_hash(
            student.password_hash,
            form.password.data
        ):

            login_user(student)

            session["_auth_password_hash"] = student.password_hash

            flash(
                "Login successful!",
                "success"
            )

            return redirect(url_for("home"))

        flash(
            "Invalid email or password.",
            "error"
        )

    return render_template(
        "login.html",
        form=form
    )


# =========================================================
# STUDENT CART
# =========================================================

@app.route("/cart")
@login_required
def cart():

    cart_items = db.session.execute(
        db.select(
            ProjectRequest,
            Project
        )
        .join(
            Project,
            ProjectRequest.project_id == Project.id
        )
        .filter(
            ProjectRequest.student_id == current_user.id,
            ProjectRequest.status == "Cart",
        )
        .order_by(ProjectRequest.id.desc())
    ).all()

    return render_template(
        "cart.html",
        cart_items=cart_items
    )


# =========================================================
# ADD TO CART
# =========================================================

@app.route("/cart/add/<int:project_id>", methods=["POST"])
@login_required
def add_to_cart(project_id):

    project = db.session.get(Project, project_id)

    if not project or not project.is_active:

        flash(
            "This project is not available.",
            "error"
        )

        return redirect(url_for("home"))

    existing_item = db.session.execute(
        db.select(ProjectRequest).filter_by(
            student_id=current_user.id,
            project_id=project_id,
            status="Cart",
        )
    ).scalar_one_or_none()

    if existing_item:

        flash(
            "This project is already in your cart.",
            "info"
        )

    else:

        cart_item = ProjectRequest(
            student_id=current_user.id,
            project_id=project_id,
            status="Cart",
        )

        db.session.add(cart_item)
        db.session.commit()

        flash(
            "Project added to your cart successfully!",
            "success"
        )

    return redirect(url_for("cart"))


# =========================================================
# DELETE PROJECT REQUEST
# =========================================================

@app.route(
    "/my-requests/delete/<int:request_id>",
    methods=["POST"]
)
@login_required
def delete_project_request(request_id):

    project_request = ProjectRequest.query.filter_by(
        id=request_id,
        student_id=current_user.id
    ).first_or_404()

    if (
        project_request.payment_reference
        or project_request.payment_verified
    ):

        flash(
            "You cannot cancel this request after submitting payment details.",
            "error"
        )

        return redirect(url_for("my_requests"))

    if project_request.status not in ["Pending", "Rejected"]:

        flash(
            "This project request cannot be cancelled.",
            "error"
        )

        return redirect(url_for("my_requests"))

    db.session.delete(project_request)
    db.session.commit()

    flash(
        "Project request cancelled successfully.",
        "success"
    )

    return redirect(url_for("my_requests"))


# =========================================================
# REMOVE FROM CART
# =========================================================

@app.route(
    "/cart/remove/<int:request_id>",
    methods=["POST"]
)
@login_required
def remove_from_cart(request_id):

    cart_item = db.session.get(ProjectRequest, request_id)

    if (
        cart_item is None
        or cart_item.student_id != current_user.id
        or cart_item.status != "Cart"
    ):

        flash(
            "Cart item not found.",
            "error"
        )

        return redirect(url_for("cart"))

    db.session.delete(cart_item)
    db.session.commit()

    flash(
        "Project removed from cart.",
        "success"
    )

    return redirect(url_for("cart"))


# =========================================================
# CONFIRM CART
# =========================================================

@app.route("/cart/confirm", methods=["POST"])
@login_required
def confirm_cart():

    cart_items = db.session.execute(
        db.select(ProjectRequest).filter_by(
            student_id=current_user.id,
            status="Cart",
        )
    ).scalars().all()

    if not cart_items:

        flash(
            "Your cart is empty.",
            "error"
        )

        return redirect(url_for("cart"))

    try:

        for item in cart_items:

            project = db.session.get(Project, item.project_id)

            if project is None or not project.is_active:

                flash(
                    "One or more projects are no longer available. "
                    "Please review your cart.",
                    "error"
                )

                return redirect(url_for("cart"))

        for item in cart_items:
            item.status = "Pending"

        db.session.commit()

        flash(
            "Your project request has been submitted successfully!",
            "success"
        )

        return redirect(url_for("my_requests"))

    except Exception:

        db.session.rollback()

        app.logger.exception("Project request submission failed")

        flash(
            "Could not submit your request. Please try again.",
            "error"
        )

        return redirect(url_for("cart"))


# =========================================================
# MY REQUESTS
# =========================================================

@app.route("/my-requests")
@login_required
def my_requests():

    requests_list = db.session.execute(
        db.select(
            ProjectRequest,
            Project
        )
        .join(
            Project,
            ProjectRequest.project_id == Project.id
        )
        .filter(
            ProjectRequest.student_id == current_user.id,
            ProjectRequest.status != "Cart",
        )
        .order_by(ProjectRequest.id.desc())
    ).all()

    return render_template(
        "my_requests.html",
        requests_list=requests_list
    )


# =========================================================
# PAYMENT
# =========================================================

@app.route(
    "/payment/<int:request_id>",
    methods=["GET", "POST"]
)
@login_required
def payment(request_id):

    project_request = db.session.get(
        ProjectRequest,
        request_id
    )

    if (
        project_request is None
        or project_request.student_id != current_user.id
        or project_request.status == "Cart"
    ):

        flash(
            "Project request not found.",
            "error"
        )

        return redirect(url_for("my_requests"))

    project = db.session.get(
        Project,
        project_request.project_id
    )

    if project is None:

        flash(
            "Project not found.",
            "error"
        )

        return redirect(url_for("my_requests"))

    if project_request.payment_verified:

        flash(
            "Payment for this request is already verified.",
            "info"
        )

        return redirect(url_for("my_requests"))

    if request.method == "POST":

        reference = request.form.get(
            "payment_reference",
            ""
        ).strip()

        if not re.fullmatch(
            r"[A-Za-z0-9]{12,22}",
            reference
        ):

            flash(
                "Please enter a valid UPI Transaction ID / UTR reference.",
                "error"
            )

            return render_template(
                "payment.html",
                project_request=project_request,
                project=project
            )

        project_request.payment_reference = reference
        project_request.status = "Verification Pending"

        try:

            db.session.commit()

            flash(
                "Demo reference submitted. Awaiting admin review.",
                "success"
            )

            return redirect(url_for("my_requests"))

        except Exception:

            db.session.rollback()

            app.logger.exception("Demo payment submission failed")

            flash(
                "Could not submit the demo reference.",
                "error"
            )

    return render_template(
        "payment.html",
        project_request=project_request,
        project=project
    )


# =========================================================
# STUDENT PROFILE
# =========================================================

@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        phone = request.form.get("phone", "").strip()
        college = request.form.get("college", "").strip()
        course = request.form.get("course", "").strip()

        if not name or not phone or not college or not course:

            flash(
                "Please fill in all required fields.",
                "error"
            )

            return render_template(
                "profile.html",
                student=current_user
            )

        if len(name) < 2 or len(name) > 100:

            flash(
                "Name must be between 2 and 100 characters.",
                "error"
            )

            return render_template(
                "profile.html",
                student=current_user
            )

        if len(phone) < 10 or len(phone) > 20:

            flash(
                "Phone number must be between 10 and 20 characters.",
                "error"
            )

            return render_template(
                "profile.html",
                student=current_user
            )

        if len(college) > 150 or len(course) > 100:

            flash(
                "College or course details are too long.",
                "error"
            )

            return render_template(
                "profile.html",
                student=current_user
            )

        current_user.name = name
        current_user.phone = phone
        current_user.college = college
        current_user.course = course

        try:

            db.session.commit()

            flash(
                "Your profile has been updated successfully!",
                "success"
            )

            return redirect(url_for("profile"))

        except Exception:

            db.session.rollback()

            app.logger.exception("Profile update failed")

            flash(
                "Could not update your profile. Please try again.",
                "error"
            )

    return render_template(
        "profile.html",
        student=current_user
    )


# =========================================================
# DELETE STUDENT ACCOUNT
# =========================================================

 
# =========================================================
# REQUEST ACCOUNT DELETION OTP
# =========================================================

@app.route("/delete-account", methods=["POST"])
@login_required
def delete_account():

    student = db.session.get(Student, current_user.id)

    if student is None:
        logout_user()
        session.clear()
        return redirect(url_for("home"))

    now = current_time()

    # Prevent repeated OTP requests.
    last_sent = session.get("delete_account_last_sent")

    if (
        isinstance(last_sent, (int, float))
        and now - last_sent < 60
    ):
        flash(
            "Please wait before requesting another OTP.",
            "error"
        )
        return redirect(url_for("profile"))

    otp = f"{secrets.randbelow(1000000):06d}"

    try:
        send_account_deletion_otp(student.email, otp)

        clear_account_deletion_session()

        session["delete_account_otp_hash"] = hash_otp(otp)
        session["delete_account_email"] = student.email
        session["delete_account_student_id"] = student.id
        session["delete_account_created"] = now
        session["delete_account_last_sent"] = now
        session["delete_account_attempts"] = 0

        flash(
            "Account deletion OTP sent to your registered Gmail.",
            "success"
        )

        return redirect(url_for("verify_delete_account"))

    except Exception:
        app.logger.exception("Account deletion OTP delivery failed")

        flash(
            "Unable to send the OTP. Please try again later.",
            "error"
        )

        return redirect(url_for("profile"))


# =========================================================
# VERIFY ACCOUNT DELETION OTP
# =========================================================

@app.route("/delete-account/verify", methods=["GET", "POST"])
@login_required
def verify_delete_account():

    otp_hash = session.get("delete_account_otp_hash")
    email = session.get("delete_account_email")
    student_id = session.get("delete_account_student_id")
    created_at = session.get("delete_account_created")

    if (
        not otp_hash
        or not email
        or student_id != current_user.id
        or not isinstance(created_at, (int, float))
    ):
        clear_account_deletion_session()

        flash(
            "Please request a new account deletion OTP.",
            "error"
        )
        return redirect(url_for("profile"))

    if current_time() - created_at > 300:
        clear_account_deletion_session()

        flash(
            "OTP expired. Please request a new one.",
            "error"
        )
        return redirect(url_for("profile"))

    if request.method == "POST":

        otp = request.form.get("otp", "").strip()
        attempts = session.get("delete_account_attempts", 0)

        if not isinstance(attempts, int) or attempts >= 5:
            clear_account_deletion_session()

            flash(
                "Too many incorrect attempts. Please start again.",
                "error"
            )
            return redirect(url_for("profile"))

        if (
            not re.fullmatch(r"\d{6}", otp)
            or not hmac.compare_digest(hash_otp(otp), otp_hash)
        ):
            session["delete_account_attempts"] = attempts + 1

            flash(
                "Incorrect OTP. Please try again.",
                "error"
            )
            return redirect(url_for("verify_delete_account"))

        student = db.session.get(Student, current_user.id)

        if (
            student is None
            or student.email != email
            or student.id != student_id
        ):
            clear_account_deletion_session()

            flash(
                "Account verification failed.",
                "error"
            )
            return redirect(url_for("home"))

        # OTP verified. Continue to final confirmation.
        clear_account_deletion_session()

        session["delete_account_verified_id"] = student.id
        session["delete_account_verified_at"] = current_time()

        return redirect(url_for("confirm_delete_account"))

    return render_template_string(DELETE_ACCOUNT_OTP_HTML)


# =========================================================
# FINAL ACCOUNT DELETION CONFIRMATION
# =========================================================

@app.route("/delete-account/confirm", methods=["GET", "POST"])
@login_required
def confirm_delete_account():

    student_id = session.get("delete_account_verified_id")
    verified_at = session.get("delete_account_verified_at")

    if (
        student_id != current_user.id
        or not isinstance(verified_at, (int, float))
        or current_time() - verified_at > 300
    ):
        session.pop("delete_account_verified_id", None)
        session.pop("delete_account_verified_at", None)

        flash(
            "Verification expired. Please request a new OTP.",
            "error"
        )
        return redirect(url_for("profile"))

    if request.method == "POST":

        if request.form.get("confirmation") != "DELETE":
            flash(
                "Please confirm account deletion.",
                "error"
            )
            return redirect(url_for("confirm_delete_account"))

        student = db.session.get(Student, current_user.id)

        if student is None:
            logout_user()
            session.clear()
            return redirect(url_for("home"))

        try:
            # Preserve project and payment history.
            # Remove/anonymize personal account information.
            student_id = student.id

            student.name = "Deleted User"
            student.email = f"deleted-{student_id}@deleted.invalid"
            student.phone = ""
            student.college = ""
            student.course = ""

            student.password_hash = generate_password_hash(
                secrets.token_urlsafe(48)
            )

            db.session.commit()

            logout_user()
            session.clear()

            flash(
                "Your Brightline account has been deleted successfully.",
                "success"
            )

            return redirect(url_for("home"))

        except Exception:
            db.session.rollback()

            app.logger.exception("Account deletion failed")

            flash(
                "Account deletion failed. Please try again.",
                "error"
            )

            return redirect(url_for("profile"))

    return render_template_string(DELETE_ACCOUNT_CONFIRM_HTML)

# =========================================================
# STUDENT LOGOUT
# =========================================================

@app.route("/logout", methods=["POST"])
@login_required
def logout():

    logout_user()

    flash(
        "You have been logged out.",
        "success"
    )

    return redirect(url_for("home"))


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
