"""Data access for Stardog: the only module that imports pystardog.

Everything in the API that needs Stardog goes through these functions:
  - run_sparql(query)        Tier 2: a query the LLM wrote, AFTER api/tools/guardrails.py passed it
  - run_template(name, ...)  Tier 1: a tested query from semantic/queries/sparql/<name>.rq
  - is_up()                  for /health
Rows come back as plain dicts, e.g. [{"name": "Priya Nair"}], so callers never see SPARQL JSON.
"""

import re
from pathlib import Path

import stardog
from stardog.exceptions import StardogException

from meeting_kg.config import get_Settings

KG = "https://kestrel.example/kg/"
QUERIES = Path(__file__).resolve().parents[2] / "semantic" / "queries" / "sparql"
TIMEOUT_MS = 10_000  # a slow query is stopped by Stardog after 10 seconds

SAFE_ID = re.compile(r"^[A-Za-z0-9_-]+$")
SAFE_EMAIL = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+$")


class StardogQueryError(RuntimeError):
    """Stardog refused or failed the query. The message is safe to show to the LLM for a retry."""


# ---------------------------------------------------------------- connection

def _connection() -> stardog.Connection:
    setting = get_Settings()
    if not (
        setting.STARDOG_ENDPOINT
        and setting.STARDOG_DATABASE
        and setting.STARDOG_USERNAME
        and setting.STARDOG_PASSWORD
    ):
        raise StardogQueryError("Stardog is not configured: set the STARDOG_* values in .env")
    return stardog.Connection(
        setting.STARDOG_DATABASE,
        endpoint=setting.STARDOG_ENDPOINT,
        username=setting.STARDOG_USERNAME,
        password=setting.STARDOG_PASSWORD.get_secret_value(),
    )


def rows(result: dict) -> list[dict]:
    outputs = []
    for binding in result['results']['bindings']:
        row = {}
        for  var, cell in binding.items():
            row[var] = cell["value"]
        outputs.append(row)
    return outputs        



def run_sparql(query: str, bindings: dict[str, str] | None = None) -> list[dict]:
    """Run a SELECT. Tier 2 queries must already have passed check_sparql()."""
    try:
        with _connection() as conn:
            result = conn.select(query, timeout=TIMEOUT_MS, bindings=bindings)
    except StardogException as e:
        raise StardogQueryError(f"Stardog error: {e}") from None
    if not isinstance(result, dict):
        raise StardogQueryError("Stardog returned a non-JSON result for a SELECT")
    return rows(result)


def meeting_iri(meeting_id: str) -> str:
    if not SAFE_ID.match(meeting_id):
        raise ValueError(f"Not a valid meeting id: {meeting_id!r}")
    return f"<{KG}meeting/{meeting_id}>"


def person_iri(email: str) -> str:
    if not SAFE_EMAIL.match(email):
        raise ValueError(f"Not a valid email: {email!r}")
    return f"<{KG}person/{email}>"


def run_template(name: str, **params: str) -> list[dict]:
    """Tier 1: run semantic/queries/sparql/<name>.rq.

    Parameters are passed to Stardog as bindings, never pasted into the query text,
    so a value can't change the query. Example:
        run_template("meeting_details", meeting=meeting_iri("M-001"))
    """
    if not SAFE_ID.match(name):
        raise ValueError(f"Not a valid template name: {name!r}")
    query = (QUERIES / f"{name}.rq").read_text(encoding="utf-8")
    return run_sparql(query, bindings=params)


def is_up() -> bool:
    """True if Stardog answers and the virtual graph has data. For GET /health."""
    try:
        with _connection() as conn:
            return conn.ask("ASK { GRAPH <virtual://neon_kg> { ?s a ?class } }", timeout=TIMEOUT_MS)
    except (StardogException, StardogQueryError):
        return False