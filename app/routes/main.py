"""Page routes and the health check."""
from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, render_template

from .. import db

main_bp = Blueprint("main", __name__)


@main_bp.get("/")
def index():
    """Serve the single-page dashboard."""
    return render_template("index.html")


@main_bp.get("/health")
def health():
    """Report whether the app is running and can reach MySQL.

    Returns 200 when healthy and 503 when the database is unreachable, so
    Docker health checks and monitoring tools can act on the status code.
    """
    timestamp = datetime.now(timezone.utc).isoformat()
    try:
        db.ping()
    except Exception as exc:  # any failure means "not healthy"
        current_app.logger.warning("Health check failed: %s", exc)
        return jsonify(status="unhealthy", database="unreachable", timestamp=timestamp), 503
    return jsonify(status="healthy", database="connected", timestamp=timestamp), 200
