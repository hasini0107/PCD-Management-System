# PCD Management System — SVCE Personality and Character Development (PCD) Cell

An institutional web portal built with **Flask + SQLite** for managing Personality and Character Development (PCD) hours, technical events, attendance rosters, and On-Duty (OD) academic sanction passes at Sri Venkateswara College of Engineering (SVCE).

Students must complete a minimum of **80 PCD hours** through approved activities (symposiums, workshops, hackathons, guest lectures) as a prerequisite for graduation clearance per Academic Regulation Clause 4.2.

---

## Architecture & Production-Ready Engineering (v3.0)

The application has been modularized into a clean Flask package using the **Application Factory pattern** and **Blueprints**, fortified with production-grade security and backed by a comprehensive **34-test automated pytest suite**.

### Key Architectural Fixes & Upgrades:

1. **Secret Key Fallback & Warning**: `app/config.py` reads `SECRET_KEY` from the environment. If unset, it dynamically generates a cryptographically secure random key (`secrets.token_hex(32)`) and raises an explicit `UserWarning` indicating that sessions will reset across server restarts.
2. **Attendance Logic & Rejection Integrity**:
   - `mark_all_attended` exclusively approves records with status `pending`. Records that a faculty member deliberately `rejected` are permanently preserved and never overridden.
   - Un-toggling attendance from `attended` back to `registered` never reverts manually approved student claims to `pending`; it only removes or reverts roster-granted credits.
3. **Universal Startup DB Init & Resync**:
   - `init_db()` and `resync_all_students_pcd()` are executed inside the application factory `create_app()`. Whether launched via `python app.py`, `flask run`, `pytest`, or WSGI servers like Gunicorn (`gunicorn -w 4 -b 0.0.0.0:8000 "app:app"`), the schema and tables are guaranteed to initialize and synchronize.
   - Seed dates are generated relative to the current date (so there are always upcoming events to register for), with coherent historical records whose `SUM(hours)` strictly equals each student's `cumulative_pcd` (STU001 = 62 hrs, STU002 = 80 hrs, STU003 = 95 hrs, STU004 = 35 hrs, STU005 = 10 hrs). Values match 100% before and after resync.
4. **Validation, Capacity Limits & Sanitized Errors**:
   - **Date Validation**: Students are barred from registering for events that have already concluded.
   - **Capacity Limits**: Events now include a configurable `capacity` seat limit. Registrations are automatically blocked once capacity is reached.
   - **Error Sanitization**: Raw SQLite internal error messages and constraint violations are trapped and logged server-side; users receive clean, secure institutional feedback toasts.
5. **Modular Blueprints & Automated Test Suite**:
   - Refactored from a monolithic script into modular blueprints: `auth_bp`, `student_bp`, `faculty_bp`, and `admin_bp`.
   - Includes 34 automated unit and integration tests under `tests/` covering authentication, rate limiting, password validation, past event blocking, capacity enforcement, attendance toggling, admin provisioning, and resync consistency.
6. **Enterprise Security & Administration**:
   - **Login Rate Limiting**: Failed attempts are tracked in SQLite (`login_attempts` table). 5 failed attempts for the same username from the same IP within 15 minutes (or 20 from one IP across usernames) triggers a lockout (HTTP 429). Keyed on username+IP so a third party cannot lock a victim out from elsewhere.
   - **Password Complexity Rules**: Enforces minimum 8 characters, at least one uppercase letter, one lowercase letter, one digit, and one special symbol.
   - **Pagination**: Built-in pagination across student events, faculty events, student rosters, review queues, user directories, and audit logs.
   - **Security Audit Trail**: Append-only (by application design) `audit_logs` table records evidence of logins, registrations, event lifecycle changes, attendance modifications, and approvals.
   - **Admin Portal & Faculty Provisioning**: New `admin` role with a full web management interface (`/admin/dashboard`, `/admin/faculty`, `/admin/audit-logs`, `/admin/users`). Faculty accounts are provisioned directly through the web UI without manual database queries.

---

## Demo Accounts

| Role | Username | Password | Notes & Clearance Status |
| :--- | :--- | :--- | :--- |
| **Student** | `STU001` | `student123` | John Doe — Year 4, CS (62 / 80 PCD Hours) |
| **Student** | `STU002` | `student123` | Jane Smith — Year 4, IT (80 / 80 PCD Hours &bull; **Graduation Clearance Granted**) |
| **Student** | `STU003` | `student123` | Alice Johnson — Year 4, ECE (95 / 80 PCD Hours &bull; **Graduation Clearance Granted**) |
| **Student** | `STU004` | `student123` | Bob Brown — Year 2, Mech (35 / 80 PCD Hours &bull; In Progress) |
| **Student** | `STU005` | `student123` | Charlie Davis — Year 1, CS (10 / 80 PCD Hours &bull; In Progress) |
| **Faculty** | `FAC001` | `faculty123` | Dr. Alan Turing — Department Faculty Coordinator |
| **Admin** | `ADMIN001` | `Admin@12345` | System Administrator — Faculty Provisioning & Audit Console |

> **Note:** Quick-login demo shortcuts (`/quick-login/student`, `/quick-login/faculty`, `/quick-login/admin`) are active when the server runs with `FLASK_DEBUG=true`. They return 404 in production mode.

---

## Getting Started

### Requirements
- Python 3.10+
- Flask 3.0+
- Werkzeug 3.0+
- pytest 8.0+

### Installation

```bash
# Navigate to the project directory
cd pcd_management

# Create a virtual environment
python -m venv venv

# Activate it
# Windows:
venv\Scripts\activate
# macOS/Linux:
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### Running (Development)

```bash
# Optional: set a persistent secret key
$env:SECRET_KEY="your-random-secret-here"   # PowerShell
# set SECRET_KEY=your-random-secret-here    # Windows CMD

# Enable quick-login demo shortcuts
$env:FLASK_DEBUG="true"

python app.py
```

Open **http://127.0.0.1:5000** in your browser. Alternatively, double-click `start.bat` on Windows.

### Running (Production / WSGI)

```bash
set SECRET_KEY=<strong-random-value>
# FLASK_DEBUG must NOT be set (defaults to false)

# Using Gunicorn:
gunicorn -w 4 -b 0.0.0.0:8000 "app:app"
```

### Running Automated Test Suite

```bash
python -m pytest -v
```

All 34 automated tests will execute and verify authentication, rate limiting, password policies, event registration constraints, attendance roster integrity, admin provisioning, and database resyncs.

---

## Project Structure

```
pcd_management/
├── app.py                      # Application entrypoint & WSGI target
├── pcd_portal.db               # SQLite database (auto-created & seeded on first run)
├── requirements.txt            # Python dependencies (Flask, Werkzeug, pytest)
├── README.md                   # Documentation and operational manual
├── start.bat                   # Windows quick-start launcher
├── app/                        # Modular application package
│   ├── __init__.py             # create_app() factory, blueprints, CSRF, context processors
│   ├── config.py               # Secret key fallback, database path, graduation rules
│   ├── db.py                   # DB connection, schema migrations, seed data, resync
│   ├── auth_utils.py           # login_required decorator, password validation, rate limiter
│   ├── audit.py                # log_audit security recording helper
│   ├── pagination.py           # Reusable pagination math & parameter parser
│   ├── utils.py                # recalc_student_pcd, get_student, event validators
│   └── routes/                 # Blueprint controllers
│       ├── __init__.py
│       ├── auth.py             # Login, register, logout, quick-login
│       ├── student.py          # Dashboard, events, registration, history, requests, certificate
│       ├── faculty.py          # Dashboard, events CRUD, attendees, toggle/mark-all, review queue
│       └── admin.py            # Overview, faculty provisioning, user directory, audit trail
├── templates/                  # Jinja2 HTML templates
│   ├── base.html               # Institutional base layout with responsive navigation
│   ├── login.html              # Split-screen landing, login, and registration tabs
│   ├── _pagination.html        # Reusable table pagination snippet
│   ├── student_dashboard.html  # Student PCD progress bar and recent activity
│   ├── student_events.html     # Event catalog with capacity badges & registration
│   ├── student_history.html    # Full participation and PCD ledger
│   ├── student_request.html    # PCD claim & OD pass submission
│   ├── student_certificate.html# Official printable completion certificate & transcript
│   ├── od_slip.html            # Printable official On-Duty academic pass
│   ├── faculty_dashboard.html  # KPI summary and at-risk students monitor
│   ├── faculty_events.html     # Faculty events catalog with attendee counts
│   ├── faculty_students.html   # Student directory with CSV export
│   ├── faculty_requests.html   # PCD and OD review queue
│   ├── event_attendees.html    # Event roster with individual & batch attendance
│   ├── create_event.html       # Event publishing with capacity limit
│   ├── edit_event.html         # Event editing form
│   ├── admin_dashboard.html    # System KPI command center
│   ├── admin_faculty.html      # Web interface for faculty account provisioning
│   ├── admin_audit_logs.html   # Forensic security and audit trail browser
│   └── admin_users.html        # All institutional users directory
├── static/
│   └── css/
│       └── style.css           # Institutional design system & responsive layout
└── tests/                      # Automated test suite (pytest)
    ├── __init__.py
    ├── conftest.py             # Test fixtures: client, runner, temp db, auth helpers
    ├── test_auth.py            # Login, logout, rate limiting, password rules
    ├── test_student.py         # Dashboard, capacity checks, past date registration blocking
    ├── test_faculty.py         # Event management, rejection preservation, attendance toggle
    ├── test_admin.py           # Admin console, faculty provisioning, audit logging
    └── test_resync.py          # Database startup resync and secret key fallback tests
```

---

## Approved PCD Activity Categories

| Category | Hour Allotment |
| :--- | :--- |
| Technical Workshops & Bootcamps | 3 – 8 Hours |
| Hackathons & Competitions | 8 – 15 Hours |
| Technical Symposiums & Expos | 6 – 10 Hours |
| On-Duty (OD) Official Sanction | Academic Attendance Sanction Pass |
