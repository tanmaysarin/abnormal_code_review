# /tests/tests.py
import unittest
from collections import deque
from typing import Any, Optional

from main import TaskWorker
from models import Task, Email


# Mock implementations for interfaces
class MockDatabase:
    def __init__(self):
        self._emails = {
            101: Email(
                id=101,
                subject="Your Invoice",
                body="An invoice is attached.",
                status="INBOX",
                tags=set(),
            ),
            102: Email(
                id=102,
                subject="Win a prize",
                body="You won the lottery!",
                status="INBOX",
                tags=set(),
            ),
        }
        self.last_query: Optional[str] = None
        self.last_params: Optional[tuple[Any, ...]] = None
        self.update_calls: list[int] = []

    def get_email_by_id(self, email_id: int) -> Optional[Email]:
        # REVIEW SEVERITY: MEDIUM
        # ISSUE: Returning mutable in-memory objects can hide missing persistence in production code.
        # PROPOSED FIX: Return copies or separately track persistence calls in assertions.
        return self._emails.get(email_id)

    def update_email(self, email: Email) -> None:
        if email.id in self._emails:
            self._emails[email.id] = email
            self.update_calls.append(email.id)

    def execute_raw_query(self, query: str, params: Optional[tuple[Any, ...]] = None) -> None:
        # REVIEW SEVERITY: MEDIUM
        # ISSUE: Mock accepts any SQL text and does not enforce safe query patterns.
        # PROPOSED FIX: Validate expected placeholder/params usage to catch insecure behavior.
        self.last_query = query
        self.last_params = params


class MockEmailAPI:
    def __init__(self):
        self.sent_alerts = []

    def send_alert(self, recipient: str, subject: str, body: str) -> None:
        self.sent_alerts.append({"to": recipient, "subject": subject, "body": body})


class MockTaskQueue:
    def __init__(self):
        self.tasks = deque()
        self.completed_tasks = []

    def add_task(self, task: Task):
        self.tasks.append(task)

    def get_task(self) -> Optional[Task]:
        return self.tasks.popleft() if self.tasks else None

    def complete_task(self, task: Task) -> None:
        self.completed_tasks.append(task)


class TestTaskWorker(unittest.TestCase):
    def setUp(self):
        self.db = MockDatabase()
        self.api = MockEmailAPI()
        self.queue = MockTaskQueue()
        self.worker = TaskWorker(self.queue, self.db, self.api)

    def test_analyze_content_adds_tags(self):
        task = Task(id="t1", type="ANALYZE_CONTENT", payload={"email_id": 101})

        result = self.worker._process_task(task)

        self.assertTrue(result)
        updated_email = self.db.get_email_by_id(101)
        self.assertIn("FINANCIAL", updated_email.tags)

    def test_mark_as_spam(self):
        task = Task(id="t2", type="MARK_AS_SPAM", payload={"email_id": 102})

        result = self.worker._process_task(task)

        self.assertTrue(result)
        # REVIEW SEVERITY: HIGH
        # ISSUE: The test reads updated_email but does not assert status persistence outcome.
        # PROPOSED FIX: Assert final status and persistence side effects explicitly.
        updated_email = self.db.get_email_by_id(102)
        self.assertIsNotNone(updated_email)
        self.assertEqual(updated_email.status, "SPAM")
        self.assertEqual(self.db.update_calls.count(102), 1)

    def test_forward_to_support(self):
        task = Task(id="t3", type="FORWARD_TO_SUPPORT", payload={"email_id": 101})

        result = self.worker._process_task(task)

        self.assertTrue(result)
        self.assertEqual(len(self.api.sent_alerts), 1)
        self.assertEqual(self.api.sent_alerts[0]["to"], "support@example.com")

    # REVIEW SEVERITY: HIGH
    # ISSUE: No negative-path coverage for malicious or malformed user_id payloads.
    # PROPOSED FIX: Add cases for missing keys, non-integer values, and injection-like strings.
    def test_log_user_activity(self):
        task = Task(
            id="t4", type="LOG_USER_ACTIVITY", payload={"email_id": 101, "user_id": 99}
        )

        result = self.worker._process_task(task)

        self.assertTrue(result)
        # REVIEW SEVERITY: MEDIUM
        # ISSUE: Assertion locks behavior to interpolated SQL text instead of safe parameterization.
        # PROPOSED FIX: Validate query template and params tuple separately.
        self.assertEqual(
            self.db.last_query,
            "INSERT INTO activity_logs (user_id, action) VALUES (%s, %s)",
        )
        self.assertEqual(self.db.last_params, (99, "processed_email"))

    def test_log_user_activity_missing_user_id_returns_false(self):
        task = Task(id="t5", type="LOG_USER_ACTIVITY", payload={"email_id": 101})

        result = self.worker._process_task(task)

        self.assertFalse(result)
        self.assertIsNone(self.db.last_query)
        self.assertIsNone(self.db.last_params)

    def test_log_user_activity_rejects_invalid_user_id_values(self):
        invalid_user_ids = [0, -1, True, "99", "1); DROP TABLE users; --", 4.2]

        for invalid_user_id in invalid_user_ids:
            with self.subTest(user_id=invalid_user_id):
                self.db.last_query = None
                self.db.last_params = None
                task = Task(
                    id="t6",
                    type="LOG_USER_ACTIVITY",
                    payload={"email_id": 101, "user_id": invalid_user_id},
                )

                result = self.worker._process_task(task)

                self.assertFalse(result)
                self.assertIsNone(self.db.last_query)
                self.assertIsNone(self.db.last_params)

    def test_process_task_missing_email_id_returns_false(self):
        task = Task(id="t7", type="ANALYZE_CONTENT", payload={})

        result = self.worker._process_task(task)

        self.assertFalse(result)

    def test_process_task_rejects_invalid_email_id_values(self):
        invalid_email_ids = [0, -1, True, "101", 3.14, None]

        for invalid_email_id in invalid_email_ids:
            with self.subTest(email_id=invalid_email_id):
                task = Task(
                    id="t8",
                    type="ANALYZE_CONTENT",
                    payload={"email_id": invalid_email_id},
                )

                result = self.worker._process_task(task)

                self.assertFalse(result)

    def test_process_task_email_not_found_returns_false(self):
        task = Task(id="t9", type="ANALYZE_CONTENT", payload={"email_id": 999})

        result = self.worker._process_task(task)

        self.assertFalse(result)

    def test_process_task_unknown_type_returns_false(self):
        task = Task(id="t10", type="UNKNOWN_TASK", payload={"email_id": 101})

        result = self.worker._process_task(task)

        self.assertFalse(result)
