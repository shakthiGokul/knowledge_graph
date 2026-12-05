# Meeting Knowledge Graph

A hybrid knowledge graph of meeting outcomes. It extracts action items, owners, decisions and blockers from meeting transcripts and answers relationship questions that vector search alone cannot, such as *"what is blocked, directly or indirectly, by the vendor decision?"*

- **Neo4j** holds the facts extracted from transcripts.
- **Stardog** queries the raw Neon tables in place, through a virtual graph, with no copying.
- **FastAPI** is the only entry point. An external LLM, reached only through the **LiteLLM** gateway, picks which store answers each question, and FastAPI runs every query.

> Status: two-day prototype. The folder structure is in place, but the files are still empty.

## Architecture

```
Neon Postgres ──► Reader ──► Extraction + entity resolution + SHACL ──► Neo4j
(meetings,        (rows →    (LLM via LiteLLM, RDF, pySHACL;            (extracted facts,
 utterances)       transcript  failures go to a review table in Neon)    uri on every node)
     │             JSON)
     └── mapped in place (SMS2) ──► Stardog virtual graph (SPARQL + OWL)
```

How a question is answered:

1. A user sends a question to `POST /ask`.
2. FastAPI sends the LLM, through the gateway, the question, a summary of the ontology with each class's store tag, and the list of tools.
3. The LLM chooses tools from Neo4j, Stardog or both. It never writes its own Cypher or SPARQL and never connects to a store.
4. FastAPI runs the chosen read-only query templates, joins the results on **email** and **Neon meeting id**, and returns them to the LLM.
5. The LLM writes the answer with sources. If neither store has supporting facts, the answer says nothing was found.

## Repository layout

```
src/meeting_kg/           The Python package (src layout); installed into .venv by uv sync
  pipeline/               Batch job that builds the graph
    config.py             Reads .env; holds the IRI base in one place
    reader.py             Neon rows → transcript JSON
    extract.py            LLM extraction through the gateway (prompt in prompts/extraction.md)
    resolve.py            Entity resolution by email
    to_rdf.py             Extraction JSON → RDF with rdflib
    validate.py           pySHACL; failures go to a review table in Neon
    load_neo4j.py         Nodes and edges, with a uri on every node
    run.py                Runs every step in order
  api/                    FastAPI, the only entry point
    main.py               POST /ask
    models.py             Pydantic request and response models
    llm.py                LiteLLM client and the tool-calling loop
    context.py            Ontology summary and store tags for the prompt
    tools/                neo4j_tools.py and stardog_tools.py run the query files in semantic/queries
    join.py               Merges results on email and meeting id
semantic/                 Standards layer, no Python
  ontology/               meeting_kg.owl.ttl: RDFS + OWL classes, relations, store tags
  shapes/                 meeting_kg.shacl.ttl: SHACL rules, plus the blocked_by cycle rule
  json-schema/            extraction.schema.json: what the LLM must return when extracting
  mappings/               neon_virtual_graph.sms: Stardog SMS2 mapping, Neon tables → ontology
  queries/sparql/         One .rq per Stardog tool
  queries/cypher/         One .cypher per Neo4j tool
  examples/               good_meeting.ttl (passes SHACL), bad_meeting.ttl (fails)
sql/neon_schema.sql       Neon tables
tests/                    test_shapes.py, test_tools.py, questions.yaml (questions + expected store)
docker-compose.yml        Neo4j
pyproject.toml, uv.lock   Dependencies and build config, managed with uv
```

## Ontology

Every class has a store tag (`neo4j`, `stardog` or `both`), and that tag goes into the LLM's prompt.

| Class | Meaning | Lives in |
|---|---|---|
| Person | Anyone who attends a meeting or owns an item | Both, joined on email |
| Meeting | One meeting | Both, joined on Neon meeting id |
| Utterance | One transcript line, with speaker and time | Stardog |
| ActionItem | A task someone committed to, optional due date | Neo4j |
| Decision | Something agreed in a meeting | Neo4j |
| Project | A project that meetings and items refer to | Neo4j |

ActionItem and Decision are kinds of MeetingOutcome. Status is one of `open`, `done`, `blocked` or `cancelled`.

| Relation | From → To | Feature | Lives in |
|---|---|---|---|
| attended | Person → Meeting | domain/range | Stardog |
| said | Person → Utterance | domain/range | Stardog |
| part_of | Utterance → Meeting | domain/range | Stardog |
| owns | Person → ActionItem | OWL inverse `ownedBy` | Neo4j |
| blocked_by | ActionItem → ActionItem or Decision | OWL transitive | Neo4j |
| mentions | Meeting → Person, ActionItem or Project | domain/range | Neo4j |
| decided_in | Decision → Meeting | domain/range | Neo4j |
| extracted_from | ActionItem or Decision → Utterance | domain/range | Neo4j |

**Validation rules** (checked at the silver step, so bad data never reaches Neo4j):

1. Every ActionItem has exactly one owner, and the owner is a Person.
2. A due date, when present, is a valid date.
3. Every extracted fact records its source meeting, transcript line and a confidence score.
4. `blocked_by` never forms a cycle. This is a hand-written SHACL-SPARQL constraint, and the same check runs in Cypher.
5. Person and Meeting use the same IDs in both stores (email and Neon meeting id).

Reasoning needs only RDFS plus OWL inverse and transitive relations. Every Neo4j node carries a `uri` property with the same IRI as in RDF, for example `kestrel:person/vivek.kumar@kestrel.example`.

## Query tools

Each tool is a fixed, read-only template.

- **Neo4j (Cypher):** `search_entities`, `find_items`, `blocked_by`, `owner_workload`
- **Stardog (SPARQL):** `meeting_details`, `attendance`, `transcript_lines`

Example questions it must answer:

| Question | Store |
|---|---|
| What is blocked, directly or indirectly, by the vendor decision? | Neo4j |
| Who owns the most open action items across meetings? | Neo4j |
| How many meetings were held last week, and who spoke most? | Stardog |
| Who attended the meeting where the vendor decision was made? | Both |
| What exactly did Vivek say when he took the vendor-quote item? | Both |

## Setup

Requirements: [uv](https://docs.astral.sh/uv/) (it installs Python 3.14 itself), Docker, a Neon database, Stardog (Cloud free, or Docker with a license file) and an API key for an LLM provider that supports tool calling.

```bash
cp .env.example .env          # fill in NEON_URL, NEO4J_*, STARDOG_*, LLM keys; never commit .env
uv sync                       # creates .venv from pyproject.toml + uv.lock
docker compose up -d          # Neo4j
psql "$NEON_URL" -f sql/neon_schema.sql
```

Load `semantic/ontology/meeting_kg.owl.ttl` into Stardog and register the virtual graph from `semantic/mappings/neon_virtual_graph.sms`.

## Running

```bash
uv run python -m meeting_kg.pipeline.run         # read → extract → resolve → RDF → validate → load Neo4j
uv run uvicorn meeting_kg.api.main:app --reload  # POST /ask, Swagger at /docs
uv run pytest                                    # SHACL examples and query tools
```

## Prototype scope

**In scope:** reading transcripts from Neon, the core ontology, extraction with a SHACL check, Neo4j, the Stardog virtual graph, and FastAPI with LLM routing.

**After the prototype:** silver tables in Neon, embeddings and the Neo4j vector index, an attendees table mapping, incremental runs (`processed_at`), Protégé review, n10s import, company sign-in with per-meeting access, an optional MCP server, the owner approval and email step, scheduled runs, Teams/Zoom/Meet connectors, and quality tracking.

## Assumptions

- Transcripts are already in Neon, one row per utterance, with a speaker name or email and a timestamp.
- Stardog can reach the Neon database over the network.
- The data is anonymised or generated, with no confidential meetings. Check the company data policy before real meetings go in.
