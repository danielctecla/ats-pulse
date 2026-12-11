"""Eightfold career sites: https://<host>/careers?domain=<domain>

The slug is "<host>/<domain>/<department>", e.g.
"acme.eightfold.ai/acme.com/Engineering": the department is one of the board's
own "Department" filter values, as shown on its careers page.

The search API (GET /api/pcsx/search, what the careers page calls) returns 10
jobs per page and rate-limits hard: a second request a few seconds after the
first gets a 429, and the IP stays blocked for minutes. So each run makes one
request: Mexico openings in that department, newest first. Runs are hours
apart, so only more than 10 new openings in between would be missed; the
older ones were stored on earlier runs.
"""

import urllib.parse
from datetime import UTC, datetime

from ..config import Source
from ..fetch import SourceError, get_json
from ..models import Job

API_URL = (
    "https://{host}/api/pcsx/search?domain={domain}&query=&location=Mexico&start=0"
    "&sort_by=timestamp&filter_department={department}"
)
JOB_URL = "https://{host}{path}?domain={domain}"
_WORKPLACES = {"onsite": "On-site", "hybrid": "Hybrid", "remote": "Remote"}


def fetch_jobs(source: Source, get=get_json) -> tuple[list[Job], int]:
    host, domain, department = _parse_slug(source.slug)
    payload = get(API_URL.format(host=host, domain=domain, department=urllib.parse.quote(department, safe="")))
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict) or not isinstance(data.get("positions"), list):
        raise SourceError("unexpected Eightfold response: no 'data.positions'")

    jobs, skipped = [], 0
    for raw in data["positions"]:
        try:
            jobs.append(_normalize(raw, source, host, domain))
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError, OSError):
            skipped += 1
    return jobs, skipped


def _parse_slug(slug: str) -> tuple[str, str, str]:
    host, _, rest = slug.partition("/")
    domain, _, department = rest.partition("/")
    if "." not in host or "." not in domain or not department:
        raise SourceError(f"Eightfold slug must look like <host>/<domain>/<department>, got {slug!r}")
    return host, domain, department


def _normalize(raw: dict, source: Source, host: str, domain: str) -> Job:
    job_id, title, path = str(raw["id"]).strip(), raw["name"].strip(), raw["positionUrl"]
    if not job_id or not title or not path.startswith("/"):
        raise ValueError("job without id, title or path")

    # locations: ["mexico", "Distrito Federal,Mexico"]; the most specific one has a comma
    locations = [loc.strip() for loc in raw.get("locations") or [] if loc and loc.strip()]
    primary = next((loc for loc in locations if "," in loc), locations[0] if locations else "")
    # standardizedLocations: ["MX", "México D.F., CDMX, MX"], ending in the country code
    countries = {loc.rsplit(",", 1)[-1].strip() for loc in raw.get("standardizedLocations") or [] if loc}

    posted = raw.get("postedTs")
    return Job(
        job_id=job_id,
        source=source.key,
        company=source.company,
        title=title,
        location=primary,
        department=(raw.get("department") or "").strip(),
        url=JOB_URL.format(host=host, path=path, domain=domain),
        published_at=datetime.fromtimestamp(posted, UTC).isoformat(timespec="seconds") if posted else "",
        secondary_locations=tuple(loc for loc in locations if loc != primary),
        countries=tuple(sorted(countries)),
        workplace_type=_WORKPLACES.get(raw.get("workLocationOption") or "", ""),
    )
