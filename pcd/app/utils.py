from datetime import datetime, date
from flask import g
from app.db import get_db


def get_student(user_id=None):
    """Return student record for given user_id or currently logged in student."""
    uid = user_id or (g.user["id"] if g.get("user") else None)
    if not uid:
        return None
    return get_db().execute("SELECT * FROM students WHERE user_id = ?", (uid,)).fetchone()


def get_event(event_id):
    """Return an event row by primary ID."""
    return get_db().execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()


def valid_date(date_string: str) -> bool:
    """Validate YYYY-MM-DD date format."""
    try:
        datetime.strptime(date_string, "%Y-%m-%d")
        return True
    except (TypeError, ValueError):
        return False


def valid_time(time_string: str) -> bool:
    """Validate HH:MM time format."""
    try:
        datetime.strptime(time_string, "%H:%M")
        return True
    except (TypeError, ValueError):
        return False


def is_event_past(event_date_str: str, end_time_str: str = None) -> bool:
    """
    Check if an event date (and optional end_time) has already concluded.
    Returns True if the event is in the past, preventing stale registrations.
    """
    today_str = date.today().strftime("%Y-%m-%d")

    if event_date_str < today_str:
        return True

    if event_date_str == today_str and end_time_str:
        now_time_str = datetime.now().strftime("%H:%M")
        if end_time_str <= now_time_str:
            return True

    return False


def recalc_student_pcd(student_id: int, db=None) -> int:
    """
    Recalculate cumulative PCD hours directly from approved pcd_records
    and persist the corrected value. Always call this instead of manual
    arithmetic so the counter never drifts.
    """
    database = db or get_db()
    total = database.execute(
        "SELECT COALESCE(SUM(hours), 0) FROM pcd_records WHERE student_id = ? AND status = 'approved'",
        (student_id,),
    ).fetchone()[0]

    database.execute(
        "UPDATE students SET cumulative_pcd = ? WHERE user_id = ?",
        (total, student_id),
    )
    return total
