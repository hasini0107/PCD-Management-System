import sqlite3
import os
from datetime import date, timedelta
from flask import g, current_app
from werkzeug.security import generate_password_hash
from app.config import DATABASE, REQUIRED_PCD_HOURS


def get_db(db_path=None):
    """Return an active SQLite database connection with row factory enabled."""
    target_path = db_path
    if not target_path:
        if current_app:
            target_path = current_app.config.get("DATABASE", DATABASE)
        else:
            target_path = DATABASE

    # If within request context, store connection on flask.g
    try:
        if "db" not in g:
            g.db = sqlite3.connect(target_path)
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
        return g.db
    except RuntimeError:
        # Outside of request context (e.g. background task, testing, startup)
        conn = sqlite3.connect(target_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn


def close_db(exception=None):
    """Close the database connection at the end of the request."""
    try:
        db = g.pop("db", None)
        if db is not None:
            db.close()
    except RuntimeError:
        pass


def ensure_schema_updates(db):
    """Apply non-destructive schema migrations and ensure tables/columns exist."""
    # Check events table columns
    event_cols = [c[1] for c in db.execute("PRAGMA table_info(events)").fetchall()]
    if event_cols:
        if "category" not in event_cols:
            db.execute("ALTER TABLE events ADD COLUMN category TEXT DEFAULT 'Workshop'")
        if "capacity" not in event_cols:
            db.execute("ALTER TABLE events ADD COLUMN capacity INTEGER DEFAULT 60")

    # Check pcd_records columns
    pcd_cols = [c[1] for c in db.execute("PRAGMA table_info(pcd_records)").fetchall()]
    if pcd_cols:
        if "remarks" not in pcd_cols:
            db.execute("ALTER TABLE pcd_records ADD COLUMN remarks TEXT DEFAULT ''")
        if "approval_source" not in pcd_cols:
            db.execute("ALTER TABLE pcd_records ADD COLUMN approval_source TEXT DEFAULT 'claim'")

    # Check od_requests columns
    od_cols = [c[1] for c in db.execute("PRAGMA table_info(od_requests)").fetchall()]
    if od_cols:
        if "remarks" not in od_cols:
            db.execute("ALTER TABLE od_requests ADD COLUMN remarks TEXT DEFAULT ''")

    # Ensure audit_logs table exists
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            role TEXT,
            action TEXT NOT NULL,
            details TEXT DEFAULT '',
            ip_address TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    # Ensure login_attempts table exists for distributed rate limiting
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS login_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ip_address TEXT,
            username TEXT,
            attempt_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            success INTEGER DEFAULT 0
        )
        """
    )

    # Ensure default admin account exists
    admin_exists = db.execute("SELECT id FROM users WHERE username = 'ADMIN001'").fetchone()
    if not admin_exists:
        db.execute(
            "INSERT INTO users (username, password_hash, role) VALUES ('ADMIN001', ?, 'admin')",
            (generate_password_hash("Admin@12345"),),
        )

    # Index for fast rate limiting lookups
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_login_attempts_lookup ON login_attempts(username, ip_address, attempt_time)"
    )
    db.commit()


def init_db(db_path=None):
    """Create database tables and seed baseline demo data if empty."""
    target_path = db_path or (current_app.config.get("DATABASE") if current_app else DATABASE)
    db = sqlite3.connect(target_path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")

    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('student', 'faculty', 'admin'))
        );

        CREATE TABLE IF NOT EXISTS students (
            user_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            department TEXT NOT NULL,
            academic_year INTEGER NOT NULL,
            cumulative_pcd INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS faculty (
            user_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            department TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            faculty_id INTEGER,
            name TEXT NOT NULL,
            description TEXT DEFAULT '',
            category TEXT DEFAULT 'Workshop',
            event_date TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            venue TEXT NOT NULL,
            pcd_hours INTEGER NOT NULL CHECK(pcd_hours > 0),
            capacity INTEGER DEFAULT 60,
            FOREIGN KEY(faculty_id) REFERENCES faculty(user_id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS registrations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            event_id INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'registered'
                CHECK(status IN ('registered', 'attended', 'cancelled')),
            FOREIGN KEY(student_id) REFERENCES students(user_id) ON DELETE CASCADE,
            FOREIGN KEY(event_id) REFERENCES events(id) ON DELETE CASCADE,
            UNIQUE(student_id, event_id)
        );

        CREATE TABLE IF NOT EXISTS pcd_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            event_id INTEGER NOT NULL,
            hours INTEGER NOT NULL CHECK(hours > 0),
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK(status IN ('pending', 'approved', 'rejected')),
            remarks TEXT DEFAULT '',
            approval_source TEXT DEFAULT 'claim',
            FOREIGN KEY(student_id) REFERENCES students(user_id) ON DELETE CASCADE,
            FOREIGN KEY(event_id) REFERENCES events(id) ON DELETE CASCADE,
            UNIQUE(student_id, event_id)
        );

        CREATE TABLE IF NOT EXISTS od_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            event_id INTEGER NOT NULL,
            request_date TEXT NOT NULL,
            reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK(status IN ('pending', 'approved', 'rejected')),
            remarks TEXT DEFAULT '',
            FOREIGN KEY(student_id) REFERENCES students(user_id) ON DELETE CASCADE,
            FOREIGN KEY(event_id) REFERENCES events(id) ON DELETE CASCADE,
            UNIQUE(student_id, event_id)
        );

        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            role TEXT,
            action TEXT NOT NULL,
            details TEXT DEFAULT '',
            ip_address TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS login_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ip_address TEXT,
            username TEXT,
            attempt_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            success INTEGER DEFAULT 0
        );

        CREATE INDEX IF NOT EXISTS idx_events_date ON events(event_date);
        CREATE INDEX IF NOT EXISTS idx_reg_student ON registrations(student_id);
        CREATE INDEX IF NOT EXISTS idx_pcd_student ON pcd_records(student_id);
        CREATE INDEX IF NOT EXISTS idx_od_student ON od_requests(student_id);
        CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs(created_at);
        """
    )

    # Seed demo data if database users has no students
    student_count = db.execute("SELECT COUNT(*) FROM users WHERE role = 'student'").fetchone()[0]
    if student_count == 0:
        _seed_demo_data(db)

    ensure_schema_updates(db)

    db.commit()
    db.close()


def _rel(days: int) -> str:
    """Date string relative to today (negative = past, positive = upcoming)."""
    return (date.today() + timedelta(days=days)).strftime("%Y-%m-%d")


def _seed_demo_data(db):
    """Seed comprehensive, coherent demo data where hours strictly match records."""
    users = [
        ("STU001", generate_password_hash("student123"), "student"),
        ("STU002", generate_password_hash("student123"), "student"),
        ("STU003", generate_password_hash("student123"), "student"),
        ("STU004", generate_password_hash("student123"), "student"),
        ("STU005", generate_password_hash("student123"), "student"),
        ("FAC001", generate_password_hash("faculty123"), "faculty"),
        ("ADMIN001", generate_password_hash("Admin@12345"), "admin"),
    ]

    db.executemany("INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)", users)

    student_ids = {}
    for username in ["STU001", "STU002", "STU003", "STU004", "STU005"]:
        row = db.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
        student_ids[username] = row["id"]

    faculty_id = db.execute("SELECT id FROM users WHERE username = 'FAC001'").fetchone()["id"]

    students = [
        (student_ids["STU001"], "John Doe", "Computer Science & Engg", 4, 62),
        (student_ids["STU002"], "Jane Smith", "Information Technology", 4, 80),
        (student_ids["STU003"], "Alice Johnson", "Electronics & Comm", 4, 95),
        (student_ids["STU004"], "Bob Brown", "Mechanical Engineering", 2, 35),
        (student_ids["STU005"], "Charlie Davis", "Computer Science & Engg", 1, 10),
    ]

    db.executemany(
        """
        INSERT INTO students (user_id, name, department, academic_year, cumulative_pcd)
        VALUES (?, ?, ?, ?, ?)
        """,
        students,
    )

    db.execute(
        """
        INSERT INTO faculty (user_id, name, department)
        VALUES (?, ?, ?)
        """,
        (faculty_id, "Dr. Alan Turing", "Computer Science & Engg"),
    )

    # 10 diverse events: past accredited events + upcoming registerable events
    events_data = [
        # (id, name, desc, category, date, start, end, venue, pcd_hours, capacity)
        (
            faculty_id,
            "Tech Symposium 2026",
            "Annual university flagship technical symposium with competitive coding & project expo.",
            "Technical Symposium",
            _rel(-45),
            "09:00",
            "17:00",
            "Main Auditorium",
            8,
            120,
        ),
        (
            faculty_id,
            "AI & Deep Learning Workshop",
            "Hands-on workshop building deep neural networks and computer vision models.",
            "Workshop",
            _rel(-38),
            "10:00",
            "13:00",
            "AI Research Lab 1",
            3,
            40,
        ),
        (
            faculty_id,
            "National Hackathon 2026",
            "24-hour rapid product development hackathon with industry mentors.",
            "Hackathon",
            _rel(-30),
            "08:00",
            "08:00",
            "Digital Library Arena",
            12,
            80,
        ),
        (
            faculty_id,
            "Guest Lecture: Cyber Security",
            "Industry keynote on modern enterprise defense and zero-trust architecture.",
            "Guest Lecture",
            _rel(-60),
            "14:00",
            "16:00",
            "Seminar Hall A",
            2,
            100,
        ),
        (
            faculty_id,
            "Robotics & IoT Expo",
            "Showcase of student-built autonomous rovers and IoT sensor networks.",
            "Exhibition",
            _rel(-75),
            "09:00",
            "15:00",
            "Campus Quadrangle",
            6,
            150,
        ),
        (
            faculty_id,
            "Web3 & Distributed Systems Bootcamp",
            "Intensive hands-on training on blockchain protocols and consensus mechanisms.",
            "Workshop",
            _rel(-110),
            "09:00",
            "17:00",
            "Computer Center 2",
            10,
            50,
        ),
        (
            faculty_id,
            "Cloud Architecture Conference",
            "Enterprise cloud scalability patterns, microservices, and Kubernetes orchestration.",
            "Technical Symposium",
            _rel(-140),
            "09:30",
            "16:30",
            "Auditorium B",
            8,
            80,
        ),
        (
            faculty_id,
            "Annual Code-a-Thon",
            "Algorithm optimization, dynamic programming, and data structure competition.",
            "Hackathon",
            _rel(-180),
            "09:00",
            "19:00",
            "Computing Annex",
            10,
            60,
        ),
        (
            faculty_id,
            "Industry Expert Talk on AI Ethics",
            "Responsible AI engineering, governance frameworks, and algorithmic bias mitigation.",
            "Guest Lecture",
            _rel(-215),
            "10:00",
            "16:00",
            "Lecture Hall 3",
            6,
            75,
        ),
        (
            faculty_id,
            "Mobile App Development Intensive",
            "Building responsive cross-platform Flutter and React Native production applications.",
            "Workshop",
            _rel(-260),
            "09:00",
            "18:00",
            "Mobile Lab",
            15,
            45,
        ),
        (
            faculty_id,
            "Open Source Software Sprint",
            "Contributing upstream pull requests to global Linux Foundation and Apache projects.",
            "Hackathon",
            _rel(-300),
            "09:00",
            "18:00",
            "Open Source Hub",
            15,
            50,
        ),
        (
            faculty_id,
            "Public Speaking & Communication Workshop",
            "Interactive session on presentation skills, group discussion and interview communication.",
            "Workshop",
            _rel(7),
            "10:00",
            "13:00",
            "Seminar Hall B",
            3,
            60,
        ),
        (
            faculty_id,
            "Industry Connect Symposium",
            "Talks and panels with industry leaders on emerging technology and career pathways.",
            "Technical Symposium",
            _rel(14),
            "09:30",
            "16:30",
            "Main Auditorium",
            8,
            120,
        ),
        (
            faculty_id,
            "Winter Hack Sprint",
            "12-hour team hackathon building prototypes for campus problem statements.",
            "Hackathon",
            _rel(25),
            "08:00",
            "20:00",
            "Digital Library Arena",
            10,
            80,
        ),
    ]

    db.executemany(
        """
        INSERT INTO events (faculty_id, name, description, category, event_date, start_time, end_time, venue, pcd_hours, capacity)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        events_data,
    )

    event_rows = db.execute("SELECT id, name, pcd_hours FROM events").fetchall()
    events_map = {row["name"]: (row["id"], row["pcd_hours"]) for row in event_rows}

    # Helper mapping for record generation
    # Exact sums needed:
    # STU001 (62 hrs):
    #   Guest Lecture: Cyber Security (2)
    #   Robotics & IoT Expo (6)
    #   Tech Symposium 2026 (8)
    #   Web3 & Distributed Systems Bootcamp (10)
    #   Cloud Architecture Conference (8)
    #   Annual Code-a-Thon (10)
    #   Industry Expert Talk on AI Ethics (6)
    #   National Hackathon 2026 (12)
    #   -> 2 + 6 + 8 + 10 + 8 + 10 + 6 + 12 = 62 hrs!
    #
    # STU002 (80 hrs):
    #   STU001 events (62) + Mobile App Development Intensive (15) + AI & Deep Learning Workshop (3) = 80 hrs!
    #
    # STU003 (95 hrs):
    #   STU002 events (80) + Open Source Software Sprint (15) = 95 hrs!
    #
    # STU004 (35 hrs):
    #   Tech Symposium 2026 (8) + National Hackathon 2026 (12) + Annual Code-a-Thon (10) + AI & Deep Learning Workshop (3) + Cyber Security (2) = 35 hrs!
    #
    # STU005 (10 hrs):
    #   Web3 & Distributed Systems Bootcamp (10) = 10 hrs!

    student_event_plans = {
        "STU001": [
            "Guest Lecture: Cyber Security",
            "Robotics & IoT Expo",
            "Tech Symposium 2026",
            "Web3 & Distributed Systems Bootcamp",
            "Cloud Architecture Conference",
            "Annual Code-a-Thon",
            "Industry Expert Talk on AI Ethics",
            "National Hackathon 2026",
        ],
        "STU002": [
            "Guest Lecture: Cyber Security",
            "Robotics & IoT Expo",
            "Tech Symposium 2026",
            "Web3 & Distributed Systems Bootcamp",
            "Cloud Architecture Conference",
            "Annual Code-a-Thon",
            "Industry Expert Talk on AI Ethics",
            "National Hackathon 2026",
            "Mobile App Development Intensive",
            "AI & Deep Learning Workshop",
        ],
        "STU003": [
            "Guest Lecture: Cyber Security",
            "Robotics & IoT Expo",
            "Tech Symposium 2026",
            "Web3 & Distributed Systems Bootcamp",
            "Cloud Architecture Conference",
            "Annual Code-a-Thon",
            "Industry Expert Talk on AI Ethics",
            "National Hackathon 2026",
            "Mobile App Development Intensive",
            "AI & Deep Learning Workshop",
            "Open Source Software Sprint",
        ],
        "STU004": [
            "Tech Symposium 2026",
            "National Hackathon 2026",
            "Annual Code-a-Thon",
            "AI & Deep Learning Workshop",
            "Guest Lecture: Cyber Security",
        ],
        "STU005": [
            "Web3 & Distributed Systems Bootcamp",
        ],
    }

    registrations = []
    pcd_records = []

    for stu_code, event_names in student_event_plans.items():
        stu_id = student_ids[stu_code]
        for ev_name in event_names:
            ev_id, ev_hrs = events_map[ev_name]
            registrations.append((stu_id, ev_id, "attended"))
            pcd_records.append((stu_id, ev_id, ev_hrs, "approved", "Verified institutional participation.", "roster"))

    # Open registrations for upcoming events (no PCD hours credited yet)
    registrations.append((student_ids["STU001"], events_map["Industry Connect Symposium"][0], "registered"))
    registrations.append((student_ids["STU004"], events_map["Public Speaking & Communication Workshop"][0], "registered"))

    db.executemany("INSERT INTO registrations (student_id, event_id, status) VALUES (?, ?, ?)", registrations)

    db.executemany(
        """
        INSERT INTO pcd_records (student_id, event_id, hours, status, remarks, approval_source)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        pcd_records,
    )

    # Seed On-Duty Requests
    od_requests = [
        (
            student_ids["STU001"],
            events_map["Tech Symposium 2026"][0],
            _rel(-50),
            "Participating in organizing committee and stage coordinator duty.",
            "approved",
            "Recommended and sanctioned.",
        ),
        (
            student_ids["STU004"],
            events_map["Tech Symposium 2026"][0],
            _rel(-3),
            "Volunteering for registration desk and guest relations.",
            "pending",
            "",
        ),
    ]

    db.executemany(
        """
        INSERT INTO od_requests (student_id, event_id, request_date, reason, status, remarks)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        od_requests,
    )

    # Seed initial audit log entries
    audit_entries = [
        (None, "SYSTEM", "system", "SYSTEM_INIT", "Database tables and institutional seed data created.", "127.0.0.1"),
        (faculty_id, "FAC001", "faculty", "EVENT_CREATED", "Published flagship Tech Symposium 2026.", "127.0.0.1"),
    ]
    db.executemany(
        """
        INSERT INTO audit_logs (user_id, username, role, action, details, ip_address)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        audit_entries,
    )


def resync_all_students_pcd(db):
    """
    Recalculate and synchronize all students' cumulative_pcd from approved records.
    Always produces identical results regardless of whether running locally,
    under Gunicorn, or during automated test setup.
    """
    students = db.execute("SELECT user_id FROM students").fetchall()
    for s in students:
        total = db.execute(
            "SELECT COALESCE(SUM(hours), 0) FROM pcd_records WHERE student_id = ? AND status = 'approved'",
            (s["user_id"],),
        ).fetchone()[0]
        db.execute(
            "UPDATE students SET cumulative_pcd = ? WHERE user_id = ?",
            (total, s["user_id"]),
        )
    db.commit()
