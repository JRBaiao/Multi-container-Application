"""MySQL connection handling.

Each HTTP request gets its own connection (stored on Flask's ``g`` object),
which is closed automatically when the request ends. This is simple and
safe for a learning project; a production system would typically add a
connection pool.
"""
import pymysql
from flask import current_app, g
from pymysql.cursors import DictCursor


def get_connection():
    """Return the connection for the current request, opening it if needed."""
    if "db_conn" not in g:
        cfg = current_app.config
        g.db_conn = pymysql.connect(
            host=cfg["DB_HOST"],
            port=cfg["DB_PORT"],
            user=cfg["DB_USER"],
            password=cfg["DB_PASSWORD"],
            database=cfg["DB_NAME"],
            charset="utf8mb4",
            cursorclass=DictCursor,  # rows come back as dicts
            autocommit=False,  # we commit explicitly inside transactions
            connect_timeout=cfg["DB_CONNECT_TIMEOUT"],
            read_timeout=10,
            write_timeout=10,
            # Store and compare timestamps in UTC regardless of server settings.
            init_command="SET time_zone = '+00:00'",
        )
    return g.db_conn


def close_connection(_exception=None):
    """Close the request's connection (registered as a teardown handler)."""
    conn = g.pop("db_conn", None)
    if conn is not None:
        try:
            conn.close()
        except pymysql.MySQLError:
            pass


def ping():
    """Run a trivial query; raises an exception if the database is unreachable."""
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute("SELECT 1 AS ok")
        cur.fetchone()


def init_app(app):
    app.teardown_appcontext(close_connection)
