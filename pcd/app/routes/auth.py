import logging
import secrets
from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash,
    g,
    abort,
    current_app,
)
from werkzeug.security import generate_password_hash, check_password_hash

from app.db import get_db
from app.auth_utils import (
    validate_password_complexity,
    check_login_rate_limit,
    record_login_attempt,
    clear_failed_attempts,
)
from app.audit import log_audit

logger = logging.getLogger(__name__)

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/", methods=["GET", "POST"])
@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """User login with distributed rate limiting and audit logging."""
    if g.get("user") is not None:
        if g.user["role"] == "student":
            return redirect(url_for("student.student_dashboard"))
        elif g.user["role"] == "faculty":
            return redirect(url_for("faculty.faculty_dashboard"))
        elif g.user["role"] == "admin":
            return redirect(url_for("admin.admin_dashboard"))

    if request.method == "POST":
        submitted_csrf = request.form.get("csrf_token", "")
        expected_csrf = session.get("csrf_token", "")
        if not submitted_csrf or not secrets.compare_digest(submitted_csrf, expected_csrf):
            flash("Session expired or invalid form submission. Please sign in again.", "warning")
            return render_template("login.html")

        username = request.form.get("username", "").strip().upper()
        password = request.form.get("password", "").strip()
        client_ip = request.remote_addr or "127.0.0.1"

        if not username or not password:
            flash("Please enter both username and password.", "warning")
            return render_template("login.html")

        db = get_db()

        # Check rate limiting
        is_locked, failed_attempts = check_login_rate_limit(username, client_ip, db)
        if is_locked:
            log_audit("LOGIN_RATE_LIMITED", f"Lockout triggered for username={username}", db=db)
            flash(
                "Too many failed login attempts. Your account or IP is temporarily locked. "
                "Please wait 15 minutes before trying again.",
                "danger",
            )
            return render_template("login.html"), 429

        user = db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()

        if user and check_password_hash(user["password_hash"], password):
            clear_failed_attempts(username, client_ip, db)
            record_login_attempt(username, client_ip, True, db)

            current_csrf = session.get("csrf_token")
            session.clear()
            if current_csrf:
                session["csrf_token"] = current_csrf
            session["user_id"] = user["id"]
            session["role"] = user["role"]

            log_audit("USER_LOGIN_SUCCESS", f"User {username} signed in successfully.", user_id=user["id"], username=username, role=user["role"], db=db)

            flash(f"Welcome back, {user['username']}!", "success")
            if user["role"] == "student":
                return redirect(url_for("student.student_dashboard"))
            elif user["role"] == "faculty":
                return redirect(url_for("faculty.faculty_dashboard"))
            elif user["role"] == "admin":
                return redirect(url_for("admin.admin_dashboard"))

        # Authentication failed
        record_login_attempt(username, client_ip, False, db)
        log_audit("USER_LOGIN_FAILED", f"Failed authentication attempt for username={username}", db=db)
        flash("Invalid username or password. Please try again.", "danger")

    return render_template("login.html")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Register a new student account with password validation."""
    if g.get("user") is not None:
        if g.user["role"] == "student":
            return redirect(url_for("student.student_dashboard"))
        elif g.user["role"] == "faculty":
            return redirect(url_for("faculty.faculty_dashboard"))
        return redirect(url_for("admin.admin_dashboard"))

    if request.method == "POST":
        submitted_csrf = request.form.get("csrf_token", "")
        expected_csrf = session.get("csrf_token", "")
        if not submitted_csrf or not secrets.compare_digest(submitted_csrf, expected_csrf):
            flash("Session expired or invalid form submission. Please try again.", "warning")
            return render_template("login.html")

        role = "student"  # Students only; faculty accounts provisioned via admin
        username = request.form.get("username", "").strip().upper()
        name = request.form.get("name", "").strip()
        department = request.form.get("department", "").strip()
        password = request.form.get("password", "").strip()
        academic_year_raw = request.form.get("academic_year", "1").strip()

        if not username or not name or not department or not password:
            flash("Please fill in all required fields.", "warning")
            return render_template("login.html")

        # Validate password complexity
        is_valid_pw, pw_error = validate_password_complexity(password)
        if not is_valid_pw:
            flash(pw_error, "warning")
            return render_template("login.html")

        db = get_db()
        existing = db.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
        if existing:
            flash(f"Username '{username}' is already taken. Please choose another.", "warning")
            return render_template("login.html")

        try:
            pwd_hash = generate_password_hash(password)
            cur = db.execute(
                "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                (username, pwd_hash, role),
            )
            user_id = cur.lastrowid

            academic_year = int(academic_year_raw) if academic_year_raw.isdigit() else 1
            db.execute(
                """
                INSERT INTO students (user_id, name, department, academic_year, cumulative_pcd)
                VALUES (?, ?, ?, ?, 0)
                """,
                (user_id, name, department, academic_year),
            )
            db.commit()

            log_audit("STUDENT_REGISTERED", f"New student account {username} ({name}) created.", user_id=user_id, username=username, role=role, db=db)

            # Auto log in
            current_csrf = session.get("csrf_token")
            session.clear()
            if current_csrf:
                session["csrf_token"] = current_csrf
            session["user_id"] = user_id
            session["role"] = role

            flash(f"Account created successfully! Welcome, {name}.", "success")
            return redirect(url_for("student.student_dashboard"))

        except Exception as e:
            db.rollback()
            logger.exception("Account registration failed: %s", e)
            flash("Unable to create account due to a system error. Please verify your details and try again.", "danger")

    return render_template("login.html")


@auth_bp.route("/logout", methods=["POST"])
def logout():
    """User logout (POST + CSRF so third-party pages cannot force a sign-out)."""
    submitted_csrf = request.form.get("csrf_token", "")
    expected_csrf = session.get("csrf_token", "")
    if not submitted_csrf or not expected_csrf or not secrets.compare_digest(submitted_csrf, expected_csrf):
        flash("Invalid sign-out request. Please try again.", "warning")
        return redirect(url_for("auth.login"))
    if g.get("user"):
        log_audit("USER_LOGOUT", f"User {g.user['username']} signed out.")
    session.clear()
    flash("You have been signed out successfully.", "success")
    return redirect(url_for("auth.login"))


@auth_bp.route("/quick-login/<role>")
def quick_login(role):
    """Quick demo login — ONLY available when Flask runs in debug mode."""
    if not current_app.debug:
        abort(404)

    session.clear()
    db = get_db()

    target_user = None
    if role == "student":
        target_user = db.execute("SELECT * FROM users WHERE username = 'STU001'").fetchone()
    elif role == "faculty":
        target_user = db.execute("SELECT * FROM users WHERE username = 'FAC001'").fetchone()
    elif role == "admin":
        target_user = db.execute("SELECT * FROM users WHERE username = 'ADMIN001'").fetchone()

    if target_user:
        session["user_id"] = target_user["id"]
        session["role"] = target_user["role"]
        log_audit("QUICK_LOGIN_DEMO", f"Quick login used for demo role={role}", user_id=target_user["id"], username=target_user["username"], role=target_user["role"], db=db)
        flash(f"Logged in via quick-login demo as {target_user['role'].capitalize()} ({target_user['username']})", "success")

        if target_user["role"] == "student":
            return redirect(url_for("student.student_dashboard"))
        elif target_user["role"] == "faculty":
            return redirect(url_for("faculty.faculty_dashboard"))
        elif target_user["role"] == "admin":
            return redirect(url_for("admin.admin_dashboard"))

    flash("Demo user not found.", "danger")
    return redirect(url_for("auth.login"))
