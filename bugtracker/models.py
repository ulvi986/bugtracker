"""Domain model: the Bug entity, its enums, validation rules and domain errors."""
from dataclasses import dataclass
from enum import Enum


class Priority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

    @property
    def rank(self) -> int:
        """Numeric weight used for sorting (high = most urgent)."""
        return {"low": 1, "medium": 2, "high": 3}[self.value]


class Status(str, Enum):
    OPEN = "Open"
    IN_PROGRESS = "In Progress"
    CLOSED = "Closed"


class Validity(str, Enum):
    """Result of triage: is the report a real bug or not?"""
    UNKNOWN = "unknown"
    VALID = "valid"
    INVALID = "invalid"


# ---- Domain errors (mapped to HTTP codes in api.py) -------------------------
class ValidationError(ValueError):
    """Input is wrong (HTTP 400)."""


class NotFoundError(LookupError):
    """Entity does not exist (HTTP 404)."""


class ConflictError(Exception):
    """A business rule forbids the action (HTTP 409)."""


# ---- Validation rules --------------------------------------------------------
TITLE_MIN = 3
TITLE_MAX = 120
DESCRIPTION_MAX = 2000


@dataclass
class Bug:
    id: int
    title: str
    description: str
    priority: Priority
    status: Status = Status.OPEN
    validity: Validity = Validity.UNKNOWN
    created_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "priority": self.priority.value,
            "status": self.status.value,
            "validity": self.validity.value,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


def parse_priority(value) -> Priority:
    try:
        return Priority(str(value).strip().lower())
    except ValueError:
        raise ValidationError("priority must be one of: low, medium, high") from None


_STATUS_ALIASES = {
    "open": Status.OPEN,
    "in progress": Status.IN_PROGRESS,
    "inprogress": Status.IN_PROGRESS,
    "closed": Status.CLOSED,
}


def parse_status(value) -> Status:
    key = str(value).strip().lower().replace("_", " ").replace("-", " ")
    if key not in _STATUS_ALIASES:
        raise ValidationError("status must be one of: Open, In Progress, Closed")
    return _STATUS_ALIASES[key]


def parse_validity(value) -> Validity:
    try:
        return Validity(str(value).strip().lower())
    except ValueError:
        raise ValidationError("validity must be one of: unknown, valid, invalid") from None


def validate_new_bug(title, description, priority) -> tuple:
    """Return cleaned (title, description, Priority) or raise ValidationError."""
    if not isinstance(title, str) or not title.strip():
        raise ValidationError("title is required")
    title = title.strip()
    if not TITLE_MIN <= len(title) <= TITLE_MAX:
        raise ValidationError(f"title must be {TITLE_MIN}-{TITLE_MAX} characters")
    description = "" if description is None else str(description).strip()
    if len(description) > DESCRIPTION_MAX:
        raise ValidationError(f"description must be at most {DESCRIPTION_MAX} characters")
    return title, description, parse_priority(priority)
