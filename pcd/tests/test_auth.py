import pytest
from app.auth_utils import validate_password_complexity


def test_login_student_success(client, auth):
    """Test successful student login and redirection to dashboard."""
    response = auth.login("STU001", "student123")
    assert response.status_code == 200
    assert b"Welcome back, STU001!" in response.data
    assert b"Student PCD Progress" in response.data or b"Dashboard" in response.data


def test_login_faculty_success(client, auth):
    """Test successful faculty login and redirection to faculty dashboard."""
    response = auth.login_faculty("FAC001", "faculty123")
    assert response.status_code == 200
    assert b"Welcome back, FAC001!" in response.data
    assert b"Faculty Command Center" in response.data or b"Dashboard" in response.data


def test_login_admin_success(client, auth):
    """Test successful administrator login and redirection to admin dashboard."""
    response = auth.login_admin("ADMIN001", "Admin@12345")
    assert response.status_code == 200
    assert b"Welcome back, ADMIN001!" in response.data
    assert b"Administrative Command Center" in response.data


def test_login_invalid_credentials(client, auth):
    """Test failed login with incorrect password."""
    response = auth.login("STU001", "wrong_password_xyz")
    assert response.status_code == 200
    assert b"Invalid username or password" in response.data


def test_password_complexity_rules():
    """Verify password complexity validator strictly enforces institutional security rules."""
    # Too short
    ok, err = validate_password_complexity("Ab1!")
    assert not ok
    assert "8 characters" in err

    # Missing uppercase
    ok, err = validate_password_complexity("lowercase123!")
    assert not ok
    assert "uppercase" in err

    # Missing lowercase
    ok, err = validate_password_complexity("UPPERCASE123!")
    assert not ok
    assert "lowercase" in err

    # Missing digit
    ok, err = validate_password_complexity("NoDigitsHere!")
    assert not ok
    assert "number" in err

    # Missing special character
    ok, err = validate_password_complexity("NoSpecialChar123")
    assert not ok
    assert "special character" in err

    # Valid strong password
    ok, err = validate_password_complexity("StrongP@ssw0rd")
    assert ok
    assert err == ""


def test_login_rate_limiting(client, auth):
    """Verify that 5 failed login attempts trigger the rate limiting lockout (HTTP 429)."""
    # Trigger 5 failed attempts
    for _ in range(5):
        auth.login("STU001", "wrong_pass")

    # 6th attempt should be blocked by rate limiter
    response = auth.login("STU001", "wrong_pass")
    assert response.status_code == 429
    assert b"Too many failed login attempts" in response.data


def test_logout(client, auth):
    """Test logout flow clears session and redirects to sign in."""
    auth.login("STU001", "student123")
    response = auth.logout()
    assert response.status_code == 200
    assert b"You have been signed out successfully" in response.data


def test_quick_login_debug_mode(client):
    """Test quick-login demo shortcut functions when debug mode is enabled."""
    response = client.get("/quick-login/student", follow_redirects=True)
    assert response.status_code == 200
    assert b"Logged in via quick-login demo" in response.data
