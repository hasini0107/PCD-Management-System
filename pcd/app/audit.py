from flask import g, request
from app.db import get_db


def log_audit(action: str, details: str = "", user_id=None, username=None, role=None, db=None):
    """
    Record an institutional action to the audit_logs table.
    Automatically retrieves user context from Flask's g and request where possible.
    """
    database = db or get_db()

    actual_user_id = user_id
    actual_username = username
    actual_role = role

    if g.get("user"):
        if actual_user_id is None:
            actual_user_id = g.user["id"]
        if actual_username is None:
            actual_username = g.user["username"]
        if actual_role is None:
            actual_role = g.user["role"]

    actual_ip = "127.0.0.1"
    try:
        if request and request.remote_addr:
            actual_ip = request.remote_addr
    except RuntimeError:
        pass

    try:
        database.execute(
            """
            INSERT INTO audit_logs (user_id, username, role, action, details, ip_address)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                actual_user_id,
                actual_username or "ANONYMOUS",
                actual_role or "guest",
                action,
                details,
                actual_ip,
            ),
        )
        database.commit()
    except Exception:
        # Prevent audit logging failure from breaking core transaction
        pass
