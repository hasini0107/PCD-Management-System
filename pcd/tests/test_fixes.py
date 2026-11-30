"""Regression tests for the integrity / security fixes."""
from app.db import get_db


def _hours(app, username):
    with app.app_context():
        db = get_db()
        uid = db.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()["id"]
        stored = db.execute("SELECT cumulative_pcd FROM students WHERE user_id = ?", (uid,)).fetchone()[0]
        real = db.execute(
            "SELECT COALESCE(SUM(hours),0) FROM pcd_records WHERE student_id = ? AND status = 'approved'",
            (uid,),
        ).fetchone()[0]
        return stored, real


def test_delete_event_recalculates_student_hours(client, auth, app):
    auth.login_faculty()
    csrf = auth.get_csrf()
    with app.app_context():
        ev = get_db().execute("SELECT id FROM events WHERE name = 'National Hackathon 2026'").fetchone()["id"]
    client.post(f"/faculty/events/delete/{ev}", data={"csrf_token": csrf}, follow_redirects=True)
    stored, real = _hours(app, "STU001")
    assert stored == real == 50


def test_seed_has_upcoming_events(app):
    with app.app_context():
        n = get_db().execute("SELECT COUNT(*) FROM events WHERE event_date >= date('now')").fetchone()[0]
    assert n >= 3


def test_pending_od_slip_is_not_issued(client, auth, app):
    auth.login("STU004", "student123")
    with app.app_context():
        oid = get_db().execute("SELECT id FROM od_requests WHERE status = 'pending'").fetchone()["id"]
    r = client.get(f"/student/od/slip/{oid}", follow_redirects=True)
    assert b"SANCTIONED" not in r.data
    assert b"only available for approved" in r.data


def test_approved_od_slip_is_issued(client, auth, app):
    auth.login("STU001", "student123")
    with app.app_context():
        oid = get_db().execute("SELECT id FROM od_requests WHERE status = 'approved'").fetchone()["id"]
    r = client.get(f"/student/od/slip/{oid}")
    assert r.status_code == 200 and b"APPROVED" in r.data


def test_lockout_cannot_be_triggered_from_another_ip(app):
    attacker = app.test_client()
    with attacker.session_transaction() as s:
        s["csrf_token"] = "t"
    for _ in range(6):
        attacker.post("/login", data={"username": "STU002", "password": "bad", "csrf_token": "t"},
                      environ_base={"REMOTE_ADDR": "9.9.9.9"})
    victim = app.test_client()
    with victim.session_transaction() as s:
        s["csrf_token"] = "t"
    r = victim.post("/login", data={"username": "STU002", "password": "student123", "csrf_token": "t"},
                    environ_base={"REMOTE_ADDR": "1.2.3.4"})
    assert r.status_code == 302  # logged in, not 429


def test_register_requires_csrf(client, app):
    r = client.post("/register", data={"username": "NEWSTU", "name": "X", "department": "CS",
                                       "password": "Passw0rd!", "academic_year": "1"})
    assert r.status_code == 200
    with app.app_context():
        assert get_db().execute("SELECT id FROM users WHERE username = 'NEWSTU'").fetchone() is None


def test_logout_get_not_allowed_and_post_requires_csrf(client, auth):
    auth.login("STU001", "student123")
    assert client.get("/logout").status_code == 405
    client.post("/logout", data={})            # missing token: ignored
    assert client.get("/student/dashboard").status_code == 200  # still signed in
