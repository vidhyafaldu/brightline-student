import os
import re
import zipfile
import uuid
from pathlib import Path
from werkzeug.utils import secure_filename
from pathlib import Path
from werkzeug.utils import secure_filename
from flask import send_from_directory, abort
from decimal import Decimal, InvalidOperation
from functools import wraps
from urllib.parse import quote_plus

 
from datetime import datetime
 
from dotenv import load_dotenv
from flask import (
    Flask, render_template, request, redirect, url_for, flash, session
)
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, UserMixin, login_user, logout_user,
    login_required, current_user
)
from flask_wtf import FlaskForm, CSRFProtect
from wtforms import StringField, PasswordField, SubmitField
from wtforms.validators import DataRequired, Email, Length
from werkzeug.security import generate_password_hash, check_password_hash

load_dotenv()

app = Flask(__name__)
UPLOAD_FOLDER = Path(app.root_path) / "uploads" / "projects"
UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)

# Project cover images are stored separately from downloadable project ZIP files.
PROJECT_IMAGE_FOLDER = Path(app.root_path) / "static" / "uploads" / "project_covers"
PROJECT_IMAGE_FOLDER.mkdir(parents=True, exist_ok=True)
ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

def save_project_cover(uploaded_file):
    """Validate and save a project cover image; return its generated filename."""
    if not uploaded_file or not uploaded_file.filename:
        return None

    original_name = secure_filename(uploaded_file.filename)
    if not original_name or "." not in original_name:
        raise ValueError("Please choose a valid image file.")

    extension = original_name.rsplit(".", 1)[1].lower()
    if extension not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError("Only PNG, JPG, JPEG and WEBP images are allowed.")

    header = uploaded_file.stream.read(12)
    uploaded_file.stream.seek(0)
    valid = (
        (extension in {"jpg", "jpeg"} and header.startswith(b"\xff\xd8\xff"))
        or (extension == "png" and header.startswith(b"\x89PNG\r\n\x1a\n"))
        or (extension == "webp" and len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP")
    )
    if not valid:
        raise ValueError("The uploaded file does not match its image extension.")

    filename = f"{uuid.uuid4().hex}.{extension}"
    uploaded_file.save(PROJECT_IMAGE_FOLDER / filename)
    return filename

def delete_project_cover(filename):
    """Delete only a generated filename inside the cover-image directory."""
    if not filename or secure_filename(filename) != filename:
        return
    image_path = PROJECT_IMAGE_FOLDER / filename
    if image_path.is_file():
        image_path.unlink()

app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024  # 100 MB
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")
if not app.config["SECRET_KEY"]:
    raise RuntimeError("Set SECRET_KEY in your .env file.")

db_user = quote_plus(os.getenv("DB_USER", ""))
db_password = quote_plus(os.getenv("DB_PASSWORD", ""))
db_host = os.getenv("DB_HOST", "")
db_port = os.getenv("DB_PORT", "")
db_name = os.getenv("DB_NAME", "")

ca_cert = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "ca.pem"
)

app.config["SQLALCHEMY_DATABASE_URI"] = (
    f"mysql+pymysql://{db_user}:{db_password}"
    f"@{db_host}:{db_port}/{db_name}?charset=utf8mb4"
)

app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
    "connect_args": {
        "ssl": {
            "ca": ca_cert
        }
    },
    "pool_pre_ping": True
}

app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
csrf = CSRFProtect(app)
db = SQLAlchemy(app)

login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.init_app(app)


class Student(UserMixin, db.Model):
    __tablename__ = "student"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    college = db.Column(db.String(150), nullable=False)
    course = db.Column(db.String(100), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)


class Project(db.Model):
    __tablename__ = "project"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    category = db.Column(
        db.String(100), nullable=False, default="Web Development"
    )
    description = db.Column(db.Text, nullable=False)
    price = db.Column(db.Numeric(10, 2), nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    cover_image = db.Column(db.String(255), nullable=True)


class Admin(UserMixin, db.Model):
    __tablename__ = "admin"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)


class ProjectRequest(db.Model):
    __tablename__ = "project_request"

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("student.id"), nullable=False
    )
    project_id = db.Column(
        db.Integer, db.ForeignKey("project.id"), nullable=False
    )
    status = db.Column(db.String(30), default="Pending", nullable=False)
    payment_reference = db.Column(db.String(120))
    payment_verified = db.Column(db.Boolean, default=False, nullable=False)
    delivery_link = db.Column(db.String(1000), nullable=True)
    delivery_filename = db.Column(db.String(255), nullable=True)

    # Delivery lock timestamp
    delivered_at = db.Column(db.DateTime, nullable=True)
@login_manager.user_loader
def load_user(user_id):
    # Student login is managed by Flask-Login.
    return db.session.get(Student, int(user_id))


def admin_required(view_function):
    @wraps(view_function)
    def wrapped_view(*args, **kwargs):
        admin_id = session.get("admin_id")
        if not admin_id:
            flash("Please log in as admin first.", "error")
            return redirect(url_for("admin_login"))

        admin = db.session.get(Admin, admin_id)
        if admin is None:
            session.pop("admin_id", None)
            session.pop("admin_username", None)
            flash("Please log in again.", "error")
            return redirect(url_for("admin_login"))

        return view_function(*args, **kwargs)

    return wrapped_view


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if session.get("admin_id"):
        admin = db.session.get(Admin, session["admin_id"])
        if admin:
            return redirect(url_for("admin_dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        admin = db.session.execute(
            db.select(Admin).filter_by(username=username)
        ).scalar_one_or_none()

        if admin and check_password_hash(admin.password_hash, password):
            session.clear()
            session["admin_id"] = admin.id
            session["admin_username"] = admin.username
            return redirect(url_for("admin_dashboard"))

        flash("Invalid admin username or password.", "error")

    return render_template("admin_login.html")


@app.route("/admin/projects/add", methods=["GET", "POST"])
@admin_required
def add_project():
    return save_project_form()


@app.route("/admin/projects/<int:project_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_project(project_id):
    project = db.get_or_404(Project, project_id)
    return save_project_form(project)


def save_project_form(project=None):
    is_edit = project is not None
    allowed_categories = {
        "Web Development", "Python", "Java", "Cloud Computing",
        "Cybersecurity", "Data Science", "Android Development", "Other",
    }

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        category = request.form.get("category", "").strip()
        description = request.form.get("description", "").strip()
        price_text = request.form.get("price", "").strip()
        is_active = request.form.get("is_active") == "on"

        if not title or len(title) > 150 or not description or category not in allowed_categories:
            flash("Please enter a title, description and valid category.", "error")
            return render_template("add_project.html", project=project)

        try:
            price = Decimal(price_text)
            if not price.is_finite() or price < 0 or price > Decimal("99999999.99"):
                raise InvalidOperation
            price = price.quantize(Decimal("0.01"))
        except (InvalidOperation, ValueError):
            flash("Please enter a valid project price.", "error")
            return render_template("add_project.html", project=project)

        new_cover = None
        uploaded_image = request.files.get("cover_image")
        try:
            if uploaded_image and uploaded_image.filename:
                new_cover = save_project_cover(uploaded_image)
        except ValueError as error:
            flash(str(error), "error")
            return render_template("add_project.html", project=project)

        old_cover = project.cover_image if is_edit and new_cover else None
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
                title=title, category=category, description=description,
                price=price, is_active=is_active, cover_image=new_cover,
            )
            db.session.add(project)

        try:
            db.session.commit()
            if old_cover:
                delete_project_cover(old_cover)
            flash("Project updated successfully." if is_edit else "Project added successfully.", "success")
            return redirect(url_for("admin_dashboard"))
        except Exception:
            db.session.rollback()
            if new_cover:
                delete_project_cover(new_cover)
            app.logger.exception("Could not save project")
            flash("Project could not be saved. Please try again.", "error")

    return render_template("add_project.html", project=project)


@app.route("/admin/projects/<int:project_id>/delete", methods=["POST"])
@admin_required
def delete_project(project_id):
    project = db.get_or_404(Project, project_id)
    has_requests = db.session.execute(
        db.select(ProjectRequest.id).filter_by(project_id=project_id).limit(1)
    ).first()
    if has_requests:
        flash("This project has student requests and cannot be deleted. Mark it inactive instead.", "error")
        return redirect(url_for("admin_dashboard"))

    old_cover = project.cover_image
    try:
        db.session.delete(project)
        db.session.commit()
        if old_cover:
            delete_project_cover(old_cover)
        flash("Project deleted successfully.", "success")
    except Exception:
        db.session.rollback()
        app.logger.exception("Could not delete project")
        flash("Project could not be deleted. Please try again.", "error")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/dashboard")
@admin_required
def admin_dashboard():
    projects = db.session.execute(
        db.select(Project).order_by(Project.id.desc())
    ).scalars().all()

    # Show all registered students; newest registrations appear first by ID.
    students = db.session.execute(
        db.select(Student).order_by(Student.id.desc())
    ).scalars().all()

    return render_template(
        "admin_dashboard.html",
        projects=projects,
        students=students,
        total_students=len(students),
        admin_username=session.get("admin_username"),
    )
@app.route("/my-requests/<int:request_id>/download")
@login_required
def download_project_file(request_id):
    project_request = db.session.get(ProjectRequest, request_id)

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
 
@app.route("/admin/requests")
@admin_required
def admin_requests():
    requests_list = db.session.execute(
        db.select(ProjectRequest, Student, Project)
        .join(Student, ProjectRequest.student_id == Student.id)
        .join(Project, ProjectRequest.project_id == Project.id)
        .filter(ProjectRequest.status != "Cart")
        .order_by(ProjectRequest.id.desc())
    ).all()

    return render_template(
        "admin_requests.html",
        requests_list=requests_list,
    )
@app.route(
    "/admin/requests/<int:request_id>/upload",
    methods=["POST"],
)
@admin_required
def upload_project_file(request_id):
    project_request = db.session.get(ProjectRequest, request_id)

    if project_request is None or project_request.status == "Cart":
        flash("Project request not found.", "error")
        return redirect(url_for("admin_requests"))

    if not project_request.payment_verified:
        flash("Verify payment before uploading the project.", "error")
        return redirect(url_for("admin_requests"))

    if project_request.delivered_at is not None:
        flash("This project is already delivered and locked.", "error")
        return redirect(url_for("admin_requests"))

    uploaded_file = request.files.get("delivery_file")

    if not uploaded_file or not uploaded_file.filename:
        flash("Please select a ZIP file.", "error")
        return redirect(url_for("admin_requests"))

    original_name = secure_filename(uploaded_file.filename)

    if not original_name.lower().endswith(".zip"):
        flash("Only ZIP files are allowed.", "error")
        return redirect(url_for("admin_requests"))

    # Save temporarily, then validate that the file is a ZIP archive.
    import tempfile
    import os

    UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)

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
            flash("The selected file is not a valid ZIP archive.", "error")
            return redirect(url_for("admin_requests"))

        saved_name = f"request_{request_id}.zip"
        destination = UPLOAD_FOLDER / saved_name

        # Replace an existing ZIP only after validation.
        os.replace(temp_path, destination)
        temp_path = None

        project_request.delivery_filename = saved_name
        project_request.delivery_link = None
        project_request.status = "Ready for Delivery"

        db.session.commit()
        flash("Project ZIP uploaded successfully.", "success")

    except Exception:
        db.session.rollback()
        app.logger.exception("Project ZIP upload failed")
        flash("Could not upload the project ZIP.", "error")

    finally:
        if temp_path and temp_path.exists():
            temp_path.unlink()

    return redirect(url_for("admin_requests"))
@app.route(
    "/admin/requests/<int:request_id>/delivery",
    methods=["POST"],
)
@admin_required
def update_delivery_link(request_id):
    project_request = db.session.get(ProjectRequest, request_id)

    if project_request is None or project_request.status == "Cart":
        flash("Project request not found.", "error")
        return redirect(url_for("admin_requests"))

    if not project_request.payment_verified:
        flash(
            "Verify the demo payment before providing delivery.",
            "error",
        )
        return redirect(url_for("admin_requests"))

    delivery_link = request.form.get("delivery_link", "").strip()

    if len(delivery_link) > 1000:
        flash("Delivery link is too long.", "error")
        return redirect(url_for("admin_requests"))

    if delivery_link:
        from urllib.parse import urlparse

        parsed = urlparse(delivery_link)

        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
        ):
            flash("Enter a valid HTTP or HTTPS delivery link.", "error")
            return redirect(url_for("admin_requests"))

    project_request.delivery_link = delivery_link or None

    if delivery_link:
        project_request.status = "Ready for Delivery"

    try:
        db.session.commit()
        flash("Delivery details updated successfully.", "success")
    except Exception:
        db.session.rollback()
        app.logger.exception("Delivery update failed")
        flash("Could not update delivery details.", "error")

    return redirect(url_for("admin_requests"))



@app.route(
    "/admin/requests/<int:request_id>/mark-delivered",
    methods=["POST"],
)
@admin_required
def mark_request_delivered(request_id):
    project_request = db.session.get(ProjectRequest, request_id)

    if project_request is None or project_request.status == "Cart":
        flash("Project request not found.", "error")
        return redirect(url_for("admin_requests"))

    # Prevent changes after delivery.
    if project_request.delivered_at is not None:
        flash("This project is already delivered and locked.", "error")
        return redirect(url_for("admin_requests"))

    # Payment must be verified before delivery.
    if not project_request.payment_verified:
        flash("Verify payment before delivering the project.", "error")
        return redirect(url_for("admin_requests"))

    # A ZIP file or delivery link must exist.
    if not project_request.delivery_filename and not project_request.delivery_link:
        flash(
            "Upload a ZIP file or save a delivery link before marking as delivered.",
            "error",
        )
        return redirect(url_for("admin_requests"))

    project_request.status = "Delivered"
    project_request.delivered_at = datetime.utcnow()

    try:
        db.session.commit()
        flash(
            "Project delivered successfully. Request is now locked.",
            "success",
        )
    except Exception:
        db.session.rollback()
        app.logger.exception("Could not mark project as delivered")
        flash("Could not mark the project as delivered.", "error")

    return redirect(url_for("admin_requests"))
@app.route("/admin/requests/<int:request_id>/status", methods=["POST"])
@admin_required
def update_request_status(request_id):
    project_request = db.session.get(ProjectRequest, request_id)

    if project_request is None or project_request.status == "Cart":
        flash("Project request not found.", "error")
        return redirect(url_for("admin_requests"))

    new_status = request.form.get("status", "").strip()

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
        flash("Invalid request status.", "error")
        return redirect(url_for("admin_requests"))

    # Do not allow a request to be marked paid unless payment
    # has actually been verified.
    if new_status in {
        "Confirmed",
        "In Progress",
        "Ready for Delivery",
        "Completed",
    } and not project_request.payment_verified:
        flash(
            "Verify the payment before confirming this request.",
            "error",
        )
        return redirect(url_for("admin_requests"))

    project_request.status = new_status

    try:
        db.session.commit()
        flash("Project request status updated.", "success")
    except Exception:
        db.session.rollback()
        app.logger.exception("Could not update project request status")
        flash("Could not update the status. Please try again.", "error")

    return redirect(url_for("admin_requests"))


@app.route(
    "/admin/requests/<int:request_id>/verify-payment",
    methods=["POST"],
)
@admin_required
def verify_request_payment(request_id):
    project_request = db.session.get(ProjectRequest, request_id)

    if project_request is None or project_request.status == "Cart":
        flash("Project request not found.", "error")
        return redirect(url_for("admin_requests"))

    if not project_request.payment_reference:
        flash(
            "No payment reference has been submitted by the student.",
            "error",
        )
        return redirect(url_for("admin_requests"))

    project_request.payment_verified = True
    project_request.status = "Confirmed"

    try:
        db.session.commit()
        flash("Payment marked as verified and request confirmed.", "success")
    except Exception:
        db.session.rollback()
        app.logger.exception("Payment verification update failed")
        flash("Could not update payment verification.", "error")

    return redirect(url_for("admin_requests"))

@app.route("/admin/logout", methods=["POST"])
@admin_required
def admin_logout():
    session.pop("admin_id", None)
    session.pop("admin_username", None)
    flash("Admin logged out successfully.", "success")
    return redirect(url_for("admin_login"))


class RegistrationForm(FlaskForm):
    name = StringField(
        "Full Name",
        validators=[DataRequired(), Length(min=2, max=100)]
    )
    email = StringField(
        "Email",
        validators=[DataRequired(), Email(), Length(max=150)]
    )
    phone = StringField(
        "Phone Number",
        validators=[DataRequired(), Length(min=10, max=20)]
    )
    college = StringField(
        "College",
        validators=[DataRequired(), Length(max=150)]
    )
    course = StringField(
        "Course",
        validators=[DataRequired(), Length(max=100)]
    )
    password = PasswordField(
        "Password",
        validators=[DataRequired(), Length(min=8, max=128)]
    )
    submit = SubmitField("Register")


class LoginForm(FlaskForm):
    email = StringField(
        "Email",
        validators=[DataRequired(), Email()]
    )
    password = PasswordField(
        "Password", validators=[DataRequired()]
    )
    submit = SubmitField("Login")


@app.route("/")
def home():
    projects = db.session.execute(
        db.select(Project)
        .filter_by(is_active=True)
        .order_by(Project.id.desc())
    ).scalars().all()

    return render_template("index.html", projects=projects)


@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("profile"))

    form = RegistrationForm()

    if form.validate_on_submit():
        email = form.email.data.strip().lower()

        existing_student = db.session.execute(
            db.select(Student).filter_by(email=email)
        ).scalar_one_or_none()

        if existing_student:
            flash("An account with this email already exists.", "error")
            return render_template("register.html", form=form)

        student = Student(
            name=form.name.data.strip(),
            email=email,
            phone=form.phone.data.strip(),
            college=form.college.data.strip(),
            course=form.course.data.strip(),
            password_hash=generate_password_hash(form.password.data),
        )

        try:
            db.session.add(student)
            db.session.commit()
        except Exception:
            db.session.rollback()
            app.logger.exception("Student registration failed")
            flash("Registration failed. Please try again.", "error")
            return render_template("register.html", form=form)

        flash("Registration successful. Please log in.", "success")
        return redirect(url_for("login"))

    return render_template("register.html", form=form)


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
            student.password_hash, form.password.data
        ):
            login_user(student)
            flash("Login successful!", "success")
            return redirect(url_for("home"))

        flash("Invalid email or password.", "error")

    return render_template("login.html", form=form)


@app.route("/cart")
@login_required
def cart():
    cart_items = db.session.execute(
        db.select(ProjectRequest, Project)
        .join(Project, ProjectRequest.project_id == Project.id)
        .filter(
            ProjectRequest.student_id == current_user.id,
            ProjectRequest.status == "Cart",
        )
        .order_by(ProjectRequest.id.desc())
    ).all()

    return render_template("cart.html", cart_items=cart_items)


@app.route("/cart/add/<int:project_id>", methods=["POST"])
@login_required
def add_to_cart(project_id):
    project = db.session.get(Project, project_id)

    if not project or not project.is_active:
        flash("This project is not available.", "error")
        return redirect(url_for("home"))

    existing_item = db.session.execute(
        db.select(ProjectRequest).filter_by(
            student_id=current_user.id,
            project_id=project_id,
            status="Cart",
        )
    ).scalar_one_or_none()

    if existing_item:
        flash("This project is already in your cart.", "info")
    else:
        cart_item = ProjectRequest(
            student_id=current_user.id,
            project_id=project_id,
            status="Cart",
        )
        db.session.add(cart_item)
        db.session.commit()
        flash("Project added to your cart successfully!", "success")

    return redirect(url_for("cart"))

@app.route("/my-requests/delete/<int:request_id>", methods=["POST"])
@login_required
def delete_project_request(request_id):
    project_request = ProjectRequest.query.filter_by(
        id=request_id,
        student_id=current_user.id
    ).first_or_404()

    # Prevent cancellation after payment reference submission
    if project_request.payment_reference or project_request.payment_verified:
        flash(
            "You cannot cancel this request after submitting payment details.",
            "error"
        )
        return redirect(url_for("my_requests"))

    # Only allow cancellation for eligible statuses
    if project_request.status not in ["Pending", "Rejected"]:
        flash(
            "This project request cannot be cancelled.",
            "error"
        )
        return redirect(url_for("my_requests"))

    db.session.delete(project_request)
    db.session.commit()

    flash("Project request cancelled successfully.", "success")
    return redirect(url_for("my_requests"))
@app.route("/cart/remove/<int:request_id>", methods=["POST"])
@login_required
def remove_from_cart(request_id):
    cart_item = db.session.get(ProjectRequest, request_id)

    if (
        cart_item is None
        or cart_item.student_id != current_user.id
        or cart_item.status != "Cart"
    ):
        flash("Cart item not found.", "error")
        return redirect(url_for("cart"))

    db.session.delete(cart_item)
    db.session.commit()

    flash("Project removed from cart.", "success")
    return redirect(url_for("cart"))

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
        flash("Your cart is empty.", "error")
        return redirect(url_for("cart"))

    try:
        for item in cart_items:
            project = db.session.get(Project, item.project_id)

            if project is None or not project.is_active:
                flash(
                    "One or more projects are no longer available. "
                    "Please review your cart.",
                    "error",
                )
                return redirect(url_for("cart"))

        for item in cart_items:
            item.status = "Pending"

        db.session.commit()

        flash(
            "Your project request has been submitted successfully!",
            "success",
        )
        return redirect(url_for("my_requests"))

    except Exception:
        db.session.rollback()
        app.logger.exception("Project request submission failed")
        flash("Could not submit your request. Please try again.", "error")
        return redirect(url_for("cart"))


@app.route("/my-requests")
@login_required
def my_requests():
    requests_list = db.session.execute(
        db.select(ProjectRequest, Project)
        .join(Project, ProjectRequest.project_id == Project.id)
        .filter(
            ProjectRequest.student_id == current_user.id,
            ProjectRequest.status != "Cart",
        )
        .order_by(ProjectRequest.id.desc())
    ).all()

    return render_template(
        "my_requests.html",
        requests_list=requests_list,
    )
@app.route("/payment/<int:request_id>", methods=["GET", "POST"])
@login_required
def payment(request_id):
    project_request = db.session.get(ProjectRequest, request_id)

    # Ensure the request belongs to the logged-in student.
    if (
        project_request is None
        or project_request.student_id != current_user.id
        or project_request.status == "Cart"
    ):
        flash("Project request not found.", "error")
        return redirect(url_for("my_requests"))

    project = db.session.get(Project, project_request.project_id)

    if project is None:
        flash("Project not found.", "error")
        return redirect(url_for("my_requests"))

    if project_request.payment_verified:
         flash("Payment for this request is already verified.", "info")
         return redirect(url_for("my_requests"))

    if request.method == "POST":
        reference = request.form.get("payment_reference", "").strip()

        if not re.fullmatch(r"[A-Za-z0-9]{12,22}", reference):
            flash(
                "Please enter a valid UPI Transaction ID / UTR reference.",
                "error",
            )
            return render_template(
                "payment.html",
                project_request=project_request,
                project=project,
            )

        # This is a demo submission, not a real payment.
        project_request.payment_reference = reference
        project_request.status = "Verification Pending"
        try:
            db.session.commit()
            flash(
                "Demo reference submitted. Awaiting admin review.",
                "success",
            )
            return redirect(url_for("my_requests"))
        except Exception:
            db.session.rollback()
            app.logger.exception("Demo payment submission failed")
            flash("Could not submit the demo reference.", "error")

    return render_template(
        "payment.html",
        project_request=project_request,
        project=project,
    )
@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        phone = request.form.get("phone", "").strip()
        college = request.form.get("college", "").strip()
        course = request.form.get("course", "").strip()

        if not name or not phone or not college or not course:
            flash("Please fill in all required fields.", "error")
            return render_template("profile.html", student=current_user)

        if len(name) < 2 or len(name) > 100:
            flash("Name must be between 2 and 100 characters.", "error")
            return render_template("profile.html", student=current_user)

        if len(phone) < 10 or len(phone) > 20:
            flash("Phone number must be between 10 and 20 characters.", "error")
            return render_template("profile.html", student=current_user)

        if len(college) > 150 or len(course) > 100:
            flash("College or course details are too long.", "error")
            return render_template("profile.html", student=current_user)

        current_user.name = name
        current_user.phone = phone
        current_user.college = college
        current_user.course = course

        try:
            db.session.commit()
            flash("Your profile has been updated successfully!", "success")
            return redirect(url_for("profile"))
        except Exception:
            db.session.rollback()
            app.logger.exception("Profile update failed")
            flash("Could not update your profile. Please try again.", "error")

    return render_template("profile.html", student=current_user)


@app.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "success")
    return redirect(url_for("home"))


@app.get("/health")
def health():
    try:
        db.session.execute(db.text("SELECT 1"))
        return {"status": "ok", "database": "connected"}
    except Exception:
        db.session.rollback()
        app.logger.exception("Database health check failed")
        return {"status": "error", "database": "disconnected"}, 500


if __name__ == "__main__":
    with app.app_context():
        db.create_all()

    app.run(debug=True)
