"""Sends the digest and alerts through SES (v2 API).

The notification address is the sender, and gets every digest and the alerts.
Subscribers get the digest only. Every address is a verified SES identity, so
the account can stay in the SES sandbox. Addresses are never logged or stored:
the pipeline and DynamoDB only see recipient ids, and SES error messages are
redacted before being raised.
"""

import hashlib
import logging
import re
from email.utils import formataddr

from botocore.exceptions import ClientError

from . import emails
from .models import NewJob, SourceAlert

logger = logging.getLogger(__name__)

SENDER_NAME = "ats-pulse"


class EmailError(RuntimeError):
    """SES rejected or failed a send. The message never contains the address."""


def recipient_id(address: str) -> str:
    """Stands for the address in DynamoDB and the logs. Changing it re-sends every open job."""
    return hashlib.sha256(address.strip().lower().encode()).hexdigest()[:16]


class SesNotifier:
    def __init__(self, client, address: str, logos: dict[str, str] | None = None, subscribers: list[str] = ()):
        """client: a boto3 sesv2 client. address: the sender identity. logos: company -> image URL.
        subscribers: more addresses that get the digest, each a verified identity too."""
        self.client = client
        self.address = address
        self.logos = logos or {}
        self.addresses = {recipient_id(a): a for a in (address, *subscribers)}

    @property
    def recipients(self) -> list[str]:
        """Ids of everyone who gets the digest, the notification address first."""
        return list(self.addresses)

    def send_digest(self, recipient: str, new_jobs: list[NewJob]) -> None:
        self._send("digest", emails.digest(new_jobs, logos=self.logos), self.addresses[recipient])

    def send_alert(self, alerts: list[SourceAlert]) -> None:
        self._send("alert", emails.alert(alerts), self.address)

    def _send(self, kind: str, email: emails.Email, to: str) -> None:
        body = {"Text": {"Data": email.text, "Charset": "UTF-8"}}
        if email.html:
            body["Html"] = {"Data": email.html, "Charset": "UTF-8"}
        try:
            response = self.client.send_email(
                FromEmailAddress=formataddr((SENDER_NAME, self.address)),
                Destination={"ToAddresses": [to]},
                Content={"Simple": {"Subject": {"Data": email.subject, "Charset": "UTF-8"}, "Body": body}},
            )
        except ClientError as exc:
            error = exc.response.get("Error", {})
            message = self.redact(f"SES {error.get('Code', 'error')}: {error.get('Message', '')}")
            raise EmailError(f"{kind} email not sent: {message}") from None  # drop the unredacted original
        logger.info("email sent", extra={"kind": kind, "message_id": response["MessageId"]})

    def redact(self, text: str) -> str:
        for address in self.addresses.values():
            text = re.sub(re.escape(address), "<email>", text, flags=re.IGNORECASE)
        return text
