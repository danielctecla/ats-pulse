import boto3
import pytest
from botocore.exceptions import ClientError

from ats_pulse import handler, pipeline
from ats_pulse.adapters import ADAPTERS
from ats_pulse.config import Source
from ats_pulse.models import NewJob
from ats_pulse.notify import EmailError, SesNotifier, recipient_id

from conftest import EMAIL, OWNER, TABLE_NAME, FakeNotifier, make_job, sent_emails

ACME = Source(company="Acme", ats="fake", slug="acme")
SUB = "sub"
SUBSCRIBER = "friend@example.com"
OLD, NEW = make_job(job_id="old"), make_job(job_id="new")


def run(store, notifier, jobs):
    return pipeline.run([ACME], store, notifier, adapters={"fake": lambda source: (jobs, 0)})


def ids(digest):
    return [n.job.job_id for n in digest]


def save_like_before_subscribers(table, job):
    """An item from before sent_to existed: it went to the notification address."""
    table.put_item(Item=job.to_item(job.location, "2026-01-01T00:00:00+00:00"))


def test_new_subscriber_gets_open_jobs_the_owner_already_got(store, table):
    save_like_before_subscribers(table, OLD)
    notifier = FakeNotifier([OWNER, SUB])

    run(store, notifier, [OLD, NEW])

    assert [ids(d) for d in notifier.received[OWNER]] == [["new"]]
    assert [ids(d) for d in notifier.received[SUB]] == [["old", "new"]]
    item = table.get_item(Key={"pk": OLD.pk})["Item"]
    assert item["sent_to"] == {OWNER, SUB}
    assert item["first_seen_at"] == "2026-01-01T00:00:00+00:00"  # not overwritten

    run(store, notifier, [OLD, NEW])
    assert len(notifier.received[OWNER]) == len(notifier.received[SUB]) == 1  # nothing new for anyone


def test_failed_digest_is_retried_only_for_its_recipient(store, table):
    notifier = FakeNotifier([OWNER, SUB])
    notifier.unverified = {SUB}

    with pytest.raises(pipeline.NotificationError, match=f"digest to {SUB}"):
        run(store, notifier, [NEW])

    assert table.get_item(Key={"pk": NEW.pk})["Item"]["sent_to"] == {OWNER}

    notifier.unverified = set()
    run(store, notifier, [NEW])
    assert [ids(d) for d in notifier.received[OWNER]] == [["new"]]
    assert [ids(d) for d in notifier.received[SUB]] == [["new"]]


class RecordingClient:
    def __init__(self, error=None):
        self.calls, self.error = [], error

    def send_email(self, **kwargs):
        if self.error:
            raise ClientError({"Error": {"Code": "MessageRejected", "Message": self.error}}, "SendEmail")
        self.calls.append(kwargs)
        return {"MessageId": "m-1"}


def test_subscriber_gets_the_digest_from_the_notification_address_but_no_alerts():
    client = RecordingClient()
    notifier = SesNotifier(client, EMAIL, subscribers=[SUBSCRIBER])
    owner, sub = notifier.recipients

    notifier.send_digest(sub, [NewJob(make_job(), "Ciudad de México")])
    notifier.send_alert([])

    assert owner == recipient_id(EMAIL) and sub == recipient_id(SUBSCRIBER)
    assert [c["Destination"]["ToAddresses"] for c in client.calls] == [[SUBSCRIBER], [EMAIL]]
    assert all(EMAIL in c["FromEmailAddress"] for c in client.calls)


def test_subscriber_address_is_redacted_from_ses_errors():
    client = RecordingClient(error=f"Email address is not verified: {SUBSCRIBER.upper()}")
    notifier = SesNotifier(client, EMAIL, subscribers=[SUBSCRIBER])

    with pytest.raises(EmailError) as excinfo:
        notifier.send_digest(notifier.recipients[1], [NewJob(make_job(), "Ciudad de México")])

    assert SUBSCRIBER not in str(excinfo.value).lower()


def test_handler_emails_each_subscriber(table, ses, monkeypatch):
    ses.create_email_identity(EmailIdentity=SUBSCRIBER)
    monkeypatch.setenv("TABLE_NAME", TABLE_NAME)
    monkeypatch.setenv("NOTIFICATION_EMAIL", EMAIL)
    monkeypatch.setenv("SUBSCRIBER_EMAILS", SUBSCRIBER)
    monkeypatch.setattr(handler, "load_sources", lambda: [ACME])
    monkeypatch.setitem(ADAPTERS, "fake", lambda source: ([NEW], 0))

    handler.lambda_handler({}, None)

    assert sorted(m.destinations["ToAddresses"][0] for m in sent_emails()) == [SUBSCRIBER, EMAIL]
    assert boto3.resource("dynamodb").Table(TABLE_NAME).get_item(Key={"pk": NEW.pk})["Item"]["sent_to"] == {
        recipient_id(EMAIL),
        recipient_id(SUBSCRIBER),
    }
