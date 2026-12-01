"""TaskFlow — Flask application factory.

The factory pattern (``create_app``) lets the same code run in Docker,
in local development and inside the pytest suite with different settings.
"""
import logging

from flask import Flask

from . import db
from .config import Config
from .errors import register_error_handlers
from .routes.api import api_bp
from .routes.main import main_bp
from .security import register_security_headers


def create_app(config_overrides=None):
    """Create and configure a Flask application instance."""
    app = Flask(__name__)
    app.config.from_object(Config)
    if config_overrides:
        app.config.update(config_overrides)

    # Keep JSON keys in the order we define them (easier to read in curl output).
    app.json.sort_keys = False

    logging.basicConfig(
        level=app.config["LOG_LEVEL"],
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )

    db.init_app(app)
    app.register_blueprint(main_bp)
    app.register_blueprint(api_bp, url_prefix="/api")
    register_error_handlers(app)
    register_security_headers(app)

    return app
