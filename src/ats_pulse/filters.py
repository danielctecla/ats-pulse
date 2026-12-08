"""Which jobs to keep: located in Mexico, and engineering."""

import re

from .models import Job

# --- Mexico: any location field, the address country, or the title ----------
_MEXICO_TEXT = re.compile(r"\b(m[eé]xico|cdmx)\b", re.IGNORECASE)
_NEW_MEXICO = re.compile(r"\bnew\s+m[eé]xico\b", re.IGNORECASE)  # the US state
_MEXICO_COUNTRIES = {"mexico", "méxico", "mx", "mex"}


def _mentions_mexico(text: str) -> bool:
    return bool(text) and bool(_MEXICO_TEXT.search(_NEW_MEXICO.sub(" ", text)))


def is_mexico(job: Job) -> bool:
    if any(c.strip().lower() in _MEXICO_COUNTRIES for c in job.countries):
        return True
    return any(_mentions_mexico(t) for t in (job.location, *job.secondary_locations, job.title))


def mexico_location(job: Job) -> str:
    """Location to show: the primary one, plus the Mexican one if it's only a secondary."""
    if _mentions_mexico(job.location) or not job.secondary_locations:
        return job.location
    mexican = next((loc for loc in job.secondary_locations if _mentions_mexico(loc)), None)
    if not mexican:
        return job.location
    return f"{mexican} (also {job.location})" if job.location else mexican


# --- Engineering: department/team OR a role word in the title ----------------
# Department names vary by company ("Engineer", "Engineering", "Data Science"...),
# so match generic fragments.
_ENGINEERING_DEPARTMENT = re.compile(
    r"engineer|machine learning|data|technology|security|infrastructure", re.IGNORECASE
)
# "IT" as a whole word and in capitals only, so it can't match "it" inside other names
_IT_DEPARTMENT = re.compile(r"\bIT\b")
# Role words only. Bare "AI", "Data" and "Engineering" are left out on purpose:
# on real data they matched legal, design and L&D roles.
_ENGINEERING_TITLE = re.compile(
    r"\b(engineers?|developer|sre|devops|architect|tech lead|data scientist|machine learning|ml)\b",
    re.IGNORECASE,
)


# Extra title rules a source opts into in sources.toml (extras = ["spanish"]),
# for boards the rules above miss. The other sources are unaffected.
EXTRAS = {
    # Spanish role words. Bare "Ingeniería" and "Arquitectura" are left out, like
    # "Engineering" above: on real data they named security and governance roles.
    "spanish": re.compile(
        r"\b(desarrollador\w*|ingenier[oa]s?|arquitect[oa]s?|l[ií]der t[eé]cnic[oa]"
        r"|cient[ií]fic[oa](/a)?s? de datos|administrador\w* de bases? de datos)\b",
        re.IGNORECASE,
    ),
}


def is_engineering_department(name: str) -> bool:
    """Also used by the Workday adapter to pick which job categories to fetch."""
    return bool(_ENGINEERING_DEPARTMENT.search(name) or _IT_DEPARTMENT.search(name))


def is_engineering(job: Job, extras: tuple[str, ...] = ()) -> bool:
    return (
        is_engineering_department(job.department)
        or is_engineering_department(job.team)
        or bool(_ENGINEERING_TITLE.search(job.title))
        or any(EXTRAS[name].search(job.title) for name in extras)
    )
