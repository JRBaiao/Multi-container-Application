"""Data-access layer: every SQL statement in the application lives here.

SQL injection protection
------------------------
All values are passed separately from the SQL text using ``%s``
placeholders. PyMySQL escapes them before sending the query, so user input
is never concatenated into SQL.

Identifiers (column names, ORDER BY clauses) cannot be parameterised, so
they are only ever taken from the hardcoded whitelists below — never from
the request.
"""
from contextlib import contextmanager
from datetime import date, datetime, timezone

import pymysql

from .constants import FIELD_LABELS, STATUS_LABELS, UPDATABLE_FIELDS
from .db import get_connection

# Whitelisted ORDER BY clauses, keyed by the public ?sort= value.
ORDER_BY = {
    "newest": "created_at DESC, id DESC",
    "oldest": "created_at ASC, id ASC",
    "due_date": "due_date IS NULL, due_date ASC, id DESC",
    "priority": "FIELD(priority, 'high', 'medium', 'low'), id DESC",
    "title": "title ASC, id ASC",
    "updated": "updated_at DESC, id DESC",
}

_OVERDUE_SQL = "(due_date IS NOT NULL AND due_date < CURDATE() AND status <> 'completed')"

_TASK_SELECT = f"""
    SELECT id, title, description, status, priority, due_date,
           created_at, updated_at, {_OVERDUE_SQL} AS is_overdue
    FROM tasks
"""


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _iso(value):
    """Convert DATE/DATETIME values to JSON-friendly ISO 8601 strings."""
    if value is None:
        return None
    if isinstance(value, datetime):
        # The DB session runs in UTC (see db.py), so mark timestamps as UTC.
        return value.replace(tzinfo=timezone.utc).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


def serialize_task(row):
    return {
        "id": row["id"],
        "title": row["title"],
        "description": row["description"],
        "status": row["status"],
        "priority": row["priority"],
        "due_date": _iso(row["due_date"]),
        "is_overdue": bool(row["is_overdue"]),
        "created_at": _iso(row["created_at"]),
        "updated_at": _iso(row["updated_at"]),
    }


def serialize_activity(row):
    return {
        "id": row["id"],
        "task_id": row["task_id"],
        "task_title": row["task_title"],
        "action": row["action"],
        "details": row["details"],
        "created_at": _iso(row["created_at"]),
    }


def escape_like(text):
    """Escape LIKE wildcards so a search for '50%' matches the literal text."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@contextmanager
def _transaction():
    """Yield a cursor; commit on success, roll back on any error."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            yield cur
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except pymysql.MySQLError:
            pass  # connection already broken; the original error matters more
        raise


def _fetch_task(cur, task_id, for_update=False):
    sql = _TASK_SELECT + " WHERE id = %s"
    if for_update:
        sql += " FOR UPDATE"
    cur.execute(sql, (task_id,))
    row = cur.fetchone()
    return serialize_task(row) if row else None


def _log_activity(cur, task_id, task_title, action, details=None):
    cur.execute(
        "INSERT INTO activity_log (task_id, task_title, action, details) "
        "VALUES (%s, %s, %s, %s)",
        (task_id, task_title, action, details),
    )


# --------------------------------------------------------------------------- #
# Tasks
# --------------------------------------------------------------------------- #
def list_tasks(search=None, status=None, priority=None, overdue=False, sort="newest"):
    clauses, params = [], []

    if search:
        clauses.append("(title LIKE %s OR description LIKE %s)")
        pattern = f"%{escape_like(search)}%"
        params.extend([pattern, pattern])
    if status:
        clauses.append("status = %s")
        params.append(status)
    if priority:
        clauses.append("priority = %s")
        params.append(priority)
    if overdue:
        clauses.append(_OVERDUE_SQL)

    sql = _TASK_SELECT
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY " + ORDER_BY.get(sort, ORDER_BY["newest"])

    with _transaction() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()
    return [serialize_task(row) for row in rows]


def get_task(task_id):
    with _transaction() as cur:
        return _fetch_task(cur, task_id)


def create_task(data):
    """Insert a task. ``data`` must already be validated (see validators.py)."""
    with _transaction() as cur:
        cur.execute(
            "INSERT INTO tasks (title, description, status, priority, due_date) "
            "VALUES (%s, %s, %s, %s, %s)",
            (data["title"], data["description"], data["status"],
             data["priority"], data["due_date"]),
        )
        task_id = cur.lastrowid
        _log_activity(cur, task_id, data["title"], "created",
                      f"{data['priority'].capitalize()} priority")
        return _fetch_task(cur, task_id)


def update_task(task_id, changes):
    """Apply a partial update. Returns the updated task, or None if not found."""
    unknown = set(changes) - set(UPDATABLE_FIELDS)
    if unknown:  # defensive: validators.py should never let this happen
        raise ValueError(f"Cannot update fields: {', '.join(sorted(unknown))}")

    with _transaction() as cur:
        existing = _fetch_task(cur, task_id, for_update=True)
        if existing is None:
            return None

        diff = {field: value for field, value in changes.items() if existing[field] != value}
        if not diff:
            return existing  # nothing changed; avoid a pointless write

        # Column names come from the UPDATABLE_FIELDS whitelist, values are parameters.
        assignments = ", ".join(f"{field} = %s" for field in diff)
        cur.execute(f"UPDATE tasks SET {assignments} WHERE id = %s",
                    (*diff.values(), task_id))

        title = diff.get("title", existing["title"])
        if "status" in diff:
            _log_activity(
                cur, task_id, title, "status_changed",
                f"{STATUS_LABELS[existing['status']]} → {STATUS_LABELS[diff['status']]}",
            )
        other_fields = [FIELD_LABELS[f] for f in diff if f != "status"]
        if other_fields:
            _log_activity(cur, task_id, title, "updated",
                          "Changed " + ", ".join(other_fields))

        return _fetch_task(cur, task_id)


def delete_task(task_id):
    """Delete a task. Returns True if it existed."""
    with _transaction() as cur:
        existing = _fetch_task(cur, task_id, for_update=True)
        if existing is None:
            return False
        cur.execute("DELETE FROM tasks WHERE id = %s", (task_id,))
        _log_activity(cur, task_id, existing["title"], "deleted")
        return True


# --------------------------------------------------------------------------- #
# Dashboard data
# --------------------------------------------------------------------------- #
def get_statistics():
    sql = f"""
        SELECT
            COUNT(*)                                    AS total,
            COALESCE(SUM(status = 'pending'), 0)        AS pending,
            COALESCE(SUM(status = 'in_progress'), 0)    AS in_progress,
            COALESCE(SUM(status = 'completed'), 0)      AS completed,
            COALESCE(SUM({_OVERDUE_SQL}), 0)            AS overdue,
            COALESCE(SUM(status <> 'completed' AND due_date
                BETWEEN CURDATE() AND CURDATE() + INTERVAL 7 DAY), 0) AS due_this_week,
            COALESCE(SUM(priority = 'low'), 0)          AS low,
            COALESCE(SUM(priority = 'medium'), 0)       AS medium,
            COALESCE(SUM(priority = 'high'), 0)         AS high
        FROM tasks
    """
    with _transaction() as cur:
        cur.execute(sql)
        row = {key: int(value) for key, value in cur.fetchone().items()}

    total = row["total"]
    return {
        "total": total,
        "completed": row["completed"],
        "pending": row["pending"],
        "in_progress": row["in_progress"],
        "overdue": row["overdue"],
        "due_this_week": row["due_this_week"],
        "completion_rate": round(row["completed"] / total * 100, 1) if total else 0.0,
        "by_status": {
            "pending": row["pending"],
            "in_progress": row["in_progress"],
            "completed": row["completed"],
        },
        "by_priority": {
            "low": row["low"],
            "medium": row["medium"],
            "high": row["high"],
        },
    }


def get_recent_activity(limit=10):
    with _transaction() as cur:
        cur.execute(
            "SELECT id, task_id, task_title, action, details, created_at "
            "FROM activity_log ORDER BY created_at DESC, id DESC LIMIT %s",
            (limit,),
        )
        rows = cur.fetchall()
    return [serialize_activity(row) for row in rows]
