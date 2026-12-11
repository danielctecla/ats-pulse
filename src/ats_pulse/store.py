"""DynamoDB access: jobs (and who got them) and source health, in one table keyed by pk.

Uses only the actions the Lambda role allows: BatchGetItem, GetItem, PutItem, UpdateItem.
"""

import time

from .models import Job

BATCH_GET_LIMIT = 100  # DynamoDB maximum keys per BatchGetItem
MAX_ERROR_LENGTH = 500


class Store:
    def __init__(self, table):
        """table: a boto3 DynamoDB Table resource."""
        self.table = table
        # The resource's client serializes plain Python values (no {"S": ...} wrappers)
        self.client = table.meta.client

    # --- jobs -------------------------------------------------------------
    def sent_to(self, pks: list[str], legacy: str) -> dict[str, set[str]]:
        """Who already got each of these jobs: pk -> recipient ids, for the pks in the table.

        Read with BatchGetItem, 100 at a time. Items saved before sent_to existed
        have none: they went to the notification address, whose id is legacy.
        """
        unique = list(dict.fromkeys(pks))  # BatchGetItem rejects duplicate keys
        found: dict[str, set[str]] = {}
        for start in range(0, len(unique), BATCH_GET_LIMIT):
            request = {
                self.table.name: {
                    "Keys": [{"pk": pk} for pk in unique[start : start + BATCH_GET_LIMIT]],
                    "ProjectionExpression": "pk, sent_to",
                }
            }
            for attempt in range(5):
                response = self.client.batch_get_item(RequestItems=request)
                for item in response["Responses"].get(self.table.name, []):
                    found[item["pk"]] = set(item.get("sent_to", {legacy}))
                request = response.get("UnprocessedKeys") or {}
                if not request:
                    break
                time.sleep(0.1 * 2**attempt)  # throttled: back off and retry the rest
            else:
                raise RuntimeError("DynamoDB left keys unprocessed after 5 attempts")
        return found

    def save_job(self, job: Job, location: str, first_seen_at: str, recipients: list[str]) -> None:
        """Add recipients to the job's sent_to. Fields already stored are never overwritten."""
        fields = job.to_item(location, first_seen_at)
        del fields["pk"]
        self.table.update_item(
            Key={"pk": job.pk},
            UpdateExpression="SET "
            + ", ".join(f"#{name} = if_not_exists(#{name}, :{name})" for name in fields)
            + " ADD sent_to :recipients",
            ExpressionAttributeNames={f"#{name}": name for name in fields},  # location, source: reserved words
            ExpressionAttributeValues={**{f":{name}": value for name, value in fields.items()}, ":recipients": set(recipients)},
        )

    # --- source health ----------------------------------------------------
    def record_failure(self, company: str, error: str) -> tuple[int, bool]:
        """Increment consecutive_failures. Returns (failures, alert_sent) for this outage."""
        response = self.table.update_item(
            Key={"pk": f"health#{company}"},
            UpdateExpression="ADD consecutive_failures :one SET last_error = :error",
            ExpressionAttributeValues={":one": 1, ":error": error[:MAX_ERROR_LENGTH]},
            ReturnValues="ALL_NEW",  # same write cost, and includes alert_sent
        )
        item = response["Attributes"]
        return int(item["consecutive_failures"]), bool(item.get("alert_sent", False))

    def mark_alert_sent(self, company: str) -> None:
        """Called only after the alert email went out, so a failed send is retried next run."""
        self.table.update_item(
            Key={"pk": f"health#{company}"},
            UpdateExpression="SET alert_sent = :true",
            ExpressionAttributeValues={":true": True},
        )

    def record_success(self, company: str, now: str) -> None:
        """Reset the counter and re-arm the alert for the next outage."""
        self.table.update_item(
            Key={"pk": f"health#{company}"},
            UpdateExpression="SET consecutive_failures = :zero, last_success_at = :now REMOVE alert_sent",
            ExpressionAttributeValues={":zero": 0, ":now": now},
        )
