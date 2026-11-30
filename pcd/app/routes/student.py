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

from app.db import get_db
from app.config import REQUIRED_PCD_HOURS, DEFAULT_PAGE_SIZE
from app.auth_utils import login_required
from app.utils import (
    get_student,
    get_event,
    is_event_past,
    recalc_student_pcd,
)
from app.audit import log_audit
from app.pagination import Pagination, get_pagination_params

logger = logging.getLogger(__name__)

student_bp = Blueprint("student", __name__, url_prefix="/student")


def _validate_csrf():
    submitted = request.form.get("csrf_token", "")
    expected = session.get("csrf_token", "")
    if not submitted or not secrets.compare_digest(submitted, expected):
        abort(400, "Invalid or missing CSRF token.")


@student_bp.route("/dashboard", endpoint="student_dashboard")
@login_required("student")
def student_dashboard():
    """Student dashboard overview and personal PCD metrics."""
    db = get_db()
    student = get_student()

    if student is None:
        session.clear()
        flash("Student profile not found. Please log in again.", "danger")
        return redirect(url_for("auth.login"))

    completed = student["cumulative_pcd"]
    remaining = max(0, REQUIRED_PCD_HOURS - completed)
    pct = min(100.0, round((completed / REQUIRED_PCD_HOURS) * 100, 1))
    is_completed = completed >= REQUIRED_PCD_HOURS

    # Metrics
    total_reg = db.execute(
        "SELECT COUNT(*) FROM registrations WHERE student_id = ? AND status != 'cancelled'",
        (g.user["id"],),
    ).fetchone()[0]

    attended_count = db.execute(
        "SELECT COUNT(*) FROM registrations WHERE student_id = ? AND status = 'attended'",
        (g.user["id"],),
    ).fetchone()[0]

    pending_req_count = db.execute(
        """
        SELECT 
            (SELECT COUNT(*) FROM pcd_records WHERE student_id = ? AND status = 'pending') +
            (SELECT COUNT(*) FROM od_requests WHERE student_id = ? AND status = 'pending')
        """,
        (g.user["id"], g.user["id"]),
    ).fetchone()[0]

    # Upcoming available events
    upcoming_events = db.execute(
        """
        SELECT 
            e.*,
            r.status AS reg_status,
            f.name AS faculty_name,
            (SELECT COUNT(*) FROM registrations WHERE event_id = e.id AND status IN ('registered', 'attended')) AS reg_count
        FROM events e
        LEFT JOIN registrations r 
            ON e.id = r.event_id AND r.student_id = ?
        LEFT JOIN faculty f 
            ON e.faculty_id = f.user_id
        WHERE e.event_date >= date('now')
        ORDER BY e.event_date ASC
        LIMIT 4
        """,
        (g.user["id"],),
    ).fetchall()

    # Recent Requests
    requests_data = db.execute(
        """
        SELECT * FROM (
            SELECT 
                p.id AS id,
                'PCD' AS type,
                e.name AS event_name,
                e.event_date AS event_date,
                p.hours AS value_info,
                p.status AS status,
                p.remarks AS remarks
            FROM pcd_records p
            JOIN events e ON p.event_id = e.id
            WHERE p.student_id = ?

            UNION ALL

            SELECT 
                o.id AS id,
                'OD' AS type,
                e.name AS event_name,
                o.request_date AS event_date,
                o.reason AS value_info,
                o.status AS status,
                o.remarks AS remarks
            FROM od_requests o
            JOIN events e ON o.event_id = e.id
            WHERE o.student_id = ?
        )
        ORDER BY id DESC
        LIMIT 6
        """,
        (g.user["id"], g.user["id"]),
    ).fetchall()

    return render_template(
        "student_dashboard.html",
        student=student,
        completed=completed,
        remaining=remaining,
        pct=pct,
        is_completed=is_completed,
        total_reg=total_reg,
        attended_count=attended_count,
        pending_req_count=pending_req_count,
        upcoming_events=upcoming_events,
        requests=requests_data,
    )


@student_bp.route("/events", endpoint="student_events")
@login_required("student")
def student_events():
    """Browse and register for upcoming and active campus events with pagination."""
    db = get_db()
    page, per_page = get_pagination_params(request, default_size=DEFAULT_PAGE_SIZE)

    total_count = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    pagination = Pagination(page, per_page, total_count)

    events = db.execute(
        """
        SELECT 
            e.*,
            f.name AS faculty_name,
            r.status AS reg_status,
            (SELECT COUNT(*) FROM registrations WHERE event_id = e.id AND status IN ('registered', 'attended')) AS reg_count
        FROM events e
        LEFT JOIN faculty f ON e.faculty_id = f.user_id
        LEFT JOIN registrations r ON e.id = r.event_id AND r.student_id = ?
        ORDER BY e.event_date ASC, e.start_time ASC
        LIMIT ? OFFSET ?
        """,
        (g.user["id"], pagination.per_page, pagination.offset),
    ).fetchall()

    return render_template("student_events.html", events=events, pagination=pagination)


@student_bp.route("/events/register/<int:event_id>", methods=["POST"], endpoint="register_event")
@login_required("student")
def register_event(event_id):
    """Register for an event with past-date and capacity limit validation."""
    _validate_csrf()
    db = get_db()
    event = get_event(event_id)

    if event is None:
        flash("Event not found.", "danger")
        return redirect(url_for("student.student_events"))

    # 1. Past Event Validation
    if is_event_past(event["event_date"], event["end_time"]):
        flash(f"Cannot register: Event '{event['name']}' has already concluded.", "warning")
        return redirect(url_for("student.student_events"))

    # 2. Capacity Limit Validation
    capacity = event["capacity"] if "capacity" in event.keys() and event["capacity"] is not None else 60
    if capacity > 0:
        current_reg_count = db.execute(
            "SELECT COUNT(*) FROM registrations WHERE event_id = ? AND status IN ('registered', 'attended')",
            (event_id,),
        ).fetchone()[0]
        if current_reg_count >= capacity:
            flash(
                f"Cannot register: Event '{event['name']}' has reached its maximum capacity of {capacity} seats.",
                "warning",
            )
            return redirect(url_for("student.student_events"))

    existing = db.execute(
        "SELECT id, status FROM registrations WHERE student_id = ? AND event_id = ?",
        (g.user["id"], event_id),
    ).fetchone()

    if existing:
        if existing["status"] == "cancelled":
            try:
                db.execute(
                    "UPDATE registrations SET status = 'registered' WHERE id = ?",
                    (existing["id"],),
                )
                db.commit()
                log_audit("EVENT_RE_REGISTERED", f"Student re-registered for '{event['name']}'", db=db)
                flash(f"Re-registered successfully for '{event['name']}'!", "success")
                return redirect(url_for("student.student_events"))
            except Exception as e:
                db.rollback()
                logger.exception("Error re-registering for event: %s", e)
                flash("Unable to complete event registration. Please try again.", "danger")
                return redirect(url_for("student.student_events"))

        flash("You are already registered for this event.", "warning")
        return redirect(url_for("student.student_events"))

    try:
        db.execute(
            "INSERT INTO registrations (student_id, event_id, status) VALUES (?, ?, 'registered')",
            (g.user["id"], event_id),
        )
        db.commit()
        log_audit("EVENT_REGISTERED", f"Student registered for '{event['name']}'", db=db)
        flash(f"Successfully registered for '{event['name']}'!", "success")
    except Exception as e:
        db.rollback()
        logger.exception("Error registering for event: %s", e)
        flash("Unable to complete event registration. Please try again.", "danger")

    return redirect(url_for("student.student_events"))


@student_bp.route("/events/cancel/<int:event_id>", methods=["POST"], endpoint="cancel_registration")
@login_required("student")
def cancel_registration(event_id):
    """Cancel an existing registration."""
    _validate_csrf()
    db = get_db()
    reg = db.execute(
        "SELECT * FROM registrations WHERE student_id = ? AND event_id = ?",
        (g.user["id"], event_id),
    ).fetchone()

    if not reg:
        flash("Registration not found.", "warning")
        return redirect(url_for("student.student_events"))

    if reg["status"] == "attended":
        flash("You cannot cancel registration for an event marked as attended.", "warning")
        return redirect(url_for("student.student_events"))

    try:
        db.execute(
            "UPDATE registrations SET status = 'cancelled' WHERE id = ?",
            (reg["id"],),
        )
        db.commit()
        log_audit("EVENT_REGISTRATION_CANCELLED", f"Student cancelled registration for event_id={event_id}", db=db)
        flash("Event registration cancelled.", "info")
    except Exception as e:
        db.rollback()
        logger.exception("Error cancelling registration: %s", e)
        flash("Unable to cancel registration. Please try again.", "danger")

    return redirect(url_for("student.student_events"))


@student_bp.route("/history", endpoint="student_history")
@login_required("student")
def student_history():
    """View full history of student event participation and PCD hours with pagination."""
    db = get_db()
    student = get_student()
    page, per_page = get_pagination_params(request, default_size=10)

    total_count = db.execute(
        "SELECT COUNT(*) FROM registrations WHERE student_id = ?", (g.user["id"],)
    ).fetchone()[0]
    pagination = Pagination(page, per_page, total_count)

    history = db.execute(
        """
        SELECT 
            e.*,
            r.status AS reg_status,
            p.status AS pcd_status,
            p.hours AS pcd_hours_credited,
            p.remarks AS pcd_remarks,
            o.status AS od_status,
            o.id AS od_id
        FROM registrations r
        JOIN events e ON r.event_id = e.id
        LEFT JOIN pcd_records p 
            ON e.id = p.event_id AND p.student_id = r.student_id
        LEFT JOIN od_requests o
            ON e.id = o.event_id AND o.student_id = r.student_id
        WHERE r.student_id = ?
        ORDER BY e.event_date DESC
        LIMIT ? OFFSET ?
        """,
        (g.user["id"], pagination.per_page, pagination.offset),
    ).fetchall()

    return render_template("student_history.html", history=history, student=student, pagination=pagination)


@student_bp.route("/requests", methods=["GET", "POST"], endpoint="student_requests")
@login_required("student")
def student_requests():
    """Submit and manage PCD claims and On-Duty sanction requests."""
    db = get_db()

    if request.method == "POST":
        _validate_csrf()
        req_type = request.form.get("type", "").strip().upper()
        event_id_raw = request.form.get("event_id", "").strip()

        if not event_id_raw.isdigit():
            flash("Please select a valid event.", "warning")
            return redirect(url_for("student.student_requests"))

        event_id = int(event_id_raw)
        event = get_event(event_id)

        if event is None:
            flash("Selected event does not exist.", "danger")
            return redirect(url_for("student.student_requests"))

        # Verify registration
        reg = db.execute(
            "SELECT * FROM registrations WHERE student_id = ? AND event_id = ?",
            (g.user["id"], event_id),
        ).fetchone()

        if not reg or reg["status"] == "cancelled":
            flash("You must be registered for this event before submitting a claim or OD request.", "warning")
            return redirect(url_for("student.student_requests"))

        # ----------------------------------------------------
        # PCD CLAIM SUBMISSION
        # ----------------------------------------------------
        if req_type == "PCD":
            existing = db.execute(
                "SELECT * FROM pcd_records WHERE student_id = ? AND event_id = ?",
                (g.user["id"], event_id),
            ).fetchone()

            if existing:
                if existing["status"] == "approved":
                    flash("PCD hours for this event have already been approved!", "info")
                    return redirect(url_for("student.student_requests"))
                elif existing["status"] == "pending":
                    flash("A PCD claim for this event is currently pending review.", "warning")
                    return redirect(url_for("student.student_requests"))
                elif existing["status"] == "rejected":
                    # Re-apply
                    notes = request.form.get("notes", "").strip()
                    try:
                        db.execute(
                            "UPDATE pcd_records SET status = 'pending', remarks = ?, approval_source = 'claim' WHERE id = ?",
                            (notes, existing["id"]),
                        )
                        db.commit()
                        log_audit("PCD_CLAIM_RESUBMITTED", f"Re-submitted PCD claim for '{event['name']}'", db=db)
                        flash("PCD claim re-submitted for faculty review.", "success")
                        return redirect(url_for("student.student_requests"))
                    except Exception as e:
                        db.rollback()
                        logger.exception("Error re-submitting PCD claim: %s", e)
                        flash("Unable to re-submit PCD claim. Please try again.", "danger")
                        return redirect(url_for("student.student_requests"))

            notes = request.form.get("notes", "").strip()
            try:
                db.execute(
                    """
                    INSERT INTO pcd_records (student_id, event_id, hours, status, remarks, approval_source)
                    VALUES (?, ?, ?, 'pending', ?, 'claim')
                    """,
                    (g.user["id"], event_id, event["pcd_hours"], notes),
                )
                db.commit()
                log_audit("PCD_CLAIM_SUBMITTED", f"Submitted claim for {event['pcd_hours']} hours on '{event['name']}'", db=db)
                flash(f"PCD claim of {event['pcd_hours']} hours submitted successfully!", "success")
            except Exception as e:
                db.rollback()
                logger.exception("Error submitting PCD claim: %s", e)
                flash("Unable to submit PCD claim. Please try again.", "danger")

        # ----------------------------------------------------
        # OD APPLICATION SUBMISSION
        # ----------------------------------------------------
        elif req_type == "OD":
            reason = request.form.get("reason", "").strip()

            if not reason or len(reason) < 4:
                flash("Please provide a valid and detailed reason for your On-Duty request.", "warning")
                return redirect(url_for("student.student_requests"))

            existing = db.execute(
                "SELECT * FROM od_requests WHERE student_id = ? AND event_id = ?",
                (g.user["id"], event_id),
            ).fetchone()

            if existing:
                if existing["status"] == "approved":
                    flash("An On-Duty approval already exists for this event.", "info")
                    return redirect(url_for("student.student_requests"))
                elif existing["status"] == "pending":
                    flash("An On-Duty request for this event is already pending review.", "warning")
                    return redirect(url_for("student.student_requests"))
                elif existing["status"] == "rejected":
                    try:
                        db.execute(
                            "UPDATE od_requests SET status = 'pending', reason = ?, request_date = date('now') WHERE id = ?",
                            (reason, existing["id"]),
                        )
                        db.commit()
                        log_audit("OD_REQUEST_RESUBMITTED", f"Re-submitted OD request for '{event['name']}'", db=db)
                        flash("OD request re-submitted for review.", "success")
                        return redirect(url_for("student.student_requests"))
                    except Exception as e:
                        db.rollback()
                        logger.exception("Error re-submitting OD request: %s", e)
                        flash("Unable to re-submit OD request. Please try again.", "danger")
                        return redirect(url_for("student.student_requests"))

            try:
                db.execute(
                    """
                    INSERT INTO od_requests (student_id, event_id, request_date, reason, status)
                    VALUES (?, ?, date('now'), ?, 'pending')
                    """,
                    (g.user["id"], event_id, reason),
                )
                db.commit()
                log_audit("OD_REQUEST_SUBMITTED", f"Submitted OD request for '{event['name']}'", db=db)
                flash("On-Duty (OD) application submitted successfully!", "success")
            except Exception as e:
                db.rollback()
                logger.exception("Error submitting OD request: %s", e)
                flash("Unable to submit OD request. Please try again.", "danger")

        else:
            flash("Invalid request type.", "danger")

        return redirect(url_for("student.student_requests"))

    # Available events for PCD claim
    claimable_events = db.execute(
        """
        SELECT 
            e.id, e.name, e.event_date, e.pcd_hours, r.status AS reg_status
        FROM events e
        JOIN registrations r ON e.id = r.event_id
        LEFT JOIN pcd_records p ON e.id = p.event_id AND p.student_id = r.student_id
        WHERE r.student_id = ? AND r.status != 'cancelled'
        AND (p.id IS NULL OR p.status = 'rejected')
        ORDER BY e.event_date DESC
        """,
        (g.user["id"],),
    ).fetchall()

    # Available events for OD application
    od_eligible_events = db.execute(
        """
        SELECT 
            e.id, e.name, e.event_date, e.start_time, e.end_time, e.venue
        FROM events e
        JOIN registrations r ON e.id = r.event_id
        LEFT JOIN od_requests o ON e.id = o.event_id AND o.student_id = r.student_id
        WHERE r.student_id = ? AND r.status != 'cancelled'
        AND (o.id IS NULL OR o.status = 'rejected')
        ORDER BY e.event_date ASC
        """,
        (g.user["id"],),
    ).fetchall()

    pcd_reqs = db.execute(
        """
        SELECT p.*, e.name AS event_name, e.event_date, e.venue
        FROM pcd_records p
        JOIN events e ON p.event_id = e.id
        WHERE p.student_id = ?
        ORDER BY p.id DESC
        """,
        (g.user["id"],),
    ).fetchall()

    od_reqs = db.execute(
        """
        SELECT o.*, e.name AS event_name, e.event_date, e.venue, e.start_time, e.end_time
        FROM od_requests o
        JOIN events e ON o.event_id = e.id
        WHERE o.student_id = ?
        ORDER BY o.id DESC
        """,
        (g.user["id"],),
    ).fetchall()

    return render_template(
        "student_request.html",
        claimable_events=claimable_events,
        od_eligible_events=od_eligible_events,
        pcd_reqs=pcd_reqs,
        od_reqs=od_reqs,
    )


@student_bp.route("/od/slip/<int:req_id>", endpoint="od_slip")
@login_required()
def od_slip(req_id):
    """Generate and display official printable On-Duty permission pass."""
    db = get_db()
    req = db.execute(
        """
        SELECT 
            o.*,
            s.name AS student_name,
            u.username AS student_roll,
            s.department,
            s.academic_year,
            e.name AS event_name,
            e.event_date,
            e.start_time,
            e.end_time,
            e.venue,
            f.name AS faculty_name,
            f.department AS faculty_dept
        FROM od_requests o
        JOIN students s ON o.student_id = s.user_id
        JOIN users u ON s.user_id = u.id
        JOIN events e ON o.event_id = e.id
        LEFT JOIN faculty f ON e.faculty_id = f.user_id
        WHERE o.id = ?
        """,
        (req_id,),
    ).fetchone()

    if not req:
        flash("On-Duty record not found.", "danger")
        if g.user["role"] == "student":
            return redirect(url_for("student.student_requests"))
        return redirect(url_for("faculty.faculty_requests"))

    # Security check: students can only view their own slip
    if g.user["role"] == "student" and req["student_id"] != g.user["id"]:
        flash("Unauthorized access to OD record.", "danger")
        return redirect(url_for("student.student_requests"))

    # A slip is an official document: only issue it once the request is approved
    if req["status"] != "approved":
        flash("An OD slip is only available for approved On-Duty requests.", "warning")
        if g.user["role"] == "student":
            return redirect(url_for("student.student_requests"))
        return redirect(url_for("faculty.faculty_requests"))

    return render_template("od_slip.html", req=req)


@student_bp.route("/certificate", endpoint="student_certificate")
@login_required("student")
def student_certificate():
    """Generate official PCD completion certificate & transcript."""
    db = get_db()
    student = get_student()

    records = db.execute(
        """
        SELECT 
            e.name AS event_name,
            e.category,
            e.event_date,
            e.venue,
            p.hours
        FROM pcd_records p
        JOIN events e ON p.event_id = e.id
        WHERE p.student_id = ? AND p.status = 'approved'
        ORDER BY e.event_date ASC
        """,
        (g.user["id"],),
    ).fetchall()

    return render_template(
        "student_certificate.html",
        student=student,
        records=records,
        required_pcd=REQUIRED_PCD_HOURS,
    )
