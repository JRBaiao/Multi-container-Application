"""Unit tests for input validation and sanitisation."""
import pytest

from app.constants import DESCRIPTION_MAX_LENGTH, TITLE_MAX_LENGTH
from app.validators import (
    ValidationError,
    normalize_choice,
    sanitize_text,
    validate_limit,
    validate_list_filters,
    validate_task_payload,
)


def test_sanitize_text_removes_control_characters_but_keeps_newlines():
    assert sanitize_text("  a\x00b\x1fc\nd\te  ") == "abc\nd\te"


def test_sanitize_text_single_line_collapses_whitespace():
    assert sanitize_text("a \n\n b\t c", single_line=True) == "a b c"


@pytest.mark.parametrize("raw", ["in progress", "In-Progress", "IN_PROGRESS", "  in   progress "])
def test_normalize_choice(raw):
    assert normalize_choice(raw) == "in_progress"


def test_create_payload_applies_defaults():
    assert validate_task_payload({"title": "Hello"}) == {
        "title": "Hello",
        "description": None,
        "status": "pending",
        "priority": "medium",
        "due_date": None,
    }


def test_title_length_boundary():
    assert validate_task_payload({"title": "x" * TITLE_MAX_LENGTH})["title"] == "x" * TITLE_MAX_LENGTH
    with pytest.raises(ValidationError) as exc:
        validate_task_payload({"title": "x" * (TITLE_MAX_LENGTH + 1)})
    assert "title" in exc.value.errors


def test_description_too_long():
    with pytest.raises(ValidationError) as exc:
        validate_task_payload({"title": "t", "description": "d" * (DESCRIPTION_MAX_LENGTH + 1)})
    assert "description" in exc.value.errors


def test_blank_description_becomes_null():
    assert validate_task_payload({"title": "t", "description": "   "})["description"] is None


@pytest.mark.parametrize("value", [None, "", "  "])
def test_empty_due_date_becomes_null(value):
    assert validate_task_payload({"title": "t", "due_date": value})["due_date"] is None


def test_valid_due_date_is_kept():
    assert validate_task_payload({"title": "t", "due_date": "2028-02-29"})["due_date"] == "2028-02-29"


def test_impossible_calendar_date_is_rejected():
    with pytest.raises(ValidationError) as exc:
        validate_task_payload({"title": "t", "due_date": "2027-02-29"})
    assert exc.value.errors["due_date"] == "Due date is not a valid calendar date."


def test_title_must_be_a_string():
    with pytest.raises(ValidationError) as exc:
        validate_task_payload({"title": 123})
    assert "title" in exc.value.errors


def test_partial_update_only_returns_supplied_fields():
    assert validate_task_payload({"priority": "Low"}, partial=True) == {"priority": "low"}


def test_partial_update_ignores_unknown_and_readonly_fields():
    with pytest.raises(ValidationError) as exc:
        validate_task_payload({"id": 99, "created_at": "now"}, partial=True)
    assert "body" in exc.value.errors


def test_partial_update_rejects_null_status():
    with pytest.raises(ValidationError) as exc:
        validate_task_payload({"status": None}, partial=True)
    assert "status" in exc.value.errors


def test_list_filter_defaults():
    assert validate_list_filters({}) == {
        "search": None, "status": None, "priority": None, "sort": "newest", "overdue": False,
    }


def test_list_filter_search_length_limit():
    with pytest.raises(ValidationError) as exc:
        validate_list_filters({"search": "s" * 101})
    assert "search" in exc.value.errors


def test_validate_limit():
    assert validate_limit(None) == 10
    assert validate_limit("25") == 25
    with pytest.raises(ValidationError):
        validate_limit("100")
