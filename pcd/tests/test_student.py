import sqlite3
from app.db import get_db


def test_student_dashboard_overview(client, auth):
    """Test student dashboard renders progress bar and stats accurately."""
    auth.login("STU001", "student123")
    response = client.get("/student/dashboard")
    assert response.status_code == 200
    assert b"John Doe" in response.data
    assert b"62" in response.data  # Seeded hours for STU001


def test_student_events_catalog(client, auth):
    """Test student events catalog renders with pagination."""
    auth.login("STU001", "student123")
    response = client.get("/student/events")
    assert response.status_code == 200
    assert b"Campus Events Catalog" in response.data


def test_event_registration_success(client, auth, app):
    """Test student successfully registers for an upcoming open event."""
    auth.login("STU005", "student123")
    csrf = auth.get_csrf()

    with app.app_context():
        db = get_db()
        cur = db.execute(
            """
            INSERT INTO events (faculty_id, name, description, category, event_date, start_time, end_time, venue, pcd_hours, capacity)
            VALUES (6, 'Upcoming Quantum Computing Seminar', 'Future quantum tech', 'Workshop', '2028-10-15', '10:00', '13:00', 'Main Hall', 4, 100)
            """
        )
        db.commit()
        event_id = cur.lastrowid

    response = client.post(
        f"/student/events/register/{event_id}",
        data={"csrf_token": csrf},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Successfully registered" in response.data


def test_event_registration_past_event_fails(client, auth, app):
    """Verify that student CANNOT register for an event that has already occurred (Issue 4 fix)."""
    auth.login("STU005", "student123")
    csrf = auth.get_csrf()

    with app.app_context():
        db = get_db()
        # Create an event in the past
        cur = db.execute(
            """
            INSERT INTO events (faculty_id, name, description, category, event_date, start_time, end_time, venue, pcd_hours, capacity)
            VALUES (6, 'Past Robotics Seminar 2020', 'Historical seminar', 'Workshop', '2020-01-01', '09:00', '12:00', 'Hall 1', 4, 50)
            """
        )
        db.commit()
        past_event_id = cur.lastrowid

    response = client.post(
        f"/student/events/register/{past_event_id}",
        data={"csrf_token": csrf},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"concluded" in response.data or b"already" in response.data


def test_event_registration_capacity_limit_fails(client, auth, app):
    """Verify that registration is blocked when an event reaches maximum capacity (Issue 4 fix)."""
    auth.login("STU005", "student123")
    csrf = auth.get_csrf()

    with app.app_context():
        db = get_db()
        # Create a tiny event with capacity = 1
        cur = db.execute(
            """
            INSERT INTO events (faculty_id, name, description, category, event_date, start_time, end_time, venue, pcd_hours, capacity)
            VALUES (6, 'Exclusive VIP Tech Masterclass', 'Single seat masterclass', 'Workshop', '2030-01-01', '09:00', '12:00', 'VIP Lab', 4, 1)
            """
        )
        event_id = cur.lastrowid

        # Occupy the single seat with STU001
        db.execute(
            "INSERT INTO registrations (student_id, event_id, status) VALUES (1, ?, 'registered')",
            (event_id,),
        )
        db.commit()

    # Now STU005 tries to register for the full event
    response = client.post(
        f"/student/events/register/{event_id}",
        data={"csrf_token": csrf},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"maximum capacity" in response.data or b"Event Full" in response.data


def test_event_registration_cancel(client, auth, app):
    """Test student cancelling a registered event."""
    auth.login("STU001", "student123")
    csrf = auth.get_csrf()

    # STU001 is registered for AI & Deep Learning Workshop (event_id 2) in seed data
    with app.app_context():
        db = get_db()
        reg = db.execute("SELECT event_id FROM registrations WHERE student_id = 1 AND status = 'registered'").fetchone()
        event_id = reg["event_id"] if reg else 2

    response = client.post(
        f"/student/events/cancel/{event_id}",
        data={"csrf_token": csrf},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"registration cancelled" in response.data


def test_student_certificate_view(client, auth):
    """Test student who completed 80 hours (STU002) can view their completion certificate."""
    auth.login("STU002", "student123")
    response = client.get("/student/certificate")
    assert response.status_code == 200
    assert b"Jane Smith" in response.data
    assert b"Certificate of Personality and Character Development" in response.data or b"SVCE PCD VERIFIED" in response.data
