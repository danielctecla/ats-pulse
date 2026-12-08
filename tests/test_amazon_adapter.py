import pytest

from ats_pulse.adapters import amazon
from ats_pulse.config import Source
from ats_pulse.fetch import SourceError

from conftest import replay_get

ACME = Source(company="Acme", ats="amazon", slug="amazon")


def posting(n, title="Software Development Engineer", **fields):
    return {
        "id_icims": str(n),
        "title": title,
        "job_category": "Software Development",
        "normalized_location": "Mexico City, Mexico City, MEX",
        "country_code": "MEX",
        "job_path": f"/en/jobs/{n}/software-development-engineer",
        "posted_date": "December  4, 2026",
        "job_schedule_type": "full-time",
        **fields,
    }


def fake_board(postings, hits=None):
    """Pages like the real API: 100 at a time, the total on every page. Returns (get, offsets)."""
    offsets = []

    def get(url):
        assert "normalized_country_code%5B%5D=MEX" in url
        offset = int(url.rsplit("offset=", 1)[1])
        offsets.append(offset)
        page = postings[offset : offset + amazon.PAGE_SIZE]
        return {"error": None, "hits": len(postings) if hits is None else hits, "jobs": page}

    return get, offsets


def test_normalizes_real_board(amazon_source, amazon_recording):
    jobs, skipped = amazon.fetch_jobs(amazon_source, get=replay_get(amazon_recording), sleep=None)

    assert (len(jobs), skipped) == (62, 0)
    job = next(j for j in jobs if j.job_id == "10543111")
    assert job.title == "Senior Software Development Engineer (Tech L), DSO (Demand Science Optimization)"
    assert job.location == "Mexico City, Mexico City, MEX"
    assert job.department == "Software Development"  # the job category
    assert job.countries == ("MEX",)
    assert job.url == (
        "https://www.amazon.jobs/en/jobs/10543111/senior-software-development-engineer-tech-l-dso-demand-science-optimization"
    )
    assert job.published_at == "2026-09-15"  # from "September 15, 2026"
    assert job.employment_type == "Full-time"
    assert job.pk == "job#amazon:amazon#10543111"
    assert all(j.published_at for j in jobs)


def test_pages_through_all_results_with_a_pause_between_pages():
    get, offsets = fake_board([posting(n) for n in range(250)])
    pauses = []

    jobs, _ = amazon.fetch_jobs(ACME, get=get, sleep=pauses.append)

    assert len(jobs) == 250
    assert offsets == [0, 100, 200]
    assert pauses == [amazon.PAUSE_SECONDS] * 2  # before each page but the first


def test_keeps_one_copy_of_a_job_pushed_to_the_next_page():
    postings = [posting(n) for n in range(150)]
    pages = {
        "0": {"hits": 150, "jobs": postings[:100]},
        "100": {"hits": 151, "jobs": postings[99:]},
    }

    jobs, _ = amazon.fetch_jobs(ACME, get=lambda url: pages[url.rsplit("offset=", 1)[1]], sleep=lambda s: None)

    assert sorted(int(j.job_id) for j in jobs) == list(range(150))


def test_stops_at_an_empty_page():
    requests = []

    def get(url):
        requests.append(url)
        return {"hits": 500, "jobs": [posting(n) for n in range(100)] if len(requests) == 1 else []}

    jobs, _ = amazon.fetch_jobs(ACME, get=get, sleep=lambda s: None)

    assert (len(jobs), len(requests)) == (100, 2)


def test_refuses_to_page_through_the_whole_board():
    """If the country filter stopped working, paging would mean hundreds of requests."""
    get, offsets = fake_board([posting(1)], hits=12000)

    with pytest.raises(SourceError, match="Mexico filter"):
        amazon.fetch_jobs(ACME, get=get, sleep=lambda s: None)
    assert offsets == [0]


def test_reads_dates_and_schedules():
    get, _ = fake_board(
        [
            posting(1, posted_date="December  4, 2026"),
            posting(2, posted_date="November 23, 2026", job_schedule_type="part-time"),
            posting(3, posted_date="3 days ago", job_schedule_type=None),
        ]
    )

    jobs, _ = amazon.fetch_jobs(ACME, get=get, sleep=None)

    assert [(j.published_at, j.employment_type) for j in jobs] == [
        ("2026-12-04", "Full-time"),
        ("2026-11-23", "Part-time"),
        ("", ""),
    ]


def test_skips_malformed_postings():
    get, _ = fake_board(
        [posting(1), {"id_icims": "2"}, posting(3, title="  "), posting(""), posting(5, job_path="https://evil.example")]
    )

    jobs, skipped = amazon.fetch_jobs(ACME, get=get, sleep=None)

    assert ([j.job_id for j in jobs], skipped) == (["1"], 4)


@pytest.mark.parametrize("payload", [None, [], {"jobs": []}, {"hits": 3}, {"hits": "3", "jobs": []}])
def test_unexpected_response_raises(payload):
    with pytest.raises(SourceError, match="unexpected Amazon response"):
        amazon.fetch_jobs(ACME, get=lambda url: payload, sleep=None)
