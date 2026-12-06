# Architecture

Full design doc: [Meeting Knowledge Graph: Tech Stack Requirements and Tasks](https://claude.ai/artifact/VZJEGGZMEhTFqnCkkYG6tc)

Transcripts live in Neon Postgres. A Python pipeline (`meeting_kg/`) reads them, extracts action items and decisions with Gemini through LiteLLM, turns the result into RDF using a hand-written ontology, validates it with SHACL, and loads it into Neo4j. A Stardog virtual graph will map the raw Neon tables to the same ontology. FastAPI (`api/`) is the only entry point and answers questions with **ontology-driven queries**. Results from both stores are joined on `email` and `meetingId`.

## Two query tiers

| Tier | What runs | Where it lives | When |
|---|---|---|---|
| 1 | Tested, read-only Cypher and SPARQL templates, called with parameters | `semantic/queries/cypher/`, `semantic/queries/sparql/` | First choice for every question |
| 2 | A read-only query the LLM writes from the ontology | `api/tools/custom_query.py`, checked by `api/tools/guardrails.py` | Only when no template fits |

A Tier 2 query runs only after it passes these guardrails:

1. Every class, property, label and relationship type in it exists in the ontology.
2. SPARQL parses as a read query (`rdflib.plugins.sparql.prepareQuery`).
3. Cypher has no `CREATE`, `MERGE`, `SET`, `DELETE`, `REMOVE`, `DROP`, `LOAD CSV` or `CALL apoc.`, and runs in `session.execute_read`.
4. A row limit of 100 and a timeout of 10 seconds.
5. On an error, the message goes back to the LLM once. A second failure returns "no answer found".

The LLM sees the ontology (labels, comments and each class's `:store` tag) plus few-shot examples from `semantic/queries/examples/few_shot.yaml`. It never connects to a store itself.
