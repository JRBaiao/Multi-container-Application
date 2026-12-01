"""Shared pytest fixtures.

Unit tests replace the MySQL-backed repository with an in-memory fake, so
they run in milliseconds with no database or Docker required. The real SQL
is covered by tests/test_repository.py (query construction) and by the
integration tests in tests/integration/ (against the running containers).
"""
import copy
from datetime import date, datetime, timezone

import pytest

from app import create_app, repository


class FakeRepository:
    """In-memory stand-in for app.repository with the same function signatures."""

    def __init__(self):
        self.tasks = {}
        self.activity = []
        self.next_id = 1
        self.list_calls = []

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _is_overdue(task):
        return bool(
            task["due_date"]
            and task["status"] != "completed"
            and date.fromisoformat(task["due_date"]) < date.today()
        )

    def _log(self, task, action):
        self.activity.insert(0, {
            "id": len(self.activity) + 1,
            "task_id": task["id"],
            "task_title": task["title"],
            "action": action,
            "details": None,
            "created_at": self._now(),
        })

    def list_tasks(self, search=None, status=None, priority=None, overdue=False, sort="newest"):
        self.list_calls.append(
            {"search": search, "status": status, "priority": priority, "overdue": overdue, "sort": sort}
        )
        results = list(self.tasks.values())
        if search:
            needle = search.lower()
            results = [t for t in results
                       if needle in t["title"].lower() or needle in (t["description"] or "").lower()]
        if status:
            results = [t for t in results if t["status"] == status]
        if priority:
            results = [t for t in results if t["priority"] == priority]
        if overdue:
            results = [t for t in results if t["is_overdue"]]
        return copy.deepcopy(results)

    def get_task(self, task_id):
        return copy.deepcopy(self.tasks.get(task_id))

    def create_task(self, data):
        now = self._now()
        task = {"id": self.next_id, **data, "created_at": now, "updated_at": now}
        task["is_overdue"] = self._is_overdue(task)
        self.tasks[task["id"]] = task
        self.next_id += 1
        self._log(task, "created")
        return copy.deepcopy(task)

    def update_task(self, task_id, changes):
        task = self.tasks.get(task_id)
        if task is None:
            return None
        task.update(changes)
        task["updated_at"] = self._now()
        task["is_overdue"] = self._is_overdue(task)
        self._log(task, "updated")
        return copy.deepcopy(task)

    def delete_task(self, task_id):
        task = self.tasks.pop(task_id, None)
        if task is None:
            return False
        self._log(task, "deleted")
        return True

    def get_statistics(self):
        tasks = list(self.tasks.values())

        def count(predicate):
            return sum(1 for t in tasks if predicate(t))

        total = len(tasks)
        completed = count(lambda t: t["status"] == "completed")
        return {
            "total": total,
            "completed": completed,
            "pending": count(lambda t: t["status"] == "pending"),
            "in_progress": count(lambda t: t["status"] == "in_progress"),
            "overdue": count(lambda t: t["is_overdue"]),
            "due_this_week": 0,
            "completion_rate": round(completed / total * 100, 1) if total else 0.0,
            "by_status": {s: count(lambda t, s=s: t["status"] == s)
                          for s in ("pending", "in_progress", "completed")},
            "by_priority": {p: count(lambda t, p=p: t["priority"] == p)
                            for p in ("low", "medium", "high")},
        }

    def get_recent_activity(self, limit=10):
        return copy.deepcopy(self.activity[:limit])


REPOSITORY_FUNCTIONS = (
    "list_tasks", "get_task", "create_task", "update_task",
    "delete_task", "get_statistics", "get_recent_activity",
)


@pytest.fixture
def fake_repo(monkeypatch):
    fake = FakeRepository()
    for name in REPOSITORY_FUNCTIONS:
        monkeypatch.setattr(repository, name, getattr(fake, name))
    return fake


@pytest.fixture
def app(fake_repo):
    return create_app({"TESTING": True})


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def make_task(client):
    """Create a task through the API and return its JSON."""

    def _make(**overrides):
        payload = {"title": "Write tests", "priority": "high", **overrides}
        response = client.post("/api/tasks", json=payload)
        assert response.status_code == 201, response.get_json()
        return response.get_json()["task"]

    return _make
