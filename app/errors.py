"""Centralised error handling: every API error is returned as JSON.

Internal details (stack traces, SQL errors) are logged on the server but
never sent to the client.
"""
import pymysql
from flask import jsonify, request
from werkzeug.exceptions import HTTPException

from .validators import ValidationError


def _wants_json():
    return request.path.startswith("/api") or request.path == "/health"


def _json_error(message, status, details=None):
    body = {"error": message}
    if details:
        body["details"] = details
    response = jsonify(body)
    response.status_code = status
    return response


def register_error_handlers(app):
    @app.errorhandler(ValidationError)
    def handle_validation_error(err):
        return _json_error("Validation failed.", 400, err.errors)

    @app.errorhandler(HTTPException)
    def handle_http_exception(err):
        if not _wants_json():
            return err  # default HTML error page for non-API routes
        response = _json_error(err.description, err.code)
        valid_methods = getattr(err, "valid_methods", None)
        if valid_methods:
            response.headers["Allow"] = ", ".join(valid_methods)
        return response

    @app.errorhandler(pymysql.err.OperationalError)
    def handle_database_unavailable(err):
        app.logger.error("Database unavailable: %s", err)
        return _json_error(
            "The database is currently unavailable. Please try again shortly.", 503
        )

    @app.errorhandler(pymysql.MySQLError)
    def handle_database_error(err):
        app.logger.exception("Database error: %s", err)
        return _json_error("A database error occurred.", 500)

    @app.errorhandler(Exception)
    def handle_unexpected_error(err):
        app.logger.exception("Unhandled error: %s", err)
        return _json_error("An unexpected error occurred.", 500)
