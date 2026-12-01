"""Integration tests against the running Docker Compose stack.

These are skipped by default. Start the stack, then run:

    TASKFLOW_URL=http://localhost:5050 pytest tests/integration -v

Every task they create has a title starting with TITLE_PREFIX. When the
tests finish, those tasks and their "Recent activity" entries are removed
from MySQL (via `docker compose exec`), so your dashboard is left exactly
as it was. Run them from the project folder so Docker Compose can find
the stack.
"""
import json
import os
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import uuid
import warnings
from pathlib import Path

import pytest

BASE_URL = os.getenv("TASKFLOW_URL", "").rstrip("/")
PROJECT_ROOT = Path(__file__).resolve().parents[2]
TITLE_PREFIX = "pytest-integration"

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not BASE_URL, reason="set TASKFLOW_URL (e.g. http://localhost:5050) to run"),
]


def call(method, path, body=None):
    """Tiny HTTP helper using only the standard library."""
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(BASE_URL + path, data=data, method=method)
    request.add_header("Accept", "application/json")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read() or b"null"), response.headers
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read() or b"null"), err.headers


def _remove_test_rows():
    """Delete everything these tests created, including activity history.

    The API deliberately keeps activity entries after a task is deleted, so
    the cleanup goes straight to MySQL. TITLE_PREFIX is a fixed constant
    (never user input), and the SQL is passed to the shell as an argument.
    """
    sql = (
        f"DELETE FROM activity_log WHERE task_title LIKE '{TITLE_PREFIX}%'; "
        f"DELETE FROM tasks WHERE title LIKE '{TITLE_PREFIX}%';"
    )
    command = [
        "docker", "compose", "exec", "-T", "db", "sh", "-c",
        'mysql -u"$MYSQL_USER" -p"$MYSQL_PASSWORD" "$MYSQL_DATABASE" -e "$1"',
        "cleanup", sql,
    ]
    try:
        result = subprocess.run(command, cwd=PROJECT_ROOT, capture_output=True,
                                text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        warnings.warn(f"Could not clean up integration-test rows: {exc}")
        return
    if result.returncode != 0:
        warnings.warn(f"Could not clean up integration-test rows: {result.stderr.strip()}")


@pytest.fixture(scope="module", autouse=True)
def cleanup_after_tests():
    yield
    _remove_test_rows()


@pytest.fixture
def unique_title():
    return f"{TITLE_PREFIX} {uuid.uuid4().hex[:8]}"


def test_health_endpoint_reports_database_connected():
    status, body, _ = call("GET", "/health")
    assert status == 200
    assert body["database"] == "connected"


def test_full_task_lifecycle(unique_title):
    stats_before = call("GET", "/api/statistics")[1]

    status, body, headers = call("POST", "/api/tasks", {
        "title": unique_title, "description": "Created by pytest",
        "priority": "high", "due_date": "2000-01-01",
    })
    assert status == 201
    task = body["task"]
    task_id = task["id"]
    try:
        assert headers["Location"].endswith(f"/api/tasks/{task_id}")
        assert task["is_overdue"] is True  # due in the past and not completed

        status, fetched, _ = call("GET", f"/api/tasks/{task_id}")
        assert status == 200 and fetched["title"] == unique_title

        query = urllib.parse.urlencode({"search": unique_title})
        status, listing, _ = call("GET", f"/api/tasks?{query}")
        assert status == 200 and [t["id"] for t in listing["tasks"]] == [task_id]

        stats_after = call("GET", "/api/statistics")[1]
        assert stats_after["total"] == stats_before["total"] + 1
        assert stats_after["overdue"] == stats_before["overdue"] + 1

        status, body, _ = call("PUT", f"/api/tasks/{task_id}", {"status": "completed"})
        assert status == 200
        assert body["task"]["status"] == "completed"
        assert body["task"]["is_overdue"] is False

        activity = call("GET", "/api/activity?limit=5")[1]["activity"]
        assert any(a["task_id"] == task_id and a["action"] == "status_changed" for a in activity)
    finally:
        status, _, _ = call("DELETE", f"/api/tasks/{task_id}")
        assert status == 200

    assert call("GET", f"/api/tasks/{task_id}")[0] == 404


def test_validation_error_from_real_server():
    status, body, _ = call("POST", "/api/tasks", {"title": "", "priority": "urgent"})
    assert status == 400
    assert set(body["details"]) == {"title", "priority"}


def test_sql_injection_attempt_is_treated_as_text():
    query = urllib.parse.urlencode({"search": "' OR '1'='1"})
    status, body, _ = call("GET", f"/api/tasks?{query}")
    assert status == 200
    assert body["count"] == 0
    # The table is intact and still queryable.
    assert call("GET", "/api/tasks")[0] == 200


def test_unicode_round_trip(unique_title):
    # Accented letters plus an emoji: the emoji is a 4-byte UTF-8 character,
    # which only survives because the tables use utf8mb4 (not MySQL's "utf8").
    title = f"{unique_title} café ação 🚀"
    status, body, _ = call("POST", "/api/tasks", {"title": title})
    assert status == 201
    try:
        assert body["task"]["title"] == title
    finally:
        call("DELETE", f"/api/tasks/{body['task']['id']}")
