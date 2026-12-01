# PCD Management System — SVCE Personality and Character Development Cell

An institutional web portal developed using **Python Flask and SQLite** to manage Personality and Character Development (PCD) activities, student participation, attendance, PCD hour tracking, and On-Duty (OD) academic sanction passes at **Sri Venkateswara College of Engineering (SVCE)**.

Students are required to complete a minimum of **80 PCD hours** through approved activities such as technical workshops, symposiums, hackathons, and guest lectures to meet the institution's graduation clearance requirements.

---

## 1. Project Overview

The PCD Management System digitizes the management of student PCD activities through a centralized portal.

It provides separate interfaces for students, faculty members, and administrators, allowing each role to access the functionality relevant to their responsibilities.

The system reduces manual record maintenance, simplifies event participation tracking, and provides a structured way to monitor student PCD progress.

## Live Demo

- Live Application: https://pcd-management-system.onrender.com
- GitHub Repository: https://github.com/hasini0107/PCD-Management-System
  
## 2. Key Features

### Student Portal

- Secure login and account registration.
- Personalized dashboard with PCD hour progress.
- Browse and register for available PCD events.
- Track event participation and attendance history.
- Submit PCD hour claims for review.
- Apply for On-Duty (OD) academic sanction passes.
- View PCD completion status.
- Generate printable PCD completion certificates.

### Faculty Portal

- Faculty dashboard with student progress summaries.
- Create, publish, edit, and manage PCD events.
- Set event registration capacity.
- View registered student rosters.
- Manage attendance individually or in batches.
- Review and approve or reject student PCD claims.
- Access student directories and export records.

### Administrator Portal

- Centralized administrative dashboard.
- Provision faculty accounts through the web interface.
- View and manage institutional user directories.
- Monitor system activity through audit logs.
- Access administrative records and system summaries.

## 3. System Architecture

The application follows a modular Flask architecture using the **Application Factory pattern** and **Blueprints** to separate application configuration, authentication, student operations, faculty operations, and administration.

### Architecture Components

| Layer        | Technology                          | Responsibility                          |
| ------------ | ----------------------------------- | --------------------------------------- |
| Presentation | HTML, CSS, JavaScript, Jinja2       | User interface and interaction          |
| Application  | Python, Flask                       | Request handling and application logic  |
| Routing      | Flask Blueprints                    | Modular route management                |
| Database     | SQLite                              | Persistent application data             |
| Security     | Werkzeug, Flask security mechanisms | Password hashing and request protection |
| Testing      | Pytest                              | Automated application testing           |

### Application Flow

1. Users interact with the portal through their browser.
2. Flask routes receive and process incoming requests.
3. Authentication and role-based access checks control access to protected features.
4. Application logic validates and processes the requested operations.
5. The database layer performs the required SQLite operations.
6. The application returns rendered HTML pages or appropriate responses.

## 4. Engineering Practices & Security

The project incorporates several software engineering practices to improve maintainability, reliability, and application security.

### Modular Application Design

- Uses the Flask Application Factory pattern.
- Separates authentication, student, faculty, and administrator routes into independent Blueprints.
- Keeps configuration, database operations, validation, and utility functions in dedicated modules.

### Authentication & Access Control

- Passwords are stored using secure password hashing.
- Role-based access restrictions separate student, faculty, and administrator functionality.
- Password complexity validation requires at least eight characters, including uppercase, lowercase, numeric, and special characters.
- Login rate limiting helps prevent repeated unauthorized login attempts.

### Data Validation & Integrity

- Prevents students from registering for events that have already concluded.
- Enforces configurable event registration capacity.
- Preserves faculty-rejected attendance and claim records.
- Maintains consistency between recorded participation hours and student PCD totals.
- Handles database constraint errors with user-friendly messages.

### Application Monitoring

- Maintains an audit trail for important application activities.
- Records relevant authentication, registration, event management, attendance, and approval actions.
- Provides administrative access to audit records.
- Implements pagination for large data listings.

### Configuration & Deployment

- Supports environment-based application configuration.
- Uses a configurable Flask secret key.
- Separates development and production execution settings.
- Supports WSGI deployment through Gunicorn.

## 5. Database Design

The application uses SQLite for persistent data storage.

The database manages the information required for authentication, student records, event management, registrations, attendance, PCD claims, and administrative activity.

Database initialization and synchronization are handled through the application's database layer.

## 6. Technology Stack

| Component                | Technology              |
| ------------------------ | ----------------------- |
| Programming Language     | Python                  |
| Backend Framework        | Flask                   |
| Frontend                 | HTML5, CSS3, JavaScript |
| Template Engine          | Jinja2                  |
| Database                 | SQLite                  |
| Authentication Utilities | Werkzeug                |
| Automated Testing        | Pytest                  |
| Version Control          | Git and GitHub          |
| Deployment               | Gunicorn / Render       |

## 7. Getting Started

### Prerequisites

- Python 3.10 or above
- pip package manager
- Git (optional, for cloning the repository)

### Installation

Clone the repository:

```bash
git clone https://github.com/hasini0107/PCD-Management-System.git
```

Navigate to the application directory:

```bash
cd pcd
```

Create a virtual environment:

```bash
python -m venv venv
```

Activate the virtual environment:

**Windows:**

```bash
venv\Scripts\activate
```

**macOS / Linux:**

```bash
source venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

### Run the Application

For local development, configure the required environment variables.

**PowerShell:**

```powershell
$env:SECRET_KEY="your-random-secret-key"
$env:FLASK_DEBUG="true"
```

Start the application:

```bash
python app.py
```

Open the following address in your browser:

```text
http://127.0.0.1:5000
```

Alternatively, Windows users can use the provided `start.bat` launcher.

## 8. Production Deployment

The application supports deployment using a WSGI server such as Gunicorn.

Set a persistent, securely generated `SECRET_KEY` through the deployment platform's environment variables.

Install dependencies:

```bash
pip install -r requirements.txt
```

Start the application using:

```bash
gunicorn -w 4 -b 0.0.0.0:8000 "app:app"
```

**Deployment considerations:**

- Keep debug mode disabled in production.
- Never expose secret keys or production credentials in the repository.
- Use persistent storage for the SQLite database.
- Back up institutional records regularly.
- Restrict access to administrative accounts.
- Ensure database initialization does not overwrite existing institutional records.

## 9. Automated Testing

The project includes an automated test suite built using **Pytest**.

The documented suite contains 34 unit and integration tests covering:

- Authentication and logout.
- Login rate limiting.
- Password validation.
- Student event registration.
- Event capacity enforcement.
- Blocking registration for past events.
- Faculty attendance management.
- Attendance rejection preservation.
- Administrator account provisioning.
- Audit logging.
- Database synchronization.
- Secret key configuration.

Run the tests using:

```bash
python -m pytest -v
```

## 10. Project Structure

```text
pcd/
│
├── app.py
├── requirements.txt
├── README.md
├── start.bat
│
├── app/
│   ├── __init__.py
│   ├── config.py
│   ├── db.py
│   ├── auth_utils.py
│   ├── audit.py
│   ├── pagination.py
│   ├── utils.py
│   │
│   └── routes/
│       ├── __init__.py
│       ├── auth.py
│       ├── student.py
│       ├── faculty.py
│       └── admin.py
│
├── templates/
│   ├── base.html
│   ├── login.html
│   ├── student_dashboard.html
│   ├── student_events.html
│   ├── student_history.html
│   ├── student_request.html
│   ├── student_certificate.html
│   ├── od_slip.html
│   ├── faculty_dashboard.html
│   ├── faculty_events.html
│   ├── faculty_students.html
│   ├── faculty_requests.html
│   ├── event_attendees.html
│   ├── create_event.html
│   ├── edit_event.html
│   ├── admin_dashboard.html
│   ├── admin_faculty.html
│   ├── admin_audit_logs.html
│   ├── admin_users.html
│   └── _pagination.html
│
├── static/
│   └── css/
│       └── style.css
│
└── tests/
    ├── __init__.py
    ├── conftest.py
    ├── test_auth.py
    ├── test_student.py
    ├── test_faculty.py
    ├── test_admin.py
    └── test_resync.py
```

*The structure above describes the main application modules; additional files may be present in the repository.*

## 11. PCD Activity Categories

The portal supports the management of approved PCD activities, including:

| Activity                        |   Indicative Hour Allocation |
| ------------------------------- | ---------------------------: |
| Technical Workshops & Bootcamps |                    3–8 Hours |
| Hackathons & Competitions       |                   8–15 Hours |
| Technical Symposiums & Expos    |                   6–10 Hours |
| On-Duty (OD) Official Sanction  | Academic Attendance Sanction |

## 12. Future Enhancements

- Integration with institutional student information systems.
- Advanced PCD analytics and reporting.
- Automated institutional email notifications.
- Enhanced reporting and certificate verification.
- Improved backup and recovery mechanisms.



*Personality and Character Development Cell — PCD Management System*
