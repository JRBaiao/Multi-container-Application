"""API tests: status codes, validation, error handling and security headers."""
import pymysql
import pytest

from app import db, repository


# --------------------------------------------------------------------------- #
# Pages and health check
# --------------------------------------------------------------------------- #
def test_index_serves_dashboard_with_csp(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"TaskFlow" in response.data
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]
    assert response.headers["X-Frame-Options"] == "DENY"


def test_health_reports_healthy_when_database_responds(client, monkeypatch):
    monkeypatch.setattr(db, "ping", lambda: None)
    response = client.get("/health")
    assert response.status_code == 200
    body = response.get_json()
    assert body["status"] == "healthy"
    assert body["database"] == "connected"


def test_health_reports_503_when_database_is_down(client, monkeypatch):
    def broken_ping():
        raise pymysql.err.OperationalError(2003, "Can't connect")

    monkeypatch.setattr(db, "ping", broken_ping)
    response = client.get("/health")
    assert response.status_code == 503
    assert response.get_json()["status"] == "unhealthy"


# --------------------------------------------------------------------------- #
# POST /api/tasks
# --------------------------------------------------------------------------- #
def test_create_task_returns_201_and_location(client):
    response = client.post("/api/tasks", json={"title": "Configure volume", "due_date": "2030-01-15"})
    assert response.status_code == 201
    task = response.get_json()["task"]
    assert response.headers["Location"].endswith(f"/api/tasks/{task['id']}")
    assert task["title"] == "Configure volume"
    assert task["status"] == "pending"      # default
    assert task["priority"] == "medium"     # default
    assert task["due_date"] == "2030-01-15"
    assert task["description"] is None


def test_create_task_sanitizes_and_normalizes_input(client):
    response = client.post("/api/tasks", json={
        "title": "  Deploy\x00   the   stack  ",
        "description": "  line one\nline two\x07  ",
        "status": "In Progress",
        "priority": "HIGH",
    })
    assert response.status_code == 201
    task = response.get_json()["task"]
    assert task["title"] == "Deploy the stack"
    assert task["description"] == "line one\nline two"
    assert task["status"] == "in_progress"
    assert task["priority"] == "high"


def test_create_task_keeps_html_as_plain_text(client):
    title = "<script>alert('x')</script>"
    response = client.post("/api/tasks", json={"title": title})
    assert response.status_code == 201
    # Stored verbatim; the frontend renders it with textContent, never as HTML.
    assert response.get_json()["task"]["title"] == title


def test_create_task_requires_title(client):
    response = client.post("/api/tasks", json={"title": "   "})
    assert response.status_code == 400
    body = response.get_json()
    assert body["error"] == "Validation failed."
    assert "title" in body["details"]


def test_create_task_reports_every_invalid_field(client):
    response = client.post("/api/tasks", json={
        "title": "x" * 151,
        "status": "done",
        "priority": 3,
        "due_date": "2024-02-30",
    })
    assert response.status_code == 400
    details = response.get_json()["details"]
    assert set(details) == {"title", "status", "priority", "due_date"}


@pytest.mark.parametrize("due_date", ["15/01/2030", "2030-1-5", "tomorrow", 20300115])
def test_create_task_rejects_bad_date_formats(client, due_date):
    response = client.post("/api/tasks", json={"title": "Dated", "due_date": due_date})
    assert response.status_code == 400
    assert "due_date" in response.get_json()["details"]


def test_create_task_requires_json_content_type(client):
    response = client.post("/api/tasks", data="title=hello",
                           content_type="application/x-www-form-urlencoded")
    assert response.status_code == 415
    assert "application/json" in response.get_json()["error"]


def test_create_task_rejects_malformed_json(client):
    response = client.post("/api/tasks", data="{not json", content_type="application/json")
    assert response.status_code == 400
    assert "body" in response.get_json()["details"]


def test_create_task_rejects_non_object_body(client):
    response = client.post("/api/tasks", json=["a", "b"])
    assert response.status_code == 400
    assert "body" in response.get_json()["details"]


def test_oversized_request_is_rejected(client):
    response = client.post("/api/tasks", json={"title": "big", "description": "x" * 70_000})
    assert response.status_code == 413


# --------------------------------------------------------------------------- #
# GET /api/tasks and /api/tasks/<id>
# --------------------------------------------------------------------------- #
def test_get_task_by_id(client, make_task):
    created = make_task(title="Find me")
    response = client.get(f"/api/tasks/{created['id']}")
    assert response.status_code == 200
    assert response.get_json()["title"] == "Find me"


def test_get_missing_task_returns_json_404(client):
    response = client.get("/api/tasks/9999")
    assert response.status_code == 404
    assert response.get_json() == {"error": "Task 9999 was not found."}


def test_list_tasks_returns_count_and_items(client, make_task):
    make_task(title="One")
    make_task(title="Two")
    response = client.get("/api/tasks")
    assert response.status_code == 200
    body = response.get_json()
    assert body["count"] == 2
    assert {t["title"] for t in body["tasks"]} == {"One", "Two"}


def test_list_tasks_passes_validated_filters_to_repository(client, fake_repo):
    response = client.get("/api/tasks?search=%20docs%20&status=in-progress"
                          "&priority=HIGH&sort=due_date&overdue=true")
    assert response.status_code == 200
    assert fake_repo.list_calls[-1] == {
        "search": "docs",
        "status": "in_progress",
        "priority": "high",
        "overdue": True,
        "sort": "due_date",
    }


def test_list_tasks_treats_all_as_no_filter(client, fake_repo):
    client.get("/api/tasks?status=all&priority=all")
    assert fake_repo.list_calls[-1]["status"] is None
    assert fake_repo.list_calls[-1]["priority"] is None


def test_list_tasks_rejects_invalid_filters(client):
    response = client.get("/api/tasks?status=archived&priority=urgent&sort=drop&overdue=maybe")
    assert response.status_code == 400
    assert set(response.get_json()["details"]) == {"status", "priority", "sort", "overdue"}


def test_list_tasks_filters_by_search(client, make_task):
    make_task(title="Configure MySQL")
    make_task(title="Style the dashboard")
    body = client.get("/api/tasks?search=mysql").get_json()
    assert body["count"] == 1
    assert body["tasks"][0]["title"] == "Configure MySQL"


# --------------------------------------------------------------------------- #
# PUT /api/tasks/<id>
# --------------------------------------------------------------------------- #
def test_update_task_partially(client, make_task):
    task = make_task(title="Original", priority="low")
    response = client.put(f"/api/tasks/{task['id']}", json={"status": "completed"})
    assert response.status_code == 200
    updated = response.get_json()["task"]
    assert updated["status"] == "completed"
    assert updated["title"] == "Original"
    assert updated["priority"] == "low"


def test_update_task_can_clear_optional_fields(client, make_task):
    task = make_task(description="Something", due_date="2030-05-01")
    response = client.put(f"/api/tasks/{task['id']}", json={"description": "", "due_date": None})
    assert response.status_code == 200
    updated = response.get_json()["task"]
    assert updated["description"] is None
    assert updated["due_date"] is None


def test_update_task_requires_at_least_one_field(client, make_task):
    task = make_task()
    response = client.put(f"/api/tasks/{task['id']}", json={"unknown": "value"})
    assert response.status_code == 400
    assert "body" in response.get_json()["details"]


def test_update_task_validates_values(client, make_task):
    task = make_task()
    response = client.put(f"/api/tasks/{task['id']}", json={"title": "", "status": None})
    assert response.status_code == 400
    assert set(response.get_json()["details"]) == {"title", "status"}


def test_update_missing_task_returns_404(client):
    response = client.put("/api/tasks/424242", json={"status": "completed"})
    assert response.status_code == 404


# --------------------------------------------------------------------------- #
# DELETE /api/tasks/<id>
# --------------------------------------------------------------------------- #
def test_delete_task_then_it_is_gone(client, make_task):
    task = make_task()
    response = client.delete(f"/api/tasks/{task['id']}")
    assert response.status_code == 200
    assert response.get_json() == {"message": "Task deleted successfully.", "id": task["id"]}
    assert client.get(f"/api/tasks/{task['id']}").status_code == 404
    assert client.delete(f"/api/tasks/{task['id']}").status_code == 404


# --------------------------------------------------------------------------- #
# Statistics and activity
# --------------------------------------------------------------------------- #
def test_statistics_reflect_changes(client, make_task):
    make_task(status="completed", priority="high")
    make_task(status="pending", priority="low")
    stats = client.get("/api/statistics").get_json()
    assert stats["total"] == 2
    assert stats["completed"] == 1
    assert stats["completion_rate"] == 50.0
    assert stats["by_priority"] == {"low": 1, "medium": 0, "high": 1}
    assert set(stats) >= {"total", "completed", "pending", "in_progress", "overdue",
                          "by_status", "by_priority"}


def test_activity_feed_and_limit(client, make_task):
    for i in range(3):
        make_task(title=f"Task {i}")
    body = client.get("/api/activity?limit=2").get_json()
    assert body["count"] == 2
    assert body["activity"][0]["action"] == "created"


@pytest.mark.parametrize("limit", ["0", "51", "abc"])
def test_activity_rejects_bad_limit(client, limit):
    response = client.get(f"/api/activity?limit={limit}")
    assert response.status_code == 400


# --------------------------------------------------------------------------- #
# Error handling
# --------------------------------------------------------------------------- #
def test_unknown_api_route_returns_json_404(client):
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    assert response.is_json


def test_wrong_method_returns_405_with_allow_header(client):
    response = client.patch("/api/tasks/1", json={"status": "completed"})
    assert response.status_code == 405
    assert "PUT" in response.headers["Allow"]


def test_database_outage_returns_503_without_leaking_details(client, monkeypatch):
    def unavailable(**_kwargs):
        raise pymysql.err.OperationalError(2003, "Can't connect to MySQL server on 'db' (secret)")

    monkeypatch.setattr(repository, "list_tasks", unavailable)
    response = client.get("/api/tasks")
    assert response.status_code == 503
    assert "secret" not in response.get_data(as_text=True)


def test_unexpected_error_returns_generic_500(client, monkeypatch):
    def explode():
        raise RuntimeError("internal stack detail")

    monkeypatch.setattr(repository, "get_statistics", explode)
    response = client.get("/api/statistics")
    assert response.status_code == 500
    assert response.get_json() == {"error": "An unexpected error occurred."}


def test_api_responses_are_not_cached(client):
    response = client.get("/api/tasks")
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
