from datetime import timedelta

from flask import Flask, jsonify, render_template, request
from flask_login import current_user
from werkzeug.middleware.proxy_fix import ProxyFix

from config import Config
from .extensions import db, migrate, login_manager, csrf
from .models import User
from .routes.auth import auth_bp
from .routes.dashboard import dashboard_bp
from .routes.medicines import medicines_bp
from .routes.inventory import inventory_bp
from .routes.barcode import barcode_bp
from .routes.suppliers import suppliers_bp
from .routes.operations import operations_bp
from .routes.users import users_bp
from .routes.admin import admin_bp


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    if app.config.get("ENVIRONMENT") == "production":
        secret = app.config.get("SECRET_KEY") or ""
        if len(secret) < 32 or secret == "local-development-only-not-for-production":
            raise RuntimeError("Set a unique SECRET_KEY of at least 32 characters before running in production.")
        if not app.config.get("SQLALCHEMY_DATABASE_URI", "").startswith("postgresql"):
            raise RuntimeError("Production deployment requires a PostgreSQL DATABASE_URL.")
        if not app.config.get("SESSION_COOKIE_SECURE"):
            raise RuntimeError("Set COOKIE_SECURE=true in production so session cookies are sent only over HTTPS.")
        # Railway terminates HTTPS at its edge and forwards the original protocol.
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)

    app.config.setdefault("PERMANENT_SESSION_LIFETIME", timedelta(hours=8))
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message_category = "warning"
    login_manager.session_protection = "strong"

    @login_manager.user_loader
    def load_user(user_id):
        try:
            raw_id = str(user_id)
            user_part, separator, version_part = raw_id.partition(":")
            user = db.session.get(User, int(user_part))
            if not user or not user.is_active_account:
                return None
            if separator and int(version_part) != user.session_version:
                return None
            # Legacy sessions without a version are not accepted after the hardening release.
            return user if separator else None
        except (TypeError, ValueError):
            return None

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(medicines_bp, url_prefix="/medicines")
    app.register_blueprint(inventory_bp, url_prefix="/inventory")
    app.register_blueprint(barcode_bp, url_prefix="/barcode")
    app.register_blueprint(suppliers_bp, url_prefix="/suppliers")
    app.register_blueprint(operations_bp)
    app.register_blueprint(users_bp, url_prefix="/users")
    app.register_blueprint(admin_bp, url_prefix="/admin")

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        if request.path.startswith(("/login", "/setup")) or current_user.is_authenticated:
            response.headers["Cache-Control"] = "private, no-store"
        if request.is_secure and app.config.get("ENVIRONMENT") == "production":
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return response

    @app.get("/health/live")
    def health_live():
        # Liveness only: confirms Flask/Gunicorn can answer HTTP requests.
        return jsonify(status="alive"), 200

    @app.get("/health")
    def health():
        # Readiness: Railway should only route traffic after PostgreSQL is reachable.
        from sqlalchemy import text
        try:
            db.session.execute(text("SELECT 1"))
            return jsonify(status="ok", database="connected"), 200
        except Exception as exc:
            db.session.rollback()
            app.logger.warning(
                "Readiness check failed: PostgreSQL unavailable (%s).",
                type(exc).__name__,
            )
            return jsonify(status="degraded", database="unavailable"), 503

    @app.errorhandler(403)
    def forbidden(_error):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def server_error(_error):
        db.session.rollback()
        return render_template("errors/500.html"), 500

    return app
