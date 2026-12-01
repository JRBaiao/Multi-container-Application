"""REST API for tasks, statistics and activity.

| Method | Path                 | Success | Purpose                    |
|--------|----------------------|---------|----------------------------|
| GET    | /api/tasks           | 200     | List tasks (with filters)  |
| GET    | /api/tasks/<id>      | 200     | Get one task               |
| POST   | /api/tasks           | 201     | Create a task              |
| PUT    | /api/tasks/<id>      | 200     | Update a task              |
| DELETE | /api/tasks/<id>      | 200     | Delete a task              |
| GET    | /api/statistics      | 200     | Dashboard KPIs and charts  |
| GET    | /api/activity        | 200     | Recent activity feed       |
"""
from flask import Blueprint, jsonify, request, url_for
from werkzeug.exceptions import NotFound, UnsupportedMediaType

from .. import repository
from ..validators import (
    ValidationError,
    validate_limit,
    validate_list_filters,
    validate_task_payload,
)

api_bp = Blueprint("api", __name__)


def _json_body():
    """Return the parsed JSON body, or raise a 415/400 error."""
    if not request.is_json:
        raise UnsupportedMediaType("Content-Type must be application/json.")
    payload = request.get_json(silent=True)
    if payload is None:
        raise ValidationError({"body": "Request body must contain valid JSON."})
    return payload


def _not_found(task_id):
    return NotFound(f"Task {task_id} was not found.")


@api_bp.get("/tasks")
def list_tasks():
    filters = validate_list_filters(request.args)
    tasks = repository.list_tasks(**filters)
    return jsonify(count=len(tasks), tasks=tasks)


@api_bp.get("/tasks/<int:task_id>")
def get_task(task_id):
    task = repository.get_task(task_id)
    if task is None:
        raise _not_found(task_id)
    return jsonify(task)


@api_bp.post("/tasks")
def create_task():
    data = validate_task_payload(_json_body(), partial=False)
    task = repository.create_task(data)
    response = jsonify(message="Task created successfully.", task=task)
    response.status_code = 201
    response.headers["Location"] = url_for("api.get_task", task_id=task["id"])
    return response


@api_bp.put("/tasks/<int:task_id>")
def update_task(task_id):
    # PUT accepts any subset of fields, so the dashboard can change only the
    # status from the table without resending the whole task.
    changes = validate_task_payload(_json_body(), partial=True)
    task = repository.update_task(task_id, changes)
    if task is None:
        raise _not_found(task_id)
    return jsonify(message="Task updated successfully.", task=task)


@api_bp.delete("/tasks/<int:task_id>")
def delete_task(task_id):
    if not repository.delete_task(task_id):
        raise _not_found(task_id)
    return jsonify(message="Task deleted successfully.", id=task_id)


@api_bp.get("/statistics")
def statistics():
    return jsonify(repository.get_statistics())


@api_bp.get("/activity")
def activity():
    limit = validate_limit(request.args.get("limit"))
    items = repository.get_recent_activity(limit)
    return jsonify(count=len(items), activity=items)
