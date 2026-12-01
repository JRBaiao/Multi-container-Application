"""Tests for SQL construction in app/repository.py.

A fake connection records every statement instead of talking to MySQL, so
we can assert that user input is always sent as a *parameter* and never
concatenated into the SQL text.
"""
from datetime import date, datetime

import pytest

from app import repository
from app.constants import SORT_KEYS


class FakeCursor:
    def __init__(self, rows=None, fail_on=None):
        self.rows = list(rows or [])
        self.fail_on = fail_on
        self.executed = []
        self.lastrowid = 1

    def execute(self, sql, params=None):
        if self.fail_on and self.fail_on in sql:
            raise RuntimeError("boom")
        self.executed.append((sql, params))

    def fetchone(self):
        return self.rows.pop(0) if self.rows else None

    def fetchall(self):
        rows, self.rows = self.rows, []
        return rows

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor
        self.commits = 0
        self.rollbacks = 0

    def cursor(self):
        return self._cursor

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def task_row(**overrides):
    row = {
        "id": 1,
        "title": "Existing",
        "description": None,
        "status": "pending",
        "priority": "medium",
        "due_date": date(2030, 1, 1),
        "created_at": datetime(2030, 1, 1, 9, 0, 0),
        "updated_at": datetime(2030, 1, 1, 9, 0, 0),
        "is_overdue": 0,
    }
    row.update(overrides)
    return row


@pytest.fixture
def fake_db(monkeypatch):
    def install(rows=None, fail_on=None):
        cursor = FakeCursor(rows, fail_on)
        conn = FakeConnection(cursor)
        monkeypatch.setattr(repository, "get_connection", lambda: conn)
        return cursor, conn

    return install


def test_search_input_is_passed_as_parameter(fake_db):
    cursor, _ = fake_db()
    malicious = "x' OR '1'='1'; DROP TABLE tasks; --"
    repository.list_tasks(search=malicious)

    sql, params = cursor.executed[0]
    assert malicious not in sql
    assert "DROP TABLE" not in sql
    assert params == [f"%{malicious}%", f"%{malicious}%"]


def test_like_wildcards_are_escaped():
    assert repository.escape_like("50%_off\\") == "50\\%\\_off\\\\"


def test_unknown_sort_falls_back_to_whitelisted_order(fake_db):
    cursor, _ = fake_db()
    repository.list_tasks(sort="title; DROP TABLE tasks")
    sql, _ = cursor.executed[0]
    assert "DROP" not in sql
    assert sql.rstrip().endswith(repository.ORDER_BY["newest"])


def test_every_public_sort_key_has_an_order_by_clause():
    assert set(repository.ORDER_BY) == set(SORT_KEYS)


def test_serialize_task_produces_json_friendly_values():
    task = repository.serialize_task(task_row(is_overdue=1))
    assert task["due_date"] == "2030-01-01"
    assert task["created_at"] == "2030-01-01T09:00:00+00:00"
    assert task["is_overdue"] is True


def test_update_rejects_non_whitelisted_columns(fake_db):
    fake_db()
    with pytest.raises(ValueError):
        repository.update_task(1, {"id = 0, title": "hack"})


def test_update_builds_parameterized_set_clause(fake_db):
    cursor, conn = fake_db(rows=[task_row(), task_row(status="completed")])
    repository.update_task(1, {"status": "completed"})

    update_sql, update_params = cursor.executed[1]
    assert update_sql == "UPDATE tasks SET status = %s WHERE id = %s"
    assert update_params == ("completed", 1)
    assert conn.commits == 1


def test_update_without_real_changes_skips_the_write(fake_db):
    cursor, _ = fake_db(rows=[task_row()])
    result = repository.update_task(1, {"title": "Existing"})
    assert result["title"] == "Existing"
    assert len(cursor.executed) == 1  # only the SELECT ... FOR UPDATE


def test_update_returns_none_for_missing_task(fake_db):
    fake_db(rows=[])
    assert repository.update_task(99, {"status": "completed"}) is None


def test_failed_transaction_is_rolled_back(fake_db):
    _, conn = fake_db(fail_on="INSERT INTO activity_log")
    with pytest.raises(RuntimeError):
        repository.create_task({
            "title": "t", "description": None, "status": "pending",
            "priority": "low", "due_date": None,
        })
    assert conn.rollbacks == 1
    assert conn.commits == 0


def test_delete_logs_activity_and_commits(fake_db):
    cursor, conn = fake_db(rows=[task_row()])
    assert repository.delete_task(1) is True
    statements = [sql for sql, _ in cursor.executed]
    assert any(s.startswith("DELETE FROM tasks") for s in statements)
    assert any(s.startswith("INSERT INTO activity_log") for s in statements)
    assert conn.commits == 1
