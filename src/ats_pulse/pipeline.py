"""Per source: fetch -> Mexico -> engineering -> dedupe. Then notify and save.

A failing source is logged and counted in its health item; the others still run.
Each recipient gets a digest of the jobs they haven't been sent yet. The alert
and each digest are sent independently: if one email fails, the others still go
out, and the run raises at the end so the crash alarm fires.
"""

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial

from .adapters import ADAPTERS
from .config import Source
from .filters import is_engineering, is_mexico, mexico_location
from .models import NewJob, SourceAlert
from .store import MAX_ERROR_LENGTH, Store

logger = logging.getLogger(__name__)

ALERT_AFTER_FAILURES = 2  # alert once per outage, from this many failures in a row


class NotificationError(RuntimeError):
    """An email could not be sent. Raised after the run so the crash alarm fires."""


@dataclass
class SourceResult:
    source: Source
    fetched: int = 0
    mexico: int = 0
    engineering: int = 0
    new_jobs: list[NewJob] = field(default_factory=list)  # not yet sent to at least one recipient
    sent_to: dict[str, set[str]] = field(default_factory=dict)  # pk -> recipients that already got it
    errors: int = 0  # malformed postings skipped, plus 1 if the source failed
    error: str | None = None

    def log_fields(self) -> dict:
        fields = {
            "source": self.source.key,
            "company": self.source.company,
            "fetched": self.fetched,
            "mexico": self.mexico,
            "engineering": self.engineering,
            "new": len(self.new_jobs),
            "errors": self.errors,
        }
        if self.error:
            fields["error"] = self.error
        return fields


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def process_source(source: Source, store: Store, recipients: list[str], adapters=ADAPTERS) -> SourceResult:
    jobs, skipped = adapters[source.ats](source)
    mexico = [j for j in jobs if is_mexico(j)]
    engineering = [j for j in mexico if is_engineering(j, source.extras)]
    sent_to = store.sent_to([j.pk for j in engineering], legacy=recipients[0])
    new = [NewJob(j, mexico_location(j)) for j in engineering if not sent_to.get(j.pk, set()) >= set(recipients)]
    return SourceResult(source, len(jobs), len(mexico), len(engineering), new, sent_to, skipped)


def try_send(send, items: list, kind: str, failed: list[str]) -> bool:
    """Send one email. On failure log it, add it to failed and return False."""
    try:
        send(items)
    except Exception:
        logger.exception(f"{kind} email failed", extra={"items": len(items)})
        failed.append(kind)
        return False
    return True


def run(sources: list[Source], store: Store, notifier, adapters=ADAPTERS, now=utc_now) -> dict:
    results, alerts = [], []
    recipients = notifier.recipients  # ids, the notification address first

    for source in sources:
        try:
            result = process_source(source, store, recipients, adapters)
        except Exception as exc:  # any source failure must not stop the others
            error = f"{type(exc).__name__}: {exc}"[:MAX_ERROR_LENGTH]
            result = SourceResult(source, errors=1, error=error)
            failures, alert_sent = store.record_failure(source.company, error)
            # ">=" rather than "==": an alert whose email failed is retried next run
            if failures >= ALERT_AFTER_FAILURES and not alert_sent:
                alerts.append(SourceAlert(source.company, source.key, failures, error))
            logger.warning("source summary", extra=result.log_fields())
        else:
            store.record_success(source.company, now())
            logger.info("source summary", extra=result.log_fields())
        results.append(result)

    # Send every email before any bookkeeping, so neither a failed send nor a
    # failed DynamoDB write can hold back another email.
    failed_emails = []
    new_jobs = [n for r in results for n in r.new_jobs]
    sent_to = {pk: ids for r in results for pk, ids in r.sent_to.items()}
    alert_ok = bool(alerts) and try_send(notifier.send_alert, alerts, "alert", failed_emails)
    delivered: dict[str, list[str]] = {}  # pk -> recipients sent it in this run
    for recipient in recipients:
        theirs = [n for n in new_jobs if recipient not in sent_to.get(n.job.pk, set())]
        send = partial(notifier.send_digest, recipient)
        if theirs and try_send(send, theirs, f"digest to {recipient}", failed_emails):
            for n in theirs:
                delivered.setdefault(n.job.pk, []).append(recipient)

    # Save only after a digest went out, and only for its recipient: if sending
    # fails, the same jobs are picked up again next run instead of being lost.
    # Earlier recipients are written too: an item saved before sent_to existed
    # only implies the notification address got it.
    first_seen_at = now()
    for n in new_jobs:
        if n.job.pk in delivered:
            recipients_so_far = [*sent_to.get(n.job.pk, ()), *delivered[n.job.pk]]
            store.save_job(n.job, n.location, first_seen_at, recipients_so_far)
    # Mark only after the alert went out, so a failed alert is retried next run.
    if alert_ok:
        for alert in alerts:
            store.mark_alert_sent(alert.company)

    summary = {
        "sources": len(results),
        "failed_sources": sum(1 for r in results if r.error),
        "new": len(new_jobs),
        "alerts": len(alerts),
    }
    logger.info("run summary", extra={**summary, "failed_emails": failed_emails})
    if failed_emails:
        raise NotificationError(f"could not send: {', '.join(failed_emails)}")
    return summary
