"""Flask app factory. Frontend phase: no database, no persistence.

The app serves the contractor experience over the in-memory demo store
(webapp/demo.py), which prices sample jobs through the real engine. Run with:

    .venv/Scripts/python -m flask --app webapp run --debug
"""
from __future__ import annotations

from flask import Flask

from webapp.demo import DEMO_NOTICE, DemoStore


def create_app(store: DemoStore | None = None) -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "demo-only-not-a-secret"
    app.extensions["demo_store"] = store or DemoStore()

    from webapp.routes import jobs, measure, pages

    app.register_blueprint(pages.bp)
    app.register_blueprint(jobs.bp)
    app.register_blueprint(measure.bp)

    @app.get("/favicon.ico")
    def favicon():
        return app.send_static_file("favicon.svg")

    @app.context_processor
    def _globals() -> dict:
        return {
            "demo_notice": DEMO_NOTICE,
            "store": app.extensions["demo_store"],
        }

    return app
