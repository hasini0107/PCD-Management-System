import re
from datetime import datetime
from functools import wraps
from flask import g, flash, redirect, url_for, request
from app.config import MAX_LOGIN_ATTEMPTS, MAX_LOGIN_ATTEMPTS_PER_IP, LOCKOUT_MINUTES


def validate_password_complexity(password: str) -> tuple[bool, str]:
    """
    Validate that password meets production security criteria:
    - Minimum 8 characters
    - At least one uppercase letter (A-Z)
    - At least one lowercase letter (a-z)
    - At least one digit (0-9)
    - At least one special symbol (!@#$%^&* etc.)
    """
    if not password or len(password) < 8:
        return False, "Password must be at least 8 characters long."
    if not re.search(r"[A-Z]", password):
        return False, "Password must contain at least one uppercase letter (A-Z)."
    if not re.search(r"[a-z]", password):
        return False, "Password must contain at least one lowercase letter (a-z)."
    if not re.search(r"[0-9]", password):
        return False, "Password must contain at least one number (0-9)."
    if not re.search(r"[!@#$%^&*()_+\-=\[\]{}|;:,.<>?/~`]", password):
        return False, "Password must contain at least one special character (!@#$%^&* etc.)."
    return True, ""


def check_login_rate_limit(username: str, ip_address: str, db) -> tuple[bool, int]:
    """
    Check if login attempts exceed threshold.
    Returns (is_locked, failed_count).
    """
    # Lock on the (username, IP) pair so a third party cannot lock a victim out
    # from their own IP, plus a higher per-IP ceiling to slow username spraying.
    pair = db.execute(
        """
        SELECT COUNT(*) FROM login_attempts
        WHERE username = ? AND ip_address = ? AND success = 0
          AND attempt_time >= datetime('now', '-' || ? || ' minutes')
        """,
        (username, ip_address, LOCKOUT_MINUTES),
    ).fetchone()[0]

    per_ip = db.execute(
        """
        SELECT COUNT(*) FROM login_attempts
        WHERE ip_address = ? AND success = 0
          AND attempt_time >= datetime('now', '-' || ? || ' minutes')
        """,
        (ip_address, LOCKOUT_MINUTES),
    ).fetchone()[0]

    is_locked = pair >= MAX_LOGIN_ATTEMPTS or per_ip >= MAX_LOGIN_ATTEMPTS_PER_IP
    return is_locked, max(pair, per_ip)


def record_login_attempt(username: str, ip_address: str, success: bool, db):
    """Record an authentication attempt for audit & rate limiting."""
    db.execute(
        """
        INSERT INTO login_attempts (username, ip_address, success, attempt_time)
        VALUES (?, ?, ?, CURRENT_TIMESTAMP)
        """,
        (username, ip_address, 1 if success else 0),
    )
    db.commit()


def clear_failed_attempts(username: str, ip_address: str, db):
    """Clear failed login attempts upon successful login."""
    db.execute(
        """
        DELETE FROM login_attempts
        WHERE username = ? AND ip_address = ? AND success = 0
        """,
        (username, ip_address),
    )
    db.commit()


def login_required(role=None):
    """
    Route decorator to enforce authentication and role access control.
    Supports a single role string (e.g. 'student') or iterable of roles (e.g. ('faculty', 'admin')).
    """
    def decorator(view):
        @wraps(view)
        def wrapped_view(*args, **kwargs):
            if g.get("user") is None:
                flash("Please log in to continue.", "warning")
                return redirect(url_for("auth.login"))

            user_role = g.user["role"]

            if role is not None:
                allowed_roles = [role] if isinstance(role, str) else list(role)
                if user_role not in allowed_roles:
                    flash("You are not authorized to access that section.", "danger")
                    if user_role == "student":
                        return redirect(url_for("student.student_dashboard"))
                    elif user_role == "faculty":
                        return redirect(url_for("faculty.faculty_dashboard"))
                    elif user_role == "admin":
                        return redirect(url_for("admin.admin_dashboard"))
                    return redirect(url_for("auth.login"))

            return view(*args, **kwargs)
        return wrapped_view
    return decorator
