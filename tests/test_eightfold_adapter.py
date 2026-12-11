import pytest

from ats_pulse.adapters import eightfold
from ats_pulse.config import Source
from ats_pulse.fetch import SourceError

from conftest import replay_get

ACME = Source(company="Acme", ats="eightfold", slug="acme.eightfold.ai/acme.com/Software Engineering")


def position(n, name="Software Engineer", **fields):
    return {
        "id": n,
        "name": name,
        "locations": ["Mexico", "Ciudad de México, CDMX, Mexico"],
        "standardizedLocations": ["MX", "Ciudad de México, CDMX, MX"],
        "postedTs": 1796072950,
        "department": "Software Engineering",
        "workLocationOption": "hybrid",
        "positionUrl": f"/careers/job/{n}",
        **fields,
    }


def response(positions):
    return {"status": 200, "data": {"positions": positions, "count": len(positions)}}


def test_normalizes_real_board(mercadolibre, mercadolibre_recording):
    jobs, skipped = eightfold.fetch_jobs(mercadolibre, get=replay_get(mercadolibre_recording))

    assert (len(jobs), skipped) == (4, 0)
    job = next(j for j in jobs if j.job_id == "45835140")
    assert job.title == "SR Data Science"
    assert job.location == "Distrito Federal,Mexico"  # the specific one, not just "mexico"
    assert job.secondary_locations == ("mexico",)
    assert job.countries == ("MX",)
    assert job.department == "IT"
    assert job.workplace_type == "On-site"
    assert job.url == "https://mercadolibre.eightfold.ai/careers/job/45835140?domain=mercadolibre.com"
    assert job.published_at == "2026-11-30T21:09:10+00:00"
    assert job.pk == "job#eightfold:mercadolibre.eightfold.ai/mercadolibre.com/IT#45835140"


def test_makes_one_request_for_the_newest_openings_in_the_department():
    """The API rate-limits hard, so there's no paging: one request per run."""
    requests = []

    def get(url):
        requests.append(url)
        return response([position(n) for n in range(10)])

    jobs, _ = eightfold.fetch_jobs(ACME, get=get)

    assert len(jobs) == 10
    assert requests == [
        "https://acme.eightfold.ai/api/pcsx/search?domain=acme.com&query=&location=Mexico&start=0"
        "&sort_by=timestamp&filter_department=Software%20Engineering"
    ]


def test_reads_optional_fields_leniently():
    jobs, _ = eightfold.fetch_jobs(
        ACME,
        get=lambda url: response(
            [position(1, locations=["Mexico"], standardizedLocations=None, postedTs=None, workLocationOption=None)]
        ),
    )

    assert [(j.location, j.countries, j.published_at, j.workplace_type) for j in jobs] == [("Mexico", (), "", "")]


def test_skips_malformed_positions():
    positions = [position(1), {"id": 2}, position(3, name="  "), position(""), position(5, positionUrl="https://evil.example")]

    jobs, skipped = eightfold.fetch_jobs(ACME, get=lambda url: response(positions))

    assert ([j.job_id for j in jobs], skipped) == (["1"], 4)


@pytest.mark.parametrize("payload", [None, [], {"data": None}, {"data": {"count": 3}}, {"status": 429}])
def test_unexpected_response_raises(payload):
    with pytest.raises(SourceError, match="unexpected Eightfold response"):
        eightfold.fetch_jobs(ACME, get=lambda url: payload)


@pytest.mark.parametrize("slug", ["acme", "acme.eightfold.ai", "acme.eightfold.ai/acme.com", "acme.eightfold.ai/acme/IT", "acme/acme.com/IT"])
def test_rejects_malformed_slug(slug):
    with pytest.raises(SourceError, match="<host>/<domain>/<department>"):
        eightfold.fetch_jobs(Source(company="Acme", ats="eightfold", slug=slug), get=lambda url: response([]))
