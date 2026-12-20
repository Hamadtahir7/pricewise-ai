"""PriceWise Flask application factory: initialize storage, routes and scheduling."""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from flask import Flask, g, jsonify, redirect, render_template, request, flash
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug.exceptions import HTTPException

from pricewise.config import load_config, persistent_secret
from pricewise.models import db
from pricewise.security import LoginLimiter, csrf_token, load_user_and_check_csrf
from pricewise.services.currency import RateCache, countries


def create_app(config_override: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_mapping(load_config())
    app.config.update(config_override or {})
    if app.config["MODE"] not in {"demo", "live", "auto"}:
        raise ValueError("PRICEWISE_MODE must be demo, live, or auto.")
    app.config["RETAIL_ONLY"] = app.config["MODE"] == "live" and not app.config["SCRAPING_ENABLED"]
    directory = Path(app.config["DATA_DIR"])
    directory.mkdir(parents=True, exist_ok=True)
    app.config["DATA_DIR"] = directory
    app.config["SECRET_KEY"] = app.config.get("SECRET_KEY") or persistent_secret(directory)
    if not app.config.get("SQLALCHEMY_DATABASE_URI"):
        app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + (directory / "pricewise.db").resolve().as_posix()
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    app.logger.setLevel(logging.INFO)
    if not app.testing:
        handler = RotatingFileHandler(directory / "pricewise.log", maxBytes=1_000_000, backupCount=2)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        app.logger.addHandler(handler)
    db.init_app(app)
    app.extensions["login_limiter"] = LoginLimiter()
    app.extensions["currency_rates"] = RateCache()
    app.before_request(load_user_and_check_csrf)

    @app.context_processor
    def template_context():
        return {"current_user": getattr(g, "user", None), "csrf_token": csrf_token,
                "mode": app.config["MODE"], "retail_only": app.config["RETAIL_ONLY"],
                "countries": countries() if app.config["RETAIL_ONLY"] else {},
                "google_enabled": bool(app.extensions.get("google_oauth"))}

    @app.after_request
    def response_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' https: http: data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        if request.path.startswith("/api/") or getattr(g, "user", None):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(HTTPException)
    def http_error(error):
        db.session.rollback()
        if request.path.startswith("/api/"):
            return jsonify(error={"code": error.name.lower().replace(" ", "_"), "message": error.description}, message=error.description), error.code
        if error.code == 401:
            flash(error.description, "info")
            from urllib.parse import urlencode
            return redirect("/login?" + urlencode({"next": request.path}))
        if request.method == "POST" and request.path in {"/login", "/signup"}:
            flash(error.description, "error")
            return render_template("auth.html", tab="signup" if request.path == "/signup" else "login"), error.code
        return render_template("error.html", code=error.code, title=error.name, message=error.description), error.code

    @app.errorhandler(IntegrityError)
    def integrity_error(error):
        db.session.rollback()
        message = "This item already exists or its related record is unavailable. Reload and try again."
        if request.path.startswith("/api/"):
            return jsonify(error={"code": "conflict", "message": message}, message=message), 409
        return render_template("error.html", code=409, title="Conflicting update", message=message), 409

    @app.errorhandler(Exception)
    def unexpected_error(error):
        db.session.rollback()
        app.logger.exception("A request could not be completed")
        if app.testing:
            raise error
        message = "We could not complete that request. Please try again."
        if request.path.startswith("/api/"):
            return jsonify(error={"code": "internal_error", "message": message}, message=message), 500
        return render_template("error.html", code=500, title="Something went wrong", message=message), 500

    from pricewise.routes.web import web
    from pricewise.routes.api import api
    app.register_blueprint(web)
    app.register_blueprint(api)
    if app.config["GOOGLE_CLIENT_ID"] and app.config["GOOGLE_CLIENT_SECRET"]:
        from authlib.integrations.flask_client import OAuth
        oauth = OAuth(app)
        app.extensions["google_oauth"] = oauth.register("google", client_id=app.config["GOOGLE_CLIENT_ID"],
            client_secret=app.config["GOOGLE_CLIENT_SECRET"], server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
            client_kwargs={"scope": "openid email profile", "timeout": app.config["HTTP_TIMEOUT"]})
    with app.app_context():
        db.create_all()
        from pricewise.services.catalog import seed_demo_catalog
        seed_demo_catalog()
    if app.config["SCHEDULER_ENABLED"] and not app.testing:
        from pricewise.services.tracking import start_scheduler
        start_scheduler(app)
    return app
