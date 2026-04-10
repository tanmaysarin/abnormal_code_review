# /models.py
from dataclasses import dataclass, field
from typing import Protocol, Dict, Any, Optional, Set


@dataclass
class Email:
    id: int
    subject: str
    body: str
    # REVIEW SEVERITY: MEDIUM
    # ISSUE: Free-form string status allows invalid lifecycle values.
    # PROPOSED FIX: Constrain status with an Enum or Literal-based state contract.
    status: str
    tags: Set[str] = field(default_factory=set) # use enum


@dataclass
class Task:
    id: str
    # REVIEW SEVERITY: MEDIUM
    # ISSUE: Task type is stringly typed and payload accepts Any-shaped data.
    # PROPOSED FIX: Define task kinds via Enum/Literal and use typed payload schemas.
    type: str
    payload: Dict[str, Any]


class Database(Protocol):
    """Interface for database operations."""

    def get_email_by_id(self, email_id: int) -> Optional[Email]: ...

    def update_email(self, email: Email) -> None: ...

    # REVIEW SEVERITY: HIGH
    # ISSUE: Raw query API can encourage unsafe SQL composition patterns.
    # PROPOSED FIX: Prefer parameterized query contracts and restrict raw SQL entry points.
    # REVIEW SEVERITY: MEDIUM
    # ISSUE: Unparameterized tuple annotation weakens type guarantees for query params.
    # PROPOSED FIX: Use an explicit typed tuple (or alias) to improve static safety.
    def execute_raw_query(self, query: str, params: Optional[tuple[Any, ...]] = None) -> None: ...


class EmailAPI(Protocol):
    """Interface for an external email sending service."""

    def send_alert(self, recipient: str, subject: str, body: str) -> None: ...


class TaskQueue(Protocol):
    """Interface for a task queue."""

    def get_task(self) -> Optional[Task]: ...

    def complete_task(self, task: Task) -> None: ...
