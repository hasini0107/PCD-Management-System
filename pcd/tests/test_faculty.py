from app.db import get_db


def test_faculty_dashboard(client, auth):
    """Test faculty dashboard displays stats and at-risk students."""
    auth.login_faculty("FAC001", "faculty123")
    response = client.get("/faculty/dashboard")
    assert response.status_code == 200
    assert b"Faculty Dashboard" in response.data or b"Faculty Coordinator" in response.data
    assert b"Dr. Alan Turing" in response.data


def test_create_event_with_capacity(client, auth, app):
    """Test faculty publishing an event with category, hours, and capacity."""
    auth.login_faculty("FAC001", "faculty123")
    csrf = auth.get_csrf()

    response = client.post(
        "/faculty/events/create",
        data={
            "name": "Cloud Native Kubernetes Bootcamp",
            "category": "Workshop",
            "date": "2027-04-10",
            "start_time": "09:00",
            "end_time": "17:00",
            "venue": "Cloud Computing Center",
            "pcd_hours": "8",
            "capacity": "75",
            "description": "Hands-on microservices container orchestration.",
            "csrf_token": csrf,
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Cloud Native Kubernetes Bootcamp" in response.data

    with app.app_context():
        db = get_db()
        ev = db.execute("SELECT * FROM events WHERE name = 'Cloud Native Kubernetes Bootcamp'").fetchone()
        assert ev is not None
        assert ev["pcd_hours"] == 8
        assert ev["capacity"] == 75


def test_mark_all_attended_preserves_deliberate_rejections(client, auth, app):
    """
    CRITICAL FIX TEST (Issue 2):
    Verify that mark_all_attended does NOT override deliberately rejected PCD records.
    """
    auth.login_faculty("FAC001", "faculty123")
    csrf = auth.get_csrf()

    # Step 1: Set up a student with a deliberately rejected PCD record on an event
    with app.app_context():
        db = get_db()
        # Create an event owned by FAC001 (user_id 6)
        cur = db.execute(
            """
            INSERT INTO events (faculty_id, name, description, category, event_date, start_time, end_time, venue, pcd_hours, capacity)
            VALUES (6, 'Strict Exam Seminar', 'Strict evaluation', 'Workshop', '2026-11-20', '09:00', '12:00', 'Auditorium', 4, 50)
            """
        )
        event_id = cur.lastrowid

        # Register STU004 (user_id 4)
        db.execute(
            "INSERT INTO registrations (student_id, event_id, status) VALUES (4, ?, 'registered')",
            (event_id,),
        )

        # Deliberately reject STU004's PCD claim with faculty remarks
        db.execute(
            """
            INSERT INTO pcd_records (student_id, event_id, hours, status, remarks, approval_source)
            VALUES (4, ?, 4, 'rejected', 'Did not submit required practical assignment.', 'manual')
            """,
            (event_id,),
        )
        db.commit()

    # Step 2: Faculty runs batch attendance (mark_all_attended)
    response = client.post(
        f"/faculty/events/{event_id}/attendance/mark-all",
        data={"csrf_token": csrf},
        follow_redirects=True,
    )
    assert response.status_code == 200

    # Step 3: Verify that STU004's registration was marked attended,
    # BUT their rejected PCD record REMAINS 'rejected'!
    with app.app_context():
        db = get_db()
        pcd = db.execute(
            "SELECT status, remarks FROM pcd_records WHERE student_id = 4 AND event_id = ?",
            (event_id,),
        ).fetchone()
        assert pcd["status"] == "rejected", "FAILED: mark_all_attended flipped a rejected claim to approved!"
        assert "Did not submit" in pcd["remarks"]


def test_toggle_attendance_preserves_manually_approved_records(client, auth, app):
    """
    CRITICAL FIX TEST (Issue 2):
    Verify that un-toggling attendance does NOT set manually approved records back to 'pending'.
    """
    auth.login_faculty("FAC001", "faculty123")
    csrf = auth.get_csrf()

    with app.app_context():
        db = get_db()
        cur = db.execute(
            """
            INSERT INTO events (faculty_id, name, description, category, event_date, start_time, end_time, venue, pcd_hours, capacity)
            VALUES (6, 'Special Research Colloquium', 'Research papers', 'Technical Symposium', '2026-11-22', '10:00', '16:00', 'Conf Hall', 6, 50)
            """
        )
        event_id = cur.lastrowid

        # STU005 (user_id 5) is registered and attended
        db.execute(
            "INSERT INTO registrations (student_id, event_id, status) VALUES (5, ?, 'attended')",
            (event_id,),
        )

        # Claim was manually approved by faculty in review queue (approval_source = 'manual')
        db.execute(
            """
            INSERT INTO pcd_records (student_id, event_id, hours, status, remarks, approval_source)
            VALUES (5, ?, 6, 'approved', 'Manually verified research paper publication.', 'manual')
            """,
            (event_id,),
        )
        db.commit()

    # Faculty un-toggles attendance (attended -> registered)
    response = client.post(
        f"/faculty/events/{event_id}/attendance/toggle/5",
        data={"csrf_token": csrf},
        follow_redirects=True,
    )
    assert response.status_code == 200

    # Verify that the manually approved record is STILL approved!
    with app.app_context():
        db = get_db()
        pcd = db.execute(
            "SELECT status, remarks FROM pcd_records WHERE student_id = 5 AND event_id = ?",
            (event_id,),
        ).fetchone()
        assert pcd["status"] == "approved", "FAILED: Un-toggling attendance reset a manually approved claim to pending!"


def test_export_students_csv(client, auth):
    """Test exporting student directory to CSV format."""
    auth.login_faculty("FAC001", "faculty123")
    response = client.get("/faculty/students/export")
    assert response.status_code == 200
    assert response.mimetype == "text/csv"
    assert b"Roll No,Student Name,Department" in response.data
    assert b"STU001,John Doe" in response.data
