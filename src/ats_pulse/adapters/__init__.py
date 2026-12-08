"""One adapter per ATS. Each exposes fetch_jobs(source) -> (jobs, skipped).

To support a new ATS (e.g. Lever), add a module with fetch_jobs and register
it here; companies on it are then one line in sources.toml.
"""

from . import amazon, ashby, eightfold, greenhouse, oracle, workday

ADAPTERS = {
    "amazon": amazon.fetch_jobs,
    "ashby": ashby.fetch_jobs,
    "eightfold": eightfold.fetch_jobs,
    "greenhouse": greenhouse.fetch_jobs,
    "oracle": oracle.fetch_jobs,
    "workday": workday.fetch_jobs,
}
