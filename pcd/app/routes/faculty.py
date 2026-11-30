import csv
import io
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
    Response,
    abort,
)

from app.db import get_db
from app.config import REQUIRED_PCD_HOURS, DEFAULT_PAGE_SIZE
from app.auth_utils import login_required
from app.utils import (
    get_event,
    valid_date,
    valid_time,
    recalc_student_pcd,
)
from app.audit import log_audit
from app.pagination import Pagination, get_pagination_params

logger = logging.getLogger(__name__)

faculty_bp = Blueprint("faculty", __name__, url_prefix="/faculty")


def _validate_csrf():
    submitted = request.form.get("csrf_token", "")
    expected = session.get("csrf_token", "")
    if not submitted or not secrets.compare_digest(submitted, expected):
        abort(400, "Invalid or missing CSRF token.")


@faculty_bp.route("/dashboard", endpoint="faculty_dashboard")
@login_required("faculty")
def faculty_dashboard():
    """Faculty command center, KPI metrics, and at-risk students monitor."""
    db = get_db()

    total_students = db.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    total_events = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]

    pending_pcd = db.execute(
        "SELECT COUNT(*) FROM pcd_records WHERE status = 'pending'"
    ).fetchone()[0]

    pending_od = db.execute(
        "SELECT COUNT(*) FROM od_requests WHERE status = 'pending'"
    ).fetchone()[0]

    students_completed = db.execute(
        "SELECT COUNT(*) FROM students WHERE cumulative_pcd >= ?", (REQUIRED_PCD_HOURS,)
    ).fetchone()[0]

    students_below_80 = db.execute(
        """
        SELECT 
            u.username,
            s.name,
            s.department,
            s.academic_year,
            s.cumulative_pcd
        FROM students s
        JOIN users u ON s.user_id = u.id
        WHERE s.cumulative_pcd < ?
        ORDER BY s.cumulative_pcd ASC, s.academic_year DESC
        """,
        (REQUIRED_PCD_HOURS,),
    ).fetchall()

    recent_events = db.execute(
        """
        SELECT 
            e.*,
            COUNT(r.id) AS reg_count,
            SUM(CASE WHEN r.status = 'attended' THEN 1 ELSE 0 END) AS attended_count
        FROM events e
        LEFT JOIN registrations r ON e.id = r.event_id
        GROUP BY e.id
        ORDER BY e.event_date DESC
        LIMIT 5
        """
    ).fetchall()

    return render_template(
        "faculty_dashboard.html",
        total_students=total_students,
        total_events=total_events,
        pending_pcd=pending_pcd,
        pending_od=pending_od,
        students_completed=students_completed,
        students_below_80=students_below_80,
        recent_events=recent_events,
    )


@faculty_bp.route("/students", endpoint="faculty_students")
@login_required("faculty")
def faculty_students():
    """Directory of all students with PCD progress tracking and pagination."""
    db = get_db()
    page, per_page = get_pagination_params(request, default_size=10)

    total_count = db.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    pagination = Pagination(page, per_page, total_count)

    students = db.execute(
        """
        SELECT 
            u.username,
            s.*,
            (SELECT COUNT(*) FROM registrations WHERE student_id = s.user_id AND status = 'attended') AS attended_events
        FROM students s
        JOIN users u ON s.user_id = u.id
        ORDER BY s.academic_year DESC, s.name ASC
        LIMIT ? OFFSET ?
        """,
        (pagination.per_page, pagination.offset),
    ).fetchall()

    return render_template("faculty_students.html", students=students, pagination=pagination)


@faculty_bp.route("/student/<int:student_id>/certificate", endpoint="faculty_view_certificate")
@login_required("faculty")
def faculty_view_certificate(student_id):
    """Faculty view of student's PCD certificate & transcript."""
    db = get_db()
    student = db.execute(
        """
        SELECT s.*, u.username
        FROM students s
        JOIN users u ON s.user_id = u.id
        WHERE s.user_id = ?
        """,
        (student_id,),
    ).fetchone()

    if not student:
        flash("Student not found.", "danger")
        return redirect(url_for("faculty.faculty_students"))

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
        (student_id,),
    ).fetchall()

    return render_template(
        "student_certificate.html",
        student=student,
        records=records,
        required_pcd=REQUIRED_PCD_HOURS,
    )


@faculty_bp.route("/students/export", endpoint="export_students_csv")
@login_required("faculty")
def export_students_csv():
    """Export student PCD records to CSV spreadsheet."""
    db = get_db()
    students = db.execute(
        """
        SELECT 
            u.username,
            s.name,
            s.department,
            s.academic_year,
            s.cumulative_pcd
        FROM students s
        JOIN users u ON s.user_id = u.id
        ORDER BY s.department ASC, s.academic_year DESC, s.name ASC
        """
    ).fetchall()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Roll No",
        "Student Name",
        "Department",
        "Academic Year",
        "Cumulative PCD Hours",
        "Target Hours",
        "Completion Status",
    ])

    for s in students:
        status = "COMPLETED" if s["cumulative_pcd"] >= REQUIRED_PCD_HOURS else "IN PROGRESS"
        writer.writerow([
            s["username"],
            s["name"],
            s["department"],
            f"Year {s['academic_year']}",
            s["cumulative_pcd"],
            REQUIRED_PCD_HOURS,
            status,
        ])

    log_audit("CSV_EXPORT_STUDENTS", "Exported student PCD progress report to CSV.", db=db)

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment;filename=pcd_students_report.csv"},
    )


@faculty_bp.route("/events", endpoint="faculty_events")
@login_required("faculty")
def faculty_events():
    """Manage events catalog with registration and attendance counters, paginated."""
    db = get_db()
    page, per_page = get_pagination_params(request, default_size=DEFAULT_PAGE_SIZE)

    total_count = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    pagination = Pagination(page, per_page, total_count)

    events = db.execute(
        """
        SELECT 
            e.*,
            f.name AS faculty_name,
            COUNT(r.id) AS reg_count,
            SUM(CASE WHEN r.status = 'attended' THEN 1 ELSE 0 END) AS attended_count
        FROM events e
        LEFT JOIN faculty f ON e.faculty_id = f.user_id
        LEFT JOIN registrations r ON e.id = r.event_id
        GROUP BY e.id
        ORDER BY e.event_date DESC, e.start_time DESC
        LIMIT ? OFFSET ?
        """,
        (pagination.per_page, pagination.offset),
    ).fetchall()

    return render_template("faculty_events.html", events=events, pagination=pagination)


@faculty_bp.route("/events/create", methods=["GET", "POST"], endpoint="create_event")
@login_required("faculty")
def create_event():
    """Create a new event with category, hours, and capacity limit."""
    if request.method == "POST":
        _validate_csrf()
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "Workshop").strip()
        event_date = request.form.get("date", "").strip()
        start_time = request.form.get("start_time", "").strip()
        end_time = request.form.get("end_time", "").strip()
        venue = request.form.get("venue", "").strip()
        pcd_hours_raw = request.form.get("pcd_hours", "").strip()
        capacity_raw = request.form.get("capacity", "60").strip()

        if not name:
            flash("Event name is required.", "warning")
            return render_template("create_event.html")

        if not event_date or not valid_date(event_date):
            flash("Please enter a valid event date (YYYY-MM-DD).", "warning")
            return render_template("create_event.html")

        if not valid_time(start_time) or not valid_time(end_time):
            flash("Please enter valid start and end times (HH:MM).", "warning")
            return render_template("create_event.html")

        if not venue:
            flash("Event venue is required.", "warning")
            return render_template("create_event.html")

        try:
            pcd_hours = int(pcd_hours_raw)
            if pcd_hours <= 0:
                raise ValueError
        except (TypeError, ValueError):
            flash("PCD hours must be a positive integer.", "warning")
            return render_template("create_event.html")

        try:
            capacity = int(capacity_raw)
            if capacity < 0:
                raise ValueError
        except (TypeError, ValueError):
            flash("Capacity must be zero (unlimited) or a positive integer.", "warning")
            return render_template("create_event.html")

        db = get_db()
        try:
            cur = db.execute(
                """
                INSERT INTO events (faculty_id, name, description, category, event_date, start_time, end_time, venue, pcd_hours, capacity)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (g.user["id"], name, description, category, event_date, start_time, end_time, venue, pcd_hours, capacity),
            )
            event_id = cur.lastrowid
            db.commit()
            log_audit("EVENT_CREATED", f"Created event '{name}' ({category}, {pcd_hours} hrs, cap: {capacity})", db=db)
            flash(f"Event '{name}' created successfully!", "success")
            return redirect(url_for("faculty.faculty_events"))
        except Exception as e:
            db.rollback()
            logger.exception("Error creating event: %s", e)
            flash("Unable to create event due to a database error. Please verify your inputs and try again.", "danger")

    return render_template("create_event.html")


@faculty_bp.route("/events/edit/<int:event_id>", methods=["GET", "POST"], endpoint="edit_event")
@login_required("faculty")
def edit_event(event_id):
    """Edit existing event specification, including capacity."""
    db = get_db()
    event = get_event(event_id)

    if not event:
        flash("Event not found.", "warning")
        return redirect(url_for("faculty.faculty_events"))

    # Ownership check: only event creator (or admin) can edit
    if event["faculty_id"] != g.user["id"] and g.user["role"] != "admin":
        flash("You are not authorized to edit this event.", "danger")
        return redirect(url_for("faculty.faculty_events"))

    if request.method == "POST":
        _validate_csrf()
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "Workshop").strip()
        event_date = request.form.get("date", "").strip()
        start_time = request.form.get("start_time", "").strip()
        end_time = request.form.get("end_time", "").strip()
        venue = request.form.get("venue", "").strip()
        pcd_hours_raw = request.form.get("pcd_hours", "").strip()
        capacity_raw = request.form.get("capacity", "60").strip()

        if not name or not venue or not valid_date(event_date) or not valid_time(start_time) or not valid_time(end_time):
            flash("Please fill in all event details correctly.", "warning")
            return render_template("edit_event.html", event=event)

        try:
            pcd_hours = int(pcd_hours_raw)
            if pcd_hours <= 0:
                raise ValueError
        except (TypeError, ValueError):
            flash("PCD hours must be a positive integer.", "warning")
            return render_template("edit_event.html", event=event)

        try:
            capacity = int(capacity_raw)
            if capacity < 0:
                raise ValueError
        except (TypeError, ValueError):
            flash("Capacity must be zero or a positive integer.", "warning")
            return render_template("edit_event.html", event=event)

        try:
            db.execute(
                """
                UPDATE events
                SET name = ?, description = ?, category = ?, event_date = ?, start_time = ?, end_time = ?, venue = ?, pcd_hours = ?, capacity = ?
                WHERE id = ?
                """,
                (name, description, category, event_date, start_time, end_time, venue, pcd_hours, capacity, event_id),
            )
            db.commit()
            log_audit("EVENT_UPDATED", f"Updated event '{name}' (id={event_id})", db=db)
            flash(f"Event '{name}' updated successfully!", "success")
            return redirect(url_for("faculty.faculty_events"))
        except Exception as e:
            db.rollback()
            logger.exception("Error updating event: %s", e)
            flash("Unable to update event. Please verify your entries and try again.", "danger")

    return render_template("edit_event.html", event=event)


@faculty_bp.route("/events/delete/<int:event_id>", methods=["POST"], endpoint="delete_event")
@login_required("faculty")
def delete_event(event_id):
    """Delete an event."""
    db = get_db()
    event = get_event(event_id)

    if event is None:
        flash("Event not found.", "warning")
        return redirect(url_for("faculty.faculty_events"))

    # Ownership check
    if event["faculty_id"] != g.user["id"] and g.user["role"] != "admin":
        flash("You are not authorized to delete this event.", "danger")
        return redirect(url_for("faculty.faculty_events"))

    _validate_csrf()

    try:
        # Students whose approved hours disappear when the event cascades away
        affected = [
            r["student_id"]
            for r in db.execute(
                "SELECT DISTINCT student_id FROM pcd_records WHERE event_id = ?", (event_id,)
            ).fetchall()
        ]
        db.execute("DELETE FROM events WHERE id = ?", (event_id,))
        for sid in affected:
            recalc_student_pcd(sid, db)
        db.commit()
        log_audit("EVENT_DELETED", f"Deleted event '{event['name']}' (id={event_id})", db=db)
        flash(f"Event '{event['name']}' deleted successfully.", "success")
    except Exception as e:
        db.rollback()
        logger.exception("Error deleting event: %s", e)
        flash("Unable to delete event. Please try again.", "danger")

    return redirect(url_for("faculty.faculty_events"))


@faculty_bp.route("/events/<int:event_id>/attendees", endpoint="event_attendees")
@login_required("faculty")
def event_attendees(event_id):
    """Manage event attendees and mark attendance."""
    db = get_db()
    event = get_event(event_id)

    if not event:
        flash("Event not found.", "danger")
        return redirect(url_for("faculty.faculty_events"))

    attendees = db.execute(
        """
        SELECT 
            r.id AS reg_id,
            r.status AS reg_status,
            s.user_id AS student_id,
            s.name AS student_name,
            u.username AS roll_no,
            s.department,
            s.academic_year,
            s.cumulative_pcd,
            p.status AS pcd_status,
            p.id AS pcd_id
        FROM registrations r
        JOIN students s ON r.student_id = s.user_id
        JOIN users u ON s.user_id = u.id
        LEFT JOIN pcd_records p ON p.event_id = r.event_id AND p.student_id = r.student_id
        WHERE r.event_id = ?
        ORDER BY s.academic_year DESC, s.name ASC
        """,
        (event_id,),
    ).fetchall()

    return render_template("event_attendees.html", event=event, attendees=attendees)


@faculty_bp.route("/events/<int:event_id>/attendance/toggle/<int:student_id>", methods=["POST"], endpoint="toggle_attendance")
@login_required("faculty")
def toggle_attendance(event_id, student_id):
    """
    Toggle attendance between 'attended' and 'registered'.
    CRITICAL FIX (Issue 2):
    1. Deliberately rejected records are NEVER overridden.
    2. Un-toggling attendance NEVER sets manually approved records back to 'pending'.
    """
    _validate_csrf()
    db = get_db()

    # Ownership check
    event_check = get_event(event_id)
    if not event_check or (event_check["faculty_id"] != g.user["id"] and g.user["role"] != "admin"):
        flash("You are not authorized to manage attendance for this event.", "danger")
        return redirect(url_for("faculty.faculty_events"))

    reg = db.execute(
        "SELECT * FROM registrations WHERE event_id = ? AND student_id = ?",
        (event_id, student_id),
    ).fetchone()

    if not reg:
        flash("Registration not found.", "warning")
        return redirect(url_for("faculty.event_attendees", event_id=event_id))

    new_status = "registered" if reg["status"] == "attended" else "attended"

    try:
        db.execute(
            "UPDATE registrations SET status = ? WHERE id = ?",
            (new_status, reg["id"]),
        )

        pcd = db.execute(
            "SELECT * FROM pcd_records WHERE student_id = ? AND event_id = ?",
            (student_id, event_id),
        ).fetchone()

        if new_status == "attended":
            # Marking as attended
            if pcd:
                # ONLY approve if pending. If rejected, preserve rejection!
                if pcd["status"] == "pending":
                    db.execute(
                        "UPDATE pcd_records SET status = 'approved', approval_source = 'roster' WHERE id = ?",
                        (pcd["id"],),
                    )
            else:
                # No PCD record exists yet; create and approve via roster
                db.execute(
                    """
                    INSERT INTO pcd_records (student_id, event_id, hours, status, remarks, approval_source)
                    VALUES (?, ?, ?, 'approved', 'Directly verified by faculty via attendance roster.', 'roster')
                    """,
                    (student_id, event_id, event_check["pcd_hours"]),
                )
        else:
            # Un-toggling attendance (attended -> registered)
            # CRITICAL FIX: If the record was manually approved in the review queue, DO NOT set to pending!
            if pcd and pcd["status"] == "approved":
                approval_src = pcd["approval_source"] if "approval_source" in pcd.keys() else "claim"
                # If auto-granted via roster or batch, revert or remove
                if approval_src in ("roster", "batch"):
                    if pcd["remarks"] in (
                        "Directly verified by faculty via attendance roster.",
                        "Batch attendance verification by faculty.",
                    ):
                        db.execute("DELETE FROM pcd_records WHERE id = ?", (pcd["id"],))
                    else:
                        db.execute("UPDATE pcd_records SET status = 'pending' WHERE id = ?", (pcd["id"],))
                # If approval_source == 'manual': Student claim was manually vetted by faculty. Keep approved!

        db.commit()
        # Recalculate student hours from single source of truth
        recalc_student_pcd(student_id, db)
        db.commit()

        log_audit(
            "ATTENDANCE_TOGGLED",
            f"Attendance for student_id={student_id} on event_id={event_id} changed to '{new_status}'",
            db=db,
        )
        flash(f"Attendance status updated to '{new_status}'.", "success")

    except Exception as e:
        db.rollback()
        logger.exception("Unable to update attendance: %s", e)
        flash("Unable to update attendance at this time. Please try again.", "danger")

    return redirect(url_for("faculty.event_attendees", event_id=event_id))


@faculty_bp.route("/events/<int:event_id>/attendance/mark-all", methods=["POST"], endpoint="mark_all_attended")
@login_required("faculty")
def mark_all_attended(event_id):
    """
    Mark all registered students for an event as attended.
    CRITICAL FIX (Issue 2):
    Deliberately rejected PCD records must NOT be approved!
    """
    _validate_csrf()
    db = get_db()
    event = get_event(event_id)

    if not event:
        flash("Event not found.", "danger")
        return redirect(url_for("faculty.faculty_events"))

    # Ownership check
    if event["faculty_id"] != g.user["id"] and g.user["role"] != "admin":
        flash("You are not authorized to manage attendance for this event.", "danger")
        return redirect(url_for("faculty.faculty_events"))

    try:
        registrations = db.execute(
            "SELECT student_id FROM registrations WHERE event_id = ? AND status = 'registered'",
            (event_id,),
        ).fetchall()

        affected_students = []
        for r in registrations:
            sid = r["student_id"]
            db.execute(
                "UPDATE registrations SET status = 'attended' WHERE event_id = ? AND student_id = ?",
                (event_id, sid),
            )

            pcd = db.execute(
                "SELECT * FROM pcd_records WHERE student_id = ? AND event_id = ?",
                (sid, event_id),
            ).fetchone()

            if pcd:
                # CRITICAL FIX: Only approve if status is 'pending'!
                # If status is 'rejected', DO NOT TOUCH IT!
                if pcd["status"] == "pending":
                    db.execute(
                        """
                        UPDATE pcd_records 
                        SET status = 'approved', approval_source = 'batch',
                            remarks = CASE WHEN remarks = '' THEN 'Batch attendance verification by faculty.' ELSE remarks END
                        WHERE id = ?
                        """,
                        (pcd["id"],),
                    )
            else:
                # No record existed; create approved batch attendance record
                db.execute(
                    """
                    INSERT INTO pcd_records (student_id, event_id, hours, status, remarks, approval_source)
                    VALUES (?, ?, ?, 'approved', 'Batch attendance verification by faculty.', 'batch')
                    """,
                    (sid, event_id, event["pcd_hours"]),
                )
            affected_students.append(sid)

        db.commit()

        # Recalculate each affected student from source of truth
        for sid in affected_students:
            recalc_student_pcd(sid, db)
        db.commit()

        log_audit(
            "BATCH_ATTENDANCE_MARKED",
            f"Marked {len(affected_students)} attendees as attended for event '{event['name']}'",
            db=db,
        )
        flash(f"All students marked attended and credited {event['pcd_hours']} PCD hours (rejected claims were preserved).", "success")

    except Exception as e:
        db.rollback()
        logger.exception("Error marking batch attendance: %s", e)
        flash("Unable to mark batch attendance. Please try again.", "danger")

    return redirect(url_for("faculty.event_attendees", event_id=event_id))


@faculty_bp.route("/requests", endpoint="faculty_requests")
@login_required("faculty")
def faculty_requests():
    """Faculty review desk for PCD claims and OD sanction requests."""
    db = get_db()

    pcd_reqs = db.execute(
        """
        SELECT 
            p.*,
            s.name AS student_name,
            u.username AS student_id_str,
            s.department,
            s.cumulative_pcd,
            e.name AS event_name,
            e.event_date,
            e.venue
        FROM pcd_records p
        JOIN students s ON p.student_id = s.user_id
        JOIN users u ON s.user_id = u.id
        JOIN events e ON p.event_id = e.id
        WHERE p.status = 'pending'
        ORDER BY p.id DESC
        """
    ).fetchall()

    od_reqs = db.execute(
        """
        SELECT 
            o.*,
            s.name AS student_name,
            u.username AS student_id_str,
            s.department,
            e.name AS event_name,
            e.event_date,
            e.start_time,
            e.end_time,
            e.venue
        FROM od_requests o
        JOIN students s ON o.student_id = s.user_id
        JOIN users u ON s.user_id = u.id
        JOIN events e ON o.event_id = e.id
        WHERE o.status = 'pending'
        ORDER BY o.id DESC
        """
    ).fetchall()

    history_pcd = db.execute(
        """
        SELECT 
            p.*, s.name AS student_name, u.username AS student_id_str, e.name AS event_name, e.event_date
        FROM pcd_records p
        JOIN students s ON p.student_id = s.user_id
        JOIN users u ON s.user_id = u.id
        JOIN events e ON p.event_id = e.id
        WHERE p.status != 'pending'
        ORDER BY p.id DESC
        LIMIT 10
        """
    ).fetchall()

    history_od = db.execute(
        """
        SELECT 
            o.*, s.name AS student_name, u.username AS student_id_str, e.name AS event_name, e.event_date
        FROM od_requests o
        JOIN students s ON o.student_id = s.user_id
        JOIN users u ON s.user_id = u.id
        JOIN events e ON o.event_id = e.id
        WHERE o.status != 'pending'
        ORDER BY o.id DESC
        LIMIT 10
        """
    ).fetchall()

    return render_template(
        "faculty_requests.html",
        pcd_reqs=pcd_reqs,
        od_reqs=od_reqs,
        history_pcd=history_pcd,
        history_od=history_od,
    )


@faculty_bp.route("/requests/pcd/<int:req_id>/<action>", methods=["POST"], endpoint="handle_pcd")
@login_required("faculty")
def handle_pcd(req_id, action):
    """Approve or reject student PCD hours claim."""
    _validate_csrf()
    if action not in ("approve", "reject"):
        flash("Invalid request action.", "danger")
        return redirect(url_for("faculty.faculty_requests"))

    db = get_db()
    pcd_request = db.execute("SELECT * FROM pcd_records WHERE id = ?", (req_id,)).fetchone()

    if pcd_request is None:
        flash("PCD request not found.", "warning")
        return redirect(url_for("faculty.faculty_requests"))

    if pcd_request["status"] != "pending":
        flash("This PCD request has already been processed.", "warning")
        return redirect(url_for("faculty.faculty_requests"))

    # Ownership check
    ev = get_event(pcd_request["event_id"])
    if ev and ev["faculty_id"] != g.user["id"] and g.user["role"] != "admin":
        flash("You are not authorized to process this PCD request.", "danger")
        return redirect(url_for("faculty.faculty_requests"))

    new_status = "approved" if action == "approve" else "rejected"
    remarks = request.form.get("remarks", "").strip()

    try:
        # Mark with approval_source = 'manual' so un-toggling attendance won't reset it
        db.execute(
            "UPDATE pcd_records SET status = ?, remarks = ?, approval_source = 'manual' WHERE id = ?",
            (new_status, remarks, req_id),
        )

        if new_status == "approved":
            db.execute(
                """
                UPDATE registrations SET status = 'attended'
                WHERE student_id = ? AND event_id = ?
                """,
                (pcd_request["student_id"], pcd_request["event_id"]),
            )

        db.commit()
        recalc_student_pcd(pcd_request["student_id"], db)
        db.commit()

        log_audit(
            f"PCD_CLAIM_{new_status.upper()}",
            f"PCD claim #{req_id} ({pcd_request['hours']} hrs) {new_status} by faculty",
            db=db,
        )
        flash(
            f"PCD claim of {pcd_request['hours']} hours {new_status}.",
            "success" if new_status == "approved" else "warning",
        )
    except Exception as e:
        db.rollback()
        logger.exception("Unable to process PCD request: %s", e)
        flash("Unable to process PCD request. Please try again.", "danger")

    return redirect(url_for("faculty.faculty_requests"))


@faculty_bp.route("/requests/od/<int:req_id>/<action>", methods=["POST"], endpoint="handle_od")
@login_required("faculty")
def handle_od(req_id, action):
    """Approve or reject On-Duty sanction request."""
    _validate_csrf()
    if action not in ("approve", "reject"):
        flash("Invalid request action.", "danger")
        return redirect(url_for("faculty.faculty_requests"))

    db = get_db()
    od_request = db.execute("SELECT * FROM od_requests WHERE id = ?", (req_id,)).fetchone()

    if od_request is None:
        flash("OD request not found.", "warning")
        return redirect(url_for("faculty.faculty_requests"))

    if od_request["status"] != "pending":
        flash("This OD request has already been processed.", "warning")
        return redirect(url_for("faculty.faculty_requests"))

    # Ownership check
    ev = get_event(od_request["event_id"])
    if ev and ev["faculty_id"] != g.user["id"] and g.user["role"] != "admin":
        flash("You are not authorized to process this OD request.", "danger")
        return redirect(url_for("faculty.faculty_requests"))

    new_status = "approved" if action == "approve" else "rejected"
    remarks = request.form.get("remarks", "").strip()

    try:
        db.execute(
            "UPDATE od_requests SET status = ?, remarks = ? WHERE id = ?",
            (new_status, remarks, req_id),
        )
        db.commit()
        log_audit(f"OD_REQUEST_{new_status.upper()}", f"OD request #{req_id} {new_status}", db=db)
        flash(f"OD request {new_status}.", "success" if new_status == "approved" else "warning")
    except Exception as e:
        db.rollback()
        logger.exception("Unable to process OD request: %s", e)
        flash("Unable to process OD request. Please try again.", "danger")

    return redirect(url_for("faculty.faculty_requests"))
