"""Amazon's own career site, https://www.amazon.jobs. It's one board, so the
slug is just "amazon".

The search API (GET /en/search.json, what the site calls) filters by country:
only the Mexico openings are fetched, 100 per page (about 4 pages). Most are
warehouse and office roles; the job category ("Software Development",
"Solutions Architect"...) is the department, for the shared filters.

The API is public and has no published rate limit, so it's read gently: one
page at a time with a pause in between, and never more than MAX_JOBS (if the
country filter were ignored, the board has tens of thousands of jobs).
"""

import time
from datetime import datetime

from ..config import Source
from ..fetch import SourceError, get_json
from ..models import Job

API_URL = "https://www.amazon.jobs/en/search.json?normalized_country_code%5B%5D=MEX&result_limit={limit}&sort=recent&offset={offset}"
JOB_URL = "https://www.amazon.jobs{path}"
PAGE_SIZE = 100
PAUSE_SECONDS = 2
MAX_JOBS = 1000
_SCHEDULES = {"full-time": "Full-time", "part-time": "Part-time"}


def fetch_jobs(source: Source, get=get_json, sleep=time.sleep) -> tuple[list[Job], int]:
    jobs, skipped = {}, 0
    for raw in _postings(get, sleep):
        try:
            job = _normalize(raw, source)
        except (AttributeError, KeyError, TypeError, ValueError):
            skipped += 1
            continue
        jobs[job.job_id] = job  # a job posted while paging pushes the next ones a page down
    return list(jobs.values()), skipped


def _page(get, offset: int) -> dict:
    payload = get(API_URL.format(limit=PAGE_SIZE, offset=offset))
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list) or not isinstance(payload.get("hits"), int):
        raise SourceError("unexpected Amazon response: no 'jobs' or 'hits'")
    return payload


def _postings(get, sleep):
    first = _page(get, 0)
    if first["hits"] > MAX_JOBS:
        raise SourceError(f"Amazon returned {first['hits']} jobs: the Mexico filter was likely ignored")
    yield from first["jobs"]
    for offset in range(PAGE_SIZE, first["hits"], PAGE_SIZE):
        sleep(PAUSE_SECONDS)
        jobs = _page(get, offset)["jobs"]
        if not jobs:
            break
        yield from jobs


def _normalize(raw: dict, source: Source) -> Job:
    job_id, title, path = str(raw["id_icims"]).strip(), raw["title"].strip(), raw["job_path"]
    if not job_id or not title or not path.startswith("/"):
        raise ValueError("job without id, title or path")

    return Job(
        job_id=job_id,
        source=source.key,
        company=source.company,
        title=title,
        location=(raw.get("normalized_location") or raw.get("location") or "").strip(),
        department=(raw.get("job_category") or "").strip(),
        url=JOB_URL.format(path=path),
        published_at=_date(raw.get("posted_date")),
        countries=(raw["country_code"],) if raw.get("country_code") else (),
        employment_type=_SCHEDULES.get(raw.get("job_schedule_type") or "", ""),
    )


def _date(value) -> str:
    """"December  4, 2026" -> "2026-12-04"; empty if it can't be read."""
    try:
        return datetime.strptime(" ".join(str(value).split()), "%B %d, %Y").date().isoformat()
    except ValueError:
        return ""
