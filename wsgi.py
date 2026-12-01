"""Application entry point.

* In Docker, Gunicorn imports ``app`` from this module: ``gunicorn wsgi:app``.
* For local development you can run ``python wsgi.py`` (debug stays off
  unless FLASK_DEBUG=true is set).
"""
import os

from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(
        host=os.getenv("FLASK_RUN_HOST", "127.0.0.1"),
        port=int(os.getenv("FLASK_RUN_PORT", "5000")),
        debug=app.config["DEBUG"],
    )
