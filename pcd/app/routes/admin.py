import logging
import secrets
from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    g,
    session,
    abort,
)
from werkzeug.security import generate_password_hash

from app.db import get_db
from app.config import DEFAULT_PAGE_SIZE
from app.auth_utils import login_required, validate_password_complexity
from app.audit import log_audit
from app.pagination import Pagination, get_pagination_params

logger = logging.getLogger(__name__)

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def _validate_csrf():
    submitted = request.form.get("csrf_token", "")
    expected = session.get("csrf_token", "")
    if not submitted or not secrets.compare_digest(submitted, expected):
        abort(400, "Invalid or missing CSRF token.")


@admin_bp.route("/dashboard", endpoint="admin_dashboard")
@login_required("admin")
def admin_dashboard():
    """Admin command center with institutional oversight and audit health."""
    db = get_db()

    total_students = db.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    total_faculty = db.execute("SELECT COUNT(*) FROM faculty").fetchone()[0]
    total_events = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    total_audits = db.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0]
    total_pcd_verified = db.execute("SELECT COALESCE(SUM(hours), 0) FROM pcd_records WHERE status = 'approved'").fetchone()[0]

    recent_logs = db.execute(
        "SELECT * FROM audit_logs ORDER BY id DESC LIMIT 8"
    ).fetchall()

    return render_template(
        "admin_dashboard.html",
        total_students=total_students,
        total_faculty=total_faculty,
        total_events=total_events,
        total_audits=total_audits,
        total_pcd_verified=total_pcd_verified,
        recent_logs=recent_logs,
    )


@admin_bp.route("/faculty", methods=["GET", "POST"], endpoint="admin_faculty")
@login_required("admin")
def admin_faculty():
    """Faculty accounts management and provisioning interface."""
    db = get_db()

    if request.method == "POST":
        _validate_csrf()
        username = request.form.get("username", "").strip().upper()
        name = request.form.get("name", "").strip()
        department = request.form.get("department", "").strip()
        password = request.form.get("password", "").strip()

        if not username or not name or not department or not password:
            flash("All faculty provisioning fields are required.", "warning")
            return redirect(url_for("admin.admin_faculty"))

        # Enforce password rules
        is_valid_pw, pw_err = validate_password_complexity(password)
        if not is_valid_pw:
            flash(pw_err, "warning")
            return redirect(url_for("admin.admin_faculty"))

        existing = db.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
        if existing:
            flash(f"User ID '{username}' already exists. Please choose a unique Employee ID.", "warning")
            return redirect(url_for("admin.admin_faculty"))

        try:
            pwd_hash = generate_password_hash(password)
            cur = db.execute(
                "INSERT INTO users (username, password_hash, role) VALUES (?, ?, 'faculty')",
                (username, pwd_hash),
            )
            user_id = cur.lastrowid

            db.execute(
                "INSERT INTO faculty (user_id, name, department) VALUES (?, ?, ?)",
                (user_id, name, department),
            )
            db.commit()

            log_audit(
                "FACULTY_ACCOUNT_PROVISIONED",
                f"Provisioned faculty account {username} for {name} ({department})",
                db=db,
            )
            flash(f"Faculty member '{name}' ({username}) provisioned successfully!", "success")
            return redirect(url_for("admin.admin_faculty"))

        except Exception as e:
            db.rollback()
            logger.exception("Faculty provisioning error: %s", e)
            flash("Failed to provision faculty account due to a database error. Please try again.", "danger")
            return redirect(url_for("admin.admin_faculty"))

    page, per_page = get_pagination_params(request, default_size=10)
    total_count = db.execute("SELECT COUNT(*) FROM faculty").fetchone()[0]
    pagination = Pagination(page, per_page, total_count)

    faculty_list = db.execute(
        """
        SELECT 
            u.id, u.username, f.name, f.department,
            (SELECT COUNT(*) FROM events WHERE faculty_id = u.id) AS events_created
        FROM faculty f
        JOIN users u ON f.user_id = u.id
        ORDER BY f.name ASC
        LIMIT ? OFFSET ?
        """,
        (pagination.per_page, pagination.offset),
    ).fetchall()

    return render_template("admin_faculty.html", faculty_list=faculty_list, pagination=pagination)


@admin_bp.route("/audit-logs", endpoint="admin_audit_logs")
@login_required("admin")
def admin_audit_logs():
    """System-wide audit trail with filtering and pagination."""
    db = get_db()
    action_filter = request.args.get("action", "").strip()
    page, per_page = get_pagination_params(request, default_size=15)

    if action_filter:
        total_count = db.execute(
            "SELECT COUNT(*) FROM audit_logs WHERE action LIKE ?", (f"%{action_filter}%",)
        ).fetchone()[0]
        pagination = Pagination(page, per_page, total_count)
        logs = db.execute(
            """
            SELECT * FROM audit_logs 
            WHERE action LIKE ? 
            ORDER BY id DESC 
            LIMIT ? OFFSET ?
            """,
            (f"%{action_filter}%", pagination.per_page, pagination.offset),
        ).fetchall()
    else:
        total_count = db.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0]
        pagination = Pagination(page, per_page, total_count)
        logs = db.execute(
            "SELECT * FROM audit_logs ORDER BY id DESC LIMIT ? OFFSET ?",
            (pagination.per_page, pagination.offset),
        ).fetchall()

    return render_template(
        "admin_audit_logs.html",
        logs=logs,
        pagination=pagination,
        action_filter=action_filter,
    )


@admin_bp.route("/users", endpoint="admin_users")
@login_required("admin")
def admin_users():
    """All users directory across all institutional roles."""
    db = get_db()
    role_filter = request.args.get("role", "").strip()
    page, per_page = get_pagination_params(request, default_size=12)

    query_base = """
        SELECT 
            u.id, u.username, u.role,
            COALESCE(s.name, f.name, 'Administrator') AS full_name,
            COALESCE(s.department, f.department, 'Administration Cell') AS department
        FROM users u
        LEFT JOIN students s ON u.id = s.user_id
        LEFT JOIN faculty f ON u.id = f.user_id
    """

    if role_filter in ("student", "faculty", "admin"):
        total_count = db.execute("SELECT COUNT(*) FROM users WHERE role = ?", (role_filter,)).fetchone()[0]
        pagination = Pagination(page, per_page, total_count)
        users = db.execute(
            query_base + " WHERE u.role = ? ORDER BY u.id ASC LIMIT ? OFFSET ?",
            (role_filter, pagination.per_page, pagination.offset),
        ).fetchall()
    else:
        total_count = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        pagination = Pagination(page, per_page, total_count)
        users = db.execute(
            query_base + " ORDER BY u.id ASC LIMIT ? OFFSET ?",
            (pagination.per_page, pagination.offset),
        ).fetchall()

    return render_template(
        "admin_users.html",
        users=users,
        pagination=pagination,
        role_filter=role_filter,
    )
