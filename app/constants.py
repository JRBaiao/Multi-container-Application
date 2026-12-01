"""Shared domain constants used by validation, SQL and the API."""

STATUSES = ("pending", "in_progress", "completed")
PRIORITIES = ("low", "medium", "high")

STATUS_LABELS = {
    "pending": "Pending",
    "in_progress": "In progress",
    "completed": "Completed",
}

FIELD_LABELS = {
    "title": "title",
    "description": "description",
    "status": "status",
    "priority": "priority",
    "due_date": "due date",
}

# Fields a client is allowed to change. Anything else in a request is ignored.
UPDATABLE_FIELDS = ("title", "description", "status", "priority", "due_date")

# Allowed values for the ?sort= query parameter.
SORT_KEYS = ("newest", "oldest", "due_date", "priority", "title", "updated")

TITLE_MAX_LENGTH = 150
DESCRIPTION_MAX_LENGTH = 2000
SEARCH_MAX_LENGTH = 100
