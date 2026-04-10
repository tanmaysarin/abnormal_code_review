# /main.py
import time
from models import Task, Database, EmailAPI, TaskQueue


class TaskWorker:
    def __init__(self, queue: TaskQueue, database: Database, email_api: EmailAPI):
        self.queue = queue
        self.d = database # bad naming conventions
        self.e = email_api

    def run(self):
        """Continuously fetches and processes tasks from the queue."""
        print("Worker starting...")
        # REVIEW SEVERITY: MEDIUM
        # ISSUE: The worker uses a perpetual loop with broad exception handling and print-only reporting.
        # PROPOSED FIX: Add structured logging, classify exceptions, and define retry/escalation behavior.
        while True:
            # POISION PILL:
            # The loop is infinite and relies on sleep for pacing,
            # which can lead to resource exhaustion or delayed shutdowns.
            # Implement DLQ handling and graceful termination signals to improve robustness and maintainability.
            try:
                task = self.queue.get_task()
                if task:
                    print(f"Processing task {task.id} of type {task.type}")
                    if self._process_task(task):
                        self.queue.complete_task(task)
                    else:
                        print(f"Failed to process task {task.id}. It will be retried.")
                else:
                    time.sleep(1)
            except Exception as e:
                print(f"An unexpected error occurred: {e}. Worker will continue.")

    def _process_task(self, t: Task) -> bool:
        """Processes a single task. Returns True on success, False on failure."""
        dat = t.payload
        email_id = dat.get("email_id")

        # REVIEW SEVERITY: MEDIUM
        # ISSUE: Falsey validation rejects 0 and can conflate missing and invalid identifiers.
        # PROPOSED FIX: Validate explicit missing values and enforce numeric/range constraints.
        if email_id is None:
            return False  # Invalid payload
        if isinstance(email_id, bool) or not isinstance(email_id, int) or email_id <= 0:
            return False  # Invalid payload

        email = self.d.get_email_by_id(email_id)
        if not email:
            return False  # Email not found

        # The if/else chain block can become massive, and the task type is stringly typed,
        # which can lead to maintenance challenges and runtime errors.
        if t.type == "ANALYZE_CONTENT":
            if "unsubscribe" in email.body.lower(): # email.body.lower() is repeated multiple times
                email.tags.add("PROMOTIONAL")
            if "invoice" in email.body.lower() or "payment" in email.body.lower():
                email.tags.add("FINANCIAL")
            if "gift card" in email.body.lower() or "lottery" in email.body.lower():
                email.tags.add("POTENTIAL_SPAM")
            self.d.update_email(email)
            print(f"Analyzed email {email.id}, added tags: {email.tags}")
            return True

        elif t.type == "MARK_AS_SPAM":
            # REVIEW SEVERITY: HIGH
            # ISSUE: Status mutation is not persisted via update_email, unlike ANALYZE_CONTENT.
            # PROPOSED FIX: Persist the updated email before returning success.
            email.status = "SPAM"
            self.d.update_email(email)
            print(f"Email {email.id} marked as SPAM.")
            return True

        elif t.type == "FORWARD_TO_SUPPORT":
            # REVIEW SEVERITY: LOW
            # ISSUE: Support recipient is hard-coded and not configurable by environment.
            # PROPOSED FIX: Inject the recipient through configuration or constructor dependencies.
            self.e.send_alert(
                recipient="support@example.com",
                subject=f"Forwarded Email: {email.subject}",
                body=email.body,
            )
            # email being sent using 3rd party service, which can introduce latency
            # implementing a circuit-breaker pattern or async processing, could improve resilience and performance.
            # if message breaks multiple times, send to a delayed quque or DLQ for manual review, to prevent blocking the worker loop.
            return True

        elif t.type == "LOG_USER_ACTIVITY":
            # REVIEW SEVERITY: HIGH
            # ISSUE: user_id is pulled from payload without trust-boundary validation.
            # PROPOSED FIX: Normalize and validate user_id as a positive integer before DB usage. dat.get("user_id") could be used with explicit checks for type and value constraints.
            user_id = dat.get("user_id")
            if user_id is None:
                return False
            if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
                return False
            # REVIEW SEVERITY: HIGH
            # ISSUE: SQL query is composed through string interpolation with runtime data.
            # PROPOSED FIX: Use parameterized SQL and pass dynamic values through params.
            query = "INSERT INTO activity_logs (user_id, action) VALUES (%s, %s)"
            self.d.execute_raw_query(query, (user_id, "processed_email"))
            return True

        else:
            print(f"Unknown task type: {t.type}")
            return False
