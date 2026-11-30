import os
import warnings
import pytest
from app.db import get_db, resync_all_students_pcd


def test_resync_startup_integrity(app):
    """
    CRITICAL TEST (Issue 3 fix):
    Verify that cumulative_pcd in students table EXACTLY matches the sum of approved pcd_records,
    both before and after resync, resolving the discrepancy described in Issue 3.
    """
    with app.app_context():
        db = get_db()

        # Check expected baseline seed values
        expected_hours = {
            "STU001": 62,
            "STU002": 80,
            "STU003": 95,
            "STU004": 35,
            "STU005": 10,
        }

        # 1. Verify before manual resync
        for username, expected in expected_hours.items():
            stu = db.execute(
                "SELECT s.cumulative_pcd, s.user_id FROM students s JOIN users u ON s.user_id = u.id WHERE u.username = ?",
                (username,),
            ).fetchone()
            assert stu["cumulative_pcd"] == expected, f"Seed cumulative_pcd mismatch for {username}"

            # Check that actual approved records match expected
            rec_sum = db.execute(
                "SELECT COALESCE(SUM(hours), 0) FROM pcd_records WHERE student_id = ? AND status = 'approved'",
                (stu["user_id"],),
            ).fetchone()[0]
            assert rec_sum == expected, f"Records sum mismatch for {username}: got {rec_sum}, expected {expected}"

        # 2. Run resync
        resync_all_students_pcd(db)

        # 3. Verify after resync: values MUST NOT change or drift
        for username, expected in expected_hours.items():
            stu = db.execute(
                "SELECT s.cumulative_pcd FROM students s JOIN users u ON s.user_id = u.id WHERE u.username = ?",
                (username,),
            ).fetchone()
            assert stu["cumulative_pcd"] == expected, f"Post-resync cumulative_pcd drift for {username}"


def test_secret_key_random_fallback_warning(monkeypatch):
    """
    CRITICAL TEST (Issue 1 fix):
    Verify that when SECRET_KEY is not set in the environment, app.config generates
    a cryptographically secure random key AND emits a UserWarning regarding restart reset.
    """
    import importlib
    monkeypatch.delenv("SECRET_KEY", raising=False)

    with pytest.warns(UserWarning, match="SECRET_KEY environment variable not set") as record:
        import app.config as cfg
        importlib.reload(cfg)
        assert cfg.SECRET_KEY is not None
        assert len(cfg.SECRET_KEY) >= 32
        assert cfg.SECRET_KEY != "svce_pcd_portal_session_key_2026_institutional"
