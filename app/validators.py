"""Input validation and sanitisation.

Every value that reaches the database passes through these functions first.
They return a *cleaned* copy of the data and raise ``ValidationError`` with
a per-field message dictionary when something is wrong.

Note on HTML/XSS: we store the user's text as-is (minus control characters)
and the frontend renders it with ``textContent``, which never interprets
HTML. Escaping at output time is the correct defence; escaping before
storage would corrupt the data.
"""
import re
from datetime import date

from .constants import (
    DESCRIPTION_MAX_LENGTH,
    PRIORITIES,
    SEARCH_MAX_LENGTH,
    SORT_KEYS,
    STATUSES,
    TITLE_MAX_LENGTH,
)

# ASCII control characters except tab (\x09), newline (\x0a) and carriage return (\x0d).
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_WHITESPACE = re.compile(r"\s+")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_TRUE_VALUES = {"1", "true", "yes", "on"}
_FALSE_VALUES = {"", "0", "false", "no", "off"}


class ValidationError(Exception):
    """Raised when client input is invalid. ``errors`` maps field -> message."""

    def __init__(self, errors):
        super().__init__("Validation failed")
        self.errors = errors


def sanitize_text(value, single_line=False):
    """Remove control characters and surrounding whitespace."""
    text = _CONTROL_CHARS.sub("", value)
    if single_line:
        text = _WHITESPACE.sub(" ", text)
    return text.strip()


def normalize_choice(value):
    """'In Progress', 'in-progress' and 'IN_PROGRESS' all become 'in_progress'."""
    return _WHITESPACE.sub("_", value.strip().lower()).replace("-", "_")


def _validate_choice(payload, field, allowed, default, partial, cleaned, errors):
    if field not in payload or payload[field] is None:
        if not partial:
            cleaned[field] = default
        elif field in payload:
            errors[field] = f"{field.capitalize()} cannot be null."
        return
    value = payload[field]
    normalized = normalize_choice(value) if isinstance(value, str) else None
    if normalized not in allowed:
        errors[field] = f"{field.capitalize()} must be one of: {', '.join(allowed)}."
    else:
        cleaned[field] = normalized


def validate_task_payload(payload, partial=False):
    """Validate a create (partial=False) or update (partial=True) request body."""
    if not isinstance(payload, dict):
        raise ValidationError({"body": "Request body must be a JSON object."})

    errors, cleaned = {}, {}

    # --- title (required on create) ---------------------------------------
    if not partial or "title" in payload:
        title = payload.get("title")
        title = sanitize_text(title, single_line=True) if isinstance(title, str) else ""
        if not title:
            errors["title"] = "Title is required."
        elif len(title) > TITLE_MAX_LENGTH:
            errors["title"] = f"Title must be at most {TITLE_MAX_LENGTH} characters."
        else:
            cleaned["title"] = title

    # --- description (optional) --------------------------------------------
    if "description" in payload:
        description = payload["description"]
        if description is None:
            cleaned["description"] = None
        elif not isinstance(description, str):
            errors["description"] = "Description must be a string."
        else:
            description = sanitize_text(description)
            if len(description) > DESCRIPTION_MAX_LENGTH:
                errors["description"] = (
                    f"Description must be at most {DESCRIPTION_MAX_LENGTH} characters."
                )
            else:
                cleaned["description"] = description or None
    elif not partial:
        cleaned["description"] = None

    # --- status & priority ---------------------------------------------------
    _validate_choice(payload, "status", STATUSES, "pending", partial, cleaned, errors)
    _validate_choice(payload, "priority", PRIORITIES, "medium", partial, cleaned, errors)

    # --- due date (optional, YYYY-MM-DD) ------------------------------------
    if "due_date" in payload:
        due = payload["due_date"]
        if due is None or (isinstance(due, str) and not due.strip()):
            cleaned["due_date"] = None
        elif not isinstance(due, str) or not _ISO_DATE.match(due.strip()):
            errors["due_date"] = "Due date must use the YYYY-MM-DD format."
        else:
            try:
                cleaned["due_date"] = date.fromisoformat(due.strip()).isoformat()
            except ValueError:
                errors["due_date"] = "Due date is not a valid calendar date."
    elif not partial:
        cleaned["due_date"] = None

    if errors:
        raise ValidationError(errors)
    if partial and not cleaned:
        raise ValidationError({
            "body": "Provide at least one field to update: "
                    "title, description, status, priority or due_date."
        })
    return cleaned


def validate_list_filters(args):
    """Validate query-string filters for GET /api/tasks."""
    errors, filters = {}, {}

    search = sanitize_text(args.get("search", ""), single_line=True)
    if len(search) > SEARCH_MAX_LENGTH:
        errors["search"] = f"Search must be at most {SEARCH_MAX_LENGTH} characters."
    filters["search"] = search or None

    for field, allowed in (("status", STATUSES), ("priority", PRIORITIES)):
        raw = args.get(field, "").strip()
        if not raw or raw.lower() == "all":
            filters[field] = None
            continue
        value = normalize_choice(raw)
        if value not in allowed:
            errors[field] = f"{field.capitalize()} must be one of: all, {', '.join(allowed)}."
        filters[field] = value

    sort = args.get("sort", "newest").strip().lower() or "newest"
    if sort not in SORT_KEYS:
        errors["sort"] = f"Sort must be one of: {', '.join(SORT_KEYS)}."
    filters["sort"] = sort

    overdue = args.get("overdue", "").strip().lower()
    if overdue in _TRUE_VALUES:
        filters["overdue"] = True
    elif overdue in _FALSE_VALUES:
        filters["overdue"] = False
    else:
        errors["overdue"] = "Overdue must be true or false."

    if errors:
        raise ValidationError(errors)
    return filters


def validate_limit(raw, default=10, maximum=50):
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ValidationError({"limit": "Limit must be an integer."}) from None
    if not 1 <= value <= maximum:
        raise ValidationError({"limit": f"Limit must be between 1 and {maximum}."})
    return value
