import os
import secrets
from flask import Flask, session, g, render_template, redirect, url_for, flash
import flask
from werkzeug.routing import BuildError

from app.config import SECRET_KEY, DATABASE, REQUIRED_PCD_HOURS
from app.db import get_db, close_db, init_db, resync_all_students_pcd, ensure_schema_updates


def create_app(test_config=None):
    """
    Application factory for the PCD Management System.
    Initializes database schema, registers blueprints, sets up security and context processors.
    """
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    template_dir = os.path.join(base_dir, "templates")
    static_dir = os.path.join(base_dir, "static")

    app = Flask(
        __name__,
        template_folder=template_dir,
        static_folder=static_dir,
    )

    # Base configuration
    app.config.from_mapping(
        SECRET_KEY=SECRET_KEY,
        DATABASE=DATABASE,
    )

    if test_config:
        app.config.update(test_config)

    # Register teardown
    app.teardown_appcontext(close_db)

    # Jinja globals
    app.jinja_env.globals.update(min=min, max=max)

    # --------------------------------------------------------
    # CSRF Token Handling
    # --------------------------------------------------------
    def _generate_csrf_token():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_hex(32)
        return session["csrf_token"]

    app.jinja_env.globals["csrf_token"] = _generate_csrf_token

    # --------------------------------------------------------
    # Seamless URL Resolver (supports bare & blueprint endpoints)
    # --------------------------------------------------------
    _orig_url_for = flask.url_for

    def smart_url_for(endpoint, **values):
        try:
            return _orig_url_for(endpoint, **values)
        except BuildError:
            for prefix in ("auth.", "student.", "faculty.", "admin."):
                try:
                    return _orig_url_for(prefix + endpoint, **values)
                except BuildError:
                    pass
            raise

    app.jinja_env.globals["url_for"] = smart_url_for

    # --------------------------------------------------------
    # Context Processor & User Loader
    # --------------------------------------------------------
    @app.before_request
    def load_logged_in_user():
        g.user = None
        g.user_profile = None

        user_id = session.get("user_id")
        if user_id is not None:
            db = get_db()
            g.user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if g.user:
                if g.user["role"] == "student":
                    g.user_profile = db.execute(
                        "SELECT * FROM students WHERE user_id = ?", (user_id,)
                    ).fetchone()
                elif g.user["role"] == "faculty":
                    g.user_profile = db.execute(
                        "SELECT * FROM faculty WHERE user_id = ?", (user_id,)
                    ).fetchone()
                elif g.user["role"] == "admin":
                    g.user_profile = {
                        "name": "System Administrator",
                        "department": "Institutional Oversight",
                    }

    @app.context_processor
    def inject_global_data():
        data = {"required_pcd": REQUIRED_PCD_HOURS, "pending_count": 0}
        if g.get("user") and g.user["role"] == "faculty":
            db = get_db()
            pcd_c = db.execute("SELECT COUNT(*) FROM pcd_records WHERE status = 'pending'").fetchone()[0]
            od_c = db.execute("SELECT COUNT(*) FROM od_requests WHERE status = 'pending'").fetchone()[0]
            data["pending_count"] = pcd_c + od_c
        return data

    # --------------------------------------------------------
    # Error Handlers
    # --------------------------------------------------------
    @app.errorhandler(400)
    def bad_request(error):
        flash("Invalid request or CSRF token expired. Please try again.", "warning")
        return redirect(smart_url_for("auth.login"))

    @app.errorhandler(403)
    def forbidden(error):
        flash("You are not authorized to view that resource.", "danger")
        return redirect(smart_url_for("auth.login"))

    @app.errorhandler(404)
    def page_not_found(error):
        flash("The requested resource was not found.", "warning")
        if g.get("user"):
            if g.user["role"] == "student":
                return redirect(smart_url_for("student.student_dashboard"))
            elif g.user["role"] == "faculty":
                return redirect(smart_url_for("faculty.faculty_dashboard"))
            elif g.user["role"] == "admin":
                return redirect(smart_url_for("admin.admin_dashboard"))
        return redirect(smart_url_for("auth.login"))

    @app.errorhandler(500)
    def internal_server_error(error):
        try:
            get_db().rollback()
        except Exception:
            pass
        flash("An unexpected error occurred. Please try again.", "danger")
        if g.get("user"):
            if g.user["role"] == "student":
                return redirect(smart_url_for("student.student_dashboard"))
            elif g.user["role"] == "faculty":
                return redirect(smart_url_for("faculty.faculty_dashboard"))
            elif g.user["role"] == "admin":
                return redirect(smart_url_for("admin.admin_dashboard"))
        return redirect(smart_url_for("auth.login"))

    # --------------------------------------------------------
    # Register Blueprints
    # --------------------------------------------------------
    from app.routes.auth import auth_bp
    from app.routes.student import student_bp
    from app.routes.faculty import faculty_bp
    from app.routes.admin import admin_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(student_bp)
    app.register_blueprint(faculty_bp)
    app.register_blueprint(admin_bp)

    # --------------------------------------------------------
    # Startup DB Initialization & Automatic Resync (Gunicorn & dev)
    # --------------------------------------------------------
    with app.app_context():
        init_db()
        ensure_schema_updates(get_db())
        resync_all_students_pcd(get_db())

    return app
