import os
import tempfile
import pytest
from app import create_app
from app.db import init_db, get_db, resync_all_students_pcd


@pytest.fixture
def app():
    """Create and configure a fresh Flask application with an isolated temporary database."""
    db_fd, db_path = tempfile.mkstemp(suffix=".db")

    test_config = {
        "TESTING": True,
        "DATABASE": db_path,
        "SECRET_KEY": "test_secret_key_fixed_for_test_runner",
        "DEBUG": True,
    }

    app = create_app(test_config)

    with app.app_context():
        init_db(db_path)
        resync_all_students_pcd(get_db(db_path))

    yield app

    # Cleanup temporary test database file
    os.close(db_fd)
    if os.path.exists(db_path):
        os.remove(db_path)


@pytest.fixture
def client(app):
    """Test client for HTTP requests."""
    return app.test_client()


@pytest.fixture
def runner(app):
    """CLI runner for command testing."""
    return app.test_cli_runner()


class AuthActions:
    """Helper class to streamline authentication in test routines."""

    def __init__(self, client):
        self._client = client

    def get_csrf(self):
        """Fetch a valid session CSRF token."""
        with self._client.session_transaction() as sess:
            if "csrf_token" not in sess:
                sess["csrf_token"] = "test_csrf_token_fixed"
            return sess["csrf_token"]

    def login(self, username="STU001", password="student123"):
        csrf = self.get_csrf()
        return self._client.post(
            "/login",
            data={"username": username, "password": password, "csrf_token": csrf},
            follow_redirects=True,
        )

    def login_faculty(self, username="FAC001", password="faculty123"):
        csrf = self.get_csrf()
        return self._client.post(
            "/login",
            data={"username": username, "password": password, "csrf_token": csrf},
            follow_redirects=True,
        )

    def login_admin(self, username="ADMIN001", password="Admin@12345"):
        csrf = self.get_csrf()
        return self._client.post(
            "/login",
            data={"username": username, "password": password, "csrf_token": csrf},
            follow_redirects=True,
        )

    def logout(self):
        return self._client.post(
            "/logout", data={"csrf_token": self.get_csrf()}, follow_redirects=True
        )


@pytest.fixture
def auth(client):
    return AuthActions(client)
