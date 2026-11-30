from app.db import get_db


def test_admin_dashboard_access(client, auth):
    """Test admin dashboard renders KPI cards and system oversight."""
    auth.login_admin("ADMIN001", "Admin@12345")
    response = client.get("/admin/dashboard")
    assert response.status_code == 200
    assert b"Administrative Command Center" in response.data
    assert b"Enrolled Undergraduates" in response.data


def test_faculty_provisioning_web_interface(client, auth, app):
    """
    CRITICAL TEST (Issue 6 fix):
    Verify that an administrator can provision a new faculty account directly
    via the web interface (no manual DB insertion required), and that the
    provisioned faculty member can immediately sign in.
    """
    auth.login_admin("ADMIN001", "Admin@12345")
    csrf = auth.get_csrf()

    # Step 1: Admin provisions Dr. Donald Knuth (FAC009)
    response = client.post(
        "/admin/faculty",
        data={
            "username": "FAC009",
            "name": "Dr. Donald Knuth",
            "department": "Computer Science & Engg",
            "password": "Knuth@Professor2026",
            "csrf_token": csrf,
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"FAC009" in response.data
    assert b"Dr. Donald Knuth" in response.data

    # Step 2: Sign out of admin
    auth.logout()

    # Step 3: Sign in with the newly provisioned faculty account
    fac_response = auth.login_faculty("FAC009", "Knuth@Professor2026")
    assert fac_response.status_code == 200
    assert b"Welcome back, FAC009!" in fac_response.data


def test_faculty_provisioning_weak_password_fails(client, auth):
    """Verify that admin cannot provision faculty with a password that violates complexity rules."""
    auth.login_admin("ADMIN001", "Admin@12345")
    csrf = auth.get_csrf()

    response = client.post(
        "/admin/faculty",
        data={
            "username": "FAC010",
            "name": "Dr. Simple Password",
            "department": "Information Technology",
            "password": "simplepassword",  # Weak: no uppercase, no numbers, no symbols
            "csrf_token": csrf,
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Password must contain" in response.data or b"special character" in response.data or b"uppercase" in response.data


def test_audit_logging_recorded(client, auth, app):
    """Verify that key institutional actions are recorded in the audit_logs table (Issue 6 fix)."""
    # Perform a student login
    auth.login("STU001", "student123")
    auth.logout()

    with app.app_context():
        db = get_db()
        logs = db.execute("SELECT * FROM audit_logs WHERE username = 'STU001'").fetchall()
        assert len(logs) > 0
        actions = [log["action"] for log in logs]
        assert "USER_LOGIN_SUCCESS" in actions
        assert "USER_LOGOUT" in actions


def test_admin_user_directory_filter(client, auth):
    """Test admin filtering user directory by role."""
    auth.login_admin("ADMIN001", "Admin@12345")
    response = client.get("/admin/users?role=faculty")
    assert response.status_code == 200
    assert b"FAC001" in response.data
