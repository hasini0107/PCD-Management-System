"""
SVCE PCD Management System
Institutional Web Portal for Personality and Character Development hours tracking,
event catalog management, attendance rosters, and On-Duty sanctions.
"""
import os
from app import create_app

app = create_app()

if __name__ == "__main__":
    _debug_mode = os.environ.get("FLASK_DEBUG", "false").lower() == "true"

    print("=" * 60)
    print("  CAMPUS PCD MANAGEMENT SYSTEM (SVCE ERP)")
    print("=" * 60)
    print(f"Database        : {app.config['DATABASE']}")
    print("Student Demo    : STU001 / student123")
    print("Faculty Demo    : FAC001 / faculty123")
    print("Admin Demo      : ADMIN001 / Admin@12345")
    print("Server URL      : http://127.0.0.1:5000")
    if _debug_mode:
        print("Mode            : DEBUG  (quick-login enabled)")
    else:
        print("Mode            : PRODUCTION  (quick-login disabled)")
    print("=" * 60)

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=_debug_mode,
    )
