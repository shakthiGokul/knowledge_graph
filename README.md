# Meeting Knowledge Graph

A hybrid knowledge graph of meeting outcomes, queried through its ontology. It extracts action items, owners, decisions and blockers from meeting transcripts and answers relationship questions that vector search alone cannot, such as *"what is blocked, directly or indirectly, by the vendor shortlist item?"*

- **Neon Postgres** holds the raw meetings, attendees, people and transcript lines.
- **Neo4j** holds the facts extracted from transcripts.
- **Stardog** will query the raw Neon tables in place, through a virtual graph mapped to the same ontology.
- **FastAPI** is the only entry point. An LLM reached through **LiteLLM** picks the queries, and FastAPI runs them.

> Status: learning prototype. The folder layout is in place. Most modules are still empty placeholders.

## Ontology-driven queries

One hand-written ontology, `semantic/ontology/meeting_kg.ttl`, defines every class and property. Each class carries a `:store` tag (`neo4j`, `stardog` or `both`), so the LLM knows where its data lives. Every query, whether a template or written by the LLM, may use only terms from this ontology.

Questions are answered in two tiers:

1. **Tier 1, templates.** Tested, read-only Cypher (Neo4j) and SPARQL (Stardog) files in `semantic/queries/`. The LLM picks a template and fills in its parameters.
2. **Tier 2, custom queries.** When no template fits, the LLM writes a read-only query from the ontology. It runs only after it passes the guardrails: every term exists in the ontology, the query is read-only, a 100-row limit, a 10-second timeout, and one retry.

Results from both stores are joined on `email` (Person) and `meetingId` (Meeting). See [docs/architecture.md](docs/architecture.md) for details.

### Ontology at a glance

| Class | Store | Meaning |
|---|---|---|
| Meeting | both | A scheduled conversation with a title, project, organiser and start time. Key: `meetingId` |
| Person | both | Someone who attends meetings. Key: `email` |
| Utterance | stardog | One line of a transcript |
| MeetingOutcome | neo4j | An action item or decision, traced to the line it came from |
| ActionItem | neo4j | A task with one owner and a status (subclass of MeetingOutcome) |
| Decision | neo4j | A choice the meeting agreed on (subclass of MeetingOutcome) |
| ActionItemStatus | neo4j | Open, InProgress, Blocked, Completed or ToBeAnalysed |

Links: `organiser`, `attended`, `partOf`, `spokenBy`, `raisedIn`, `extractedFrom`, `ownedBy` (inverse `owns`), `status`, and `blockedBy`, which is transitive.

## Repository layout

```
semantic/                 Standards files only (Turtle, SHACL, SPARQL, Cypher)
  ontology/               meeting_kg.ttl: classes, properties, store tags
  shapes/                 meeting_kg.shacl.ttl: SHACL rules
  mappings/               neon_virtual_graph.sms: Stardog SMS2 mapping, Neon tables → ontology
  queries/cypher/         Tier 1 Neo4j templates: find_items, blocked_by, meeting_outcomes, owner_workload
  queries/sparql/         Tier 1 Stardog templates: meeting_details, attendance, transcript_lines
  queries/examples/       few_shot.yaml: Tier 2 example questions and queries
  examples/               good_meeting.ttl: sample data that should pass SHACL
meeting_kg/               Pipeline: Neon → extract → RDF → SHACL → Neo4j
  paths.py                Every file path in one place
  config.py               Settings from .env
  reader.py               Reads meetings, attendees and utterances from Neon
  extract.py              LLM extraction through LiteLLM
  to_rdf.py               Extraction JSON → RDF
  validate.py             SHACL check with pySHACL
  load_neo4j.py           Loads nodes and relationships into Neo4j
  run.py                  Runs every step for one meeting
  prompts/extract.md      The extraction prompt
api/                      FastAPI, the only entry point
  main.py                 GET /health, POST /ask
  models.py               Request and response models
  context.py              Ontology summary and few-shot examples for the LLM
  llm.py                  LiteLLM tool-calling loop
  join.py                 Merges Neo4j and Stardog rows on email and meetingId
  tools/templates.py      Loads Tier 1 query files by name
  tools/neo4j_tools.py    Tier 1 Neo4j tools
  tools/stardog_tools.py  Tier 1 Stardog tools
  tools/custom_query.py   Tier 2 custom Cypher and SPARQL
  tools/guardrails.py     Tier 2 checks
tests/                    test_shapes.py, test_guardrails.py, questions.yaml
docs/architecture.md      Architecture summary and link to the design doc
data/                     Generated output (extracted/, rdf/, review/), ignored by Git
docker-compose.yml        Neo4j
pyproject.toml, uv.lock   Dependencies, managed with uv
```

## Setup

You need [uv](https://docs.astral.sh/uv/), Docker, a Neon database, Stardog (Cloud free, or Docker with a license file) and an LLM API key.

```bash
cp .env.example .env     # fill in the values; never commit .env
uv sync
```

## Run order

```bash
docker compose up -d
uv run python -m meeting_kg.extract M-001
uv run python -m meeting_kg.run M-001 --dry-run
uv run python -m meeting_kg.run M-001
uv run uvicorn api.main:app --reload --reload-dir api
```

Each step works once its module is written.

## Example questions

| Question | Store | Tier |
|---|---|---|
| What is blocked, directly or indirectly, by the vendor shortlist item? | neo4j | 1 |
| Who owns the most open action items across meetings? | neo4j | 1 |
| How many meetings were held last week, and who spoke most? | stardog | 2 |
| Who attended the meeting where the vendor decision was made? | both | 1 |
| What exactly did Vivek say when he took the vendor-quote item? | both | 1 |
| Which decisions have no action item raised in the same meeting? | neo4j | 2 |
