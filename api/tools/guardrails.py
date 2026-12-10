"""Tier 2 guardrails: check a SPARQL query Gemini wrote, before Stardog runs it.

A query passes only if:
  1. it parses, and it is a SELECT  (prepareQuery refuses INSERT, DELETE, DROP ...)
  2. it reads only GRAPH <virtual://neon_kg>, and never calls another server (no SERVICE)
  3. every ontology word in it is on the list Gemini was shown (ontology_summary)
  4. it returns at most MAX_ROWS rows  (LIMIT is added or lowered)
Anything else raises QueryRejected. Its message goes back to Gemini for one retry.
"""

import re

from rdflib import URIRef
from rdflib.paths import Path as PropertyPath
from rdflib.plugins.sparql import prepareQuery
from rdflib.plugins.sparql.parserutils import CompValue

from api.context import ontology_summary

KG = "https://kestrel.example/kg/"
VIRTUAL_GRAPH = "virtual://neon_kg"
MAX_ROWS = 100

# Prefixes Gemini may use without writing them. Added when missing, because
# Stardog's own default ":" prefix points somewhere else.
PREFIXES = {
    "": KG,
    "meeting": KG + "meeting/",
    "person": KG + "person/",
    "utterance": KG + "utterance/",
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "xsd": "http://www.w3.org/2001/XMLSchema#",
}
# Standard W3C words (rdf:type, xsd:dateTime ...) are always allowed
W3C = (PREFIXES["rdf"], PREFIXES["rdfs"], PREFIXES["xsd"])
# Specific things, not ontology words: meeting:M-001, person:priya@..., etc.
INSTANCE_PATHS = ("meeting/", "person/", "utterance/", "item/", "decision/")


class QueryRejected(ValueError):
    """The query broke a guardrail. The message says which one, in words Gemini can act on."""


def allowed_terms(store: str) -> set[str]:
    """The words in Gemini's prompt for this store, e.g. {"attended", "fullName", ...}."""
    return set(re.findall(r"^- :(\w+)", ontology_summary(store), flags=re.MULTILINE))


def _add_missing_prefixes(query: str) -> str:
    """Put PREFIX lines at the top for any prefix the query uses without declaring."""
    declared = set(re.findall(r"PREFIX\s+(\w*):", query, flags=re.IGNORECASE))
    missing = [f"PREFIX {p}: <{iri}>" for p, iri in PREFIXES.items() if p not in declared]
    return "\n".join([*missing, query])


def _walk(node, found: dict) -> None:
    """Visit every part of the parsed query and collect IRIs, GRAPH names and SERVICE calls."""
    if isinstance(node, CompValue):                 # a piece of the query, e.g. a GRAPH block
        if node.name == "ServiceGraphPattern":
            found["service"] = True
        if node.name == "Graph":
            found["graphs"].add(str(node.get("term")))
        for value in node.values():
            _walk(value, found)
    elif isinstance(node, PropertyPath):            # e.g. :spokenBy/:fullName
        for value in vars(node).values():
            _walk(value, found)
    elif isinstance(node, (list, tuple, set)):
        for value in node:
            _walk(value, found)
    elif isinstance(node, dict):
        for value in node.values():
            _walk(value, found)
    elif isinstance(node, URIRef):                  # a full IRI, e.g. .../kg/fullName
        found["iris"].add(str(node))


def _enforce_limit(query: str) -> str:
    """Make sure the outer query has LIMIT <= MAX_ROWS."""
    end = query.rfind("}") + 1                      # the outer LIMIT comes after the last }
    body, tail = query[:end], query[end:]
    match = re.search(r"\bLIMIT\s+(\d+)", tail, flags=re.IGNORECASE)
    if match is None:
        return f"{query.rstrip()}\nLIMIT {MAX_ROWS}"
    if int(match.group(1)) > MAX_ROWS:
        tail = tail[: match.start(1)] + str(MAX_ROWS) + tail[match.end(1):]
    return body + tail


def check_sparql(query: str, store: str = "stardog") -> str:
    """Return the query, safe to run, or raise QueryRejected."""
    query = _add_missing_prefixes(query.strip())

    # 1. It parses, and it is a SELECT
    try:
        parsed = prepareQuery(query)
    except Exception as e:
        raise QueryRejected(f"Not a valid read-only SPARQL query: {e}") from None
    if parsed.algebra.name != "SelectQuery":
        raise QueryRejected("Only SELECT queries are allowed.")

    found = {"iris": set(), "graphs": set(), "service": False}
    _walk(parsed.algebra, found)

    # 2. Only the virtual graph, no calls to other servers
    if found["service"]:
        raise QueryRejected("SERVICE is not allowed: query only this database.")
    if found["graphs"] != {VIRTUAL_GRAPH}:
        raise QueryRejected(f"Wrap the pattern in GRAPH <{VIRTUAL_GRAPH}> {{ ... }} and use no other graph.")

    # 3. Only words Gemini was shown for this store
    allowed = allowed_terms(store)
    unknown = set()
    for iri in found["iris"]:
        if iri.startswith(W3C) or iri == VIRTUAL_GRAPH:
            continue
        if iri.startswith(KG):
            local = iri[len(KG):]                   # https://kestrel.example/kg/fullName -> fullName
            if local.startswith(INSTANCE_PATHS) or local in allowed:
                continue
        unknown.add(iri.replace(KG, ":"))
    if unknown:
        raise QueryRejected(
            f"These terms are not in the ontology for {store}: {', '.join(sorted(unknown))}. "
            f"Use only: {', '.join(':' + t for t in sorted(allowed))}."
        )

    # 4. Row limit
    return _enforce_limit(query)