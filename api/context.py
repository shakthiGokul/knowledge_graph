"""Ontology summary for the LLM prompt: the words one store can answer with.

Reads semantic/ontology/meeting_kg.ttl, so the prompt always matches the ontology.
Used by api/llm.py (to build Gemini's prompt) and api/tools/guardrails.py
(to reject any word that is not on this list).
"""

from functools import lru_cache
from pathlib import Path

import rdflib
from rdflib.namespace import OWL, RDF, RDFS

# Your namespace: the same IRI as the ":" prefix in the .ttl file
KG = rdflib.Namespace("https://kestrel.example/kg/")
XSD_NS = "http://www.w3.org/2001/XMLSchema#"

# api/context.py -> parents[1] is the repo root
ONTOLOGY = Path(__file__).resolve().parents[1] / "semantic" / "ontology" / "meeting_kg.ttl"

def short(term) -> str:
    string = str(term)
    if string.startswith(KG):
        return ":" + string[len(KG):]
    elif string.startswith(XSD_NS):
        return "xsd:" + string[len(XSD_NS):]
    return string

@lru_cache  # read and filter the file once; later calls reuse the answer
def ontology_summary(store: str) -> str:
    """Return the CLASSES / LINKS / VALUES list for one store ("stardog" or "neo4j")."""
    g = rdflib.Graph().parse(str(ONTOLOGY))

    def tagged_for(term) -> bool:
        """True if the term's :store tag is this store or "both"."""
        tag = g.value(term, KG.store)          # None when there is no tag
        return tag is not None and str(tag) in (store, "both")

    # 1. Classes: keep the ones tagged for this store
    classes = sorted((c for c in g.subjects(RDF.type, OWL.Class) if tagged_for(c)), key=str)

    lines = ["CLASSES"]
    for c in classes:
        lines.append(f"- {short(c)}: {g.value(c, RDFS.comment)}")

    # 2. Properties: links first, then values
    for kind, heading in ((OWL.ObjectProperty, "LINKS"), (OWL.DatatypeProperty, "VALUES")):
        lines.append(heading)
        for p in sorted(g.subjects(RDF.type, kind), key=str):
            domain = g.value(p, RDFS.domain)   # the class it starts from
            range_ = g.value(p, RDFS.range)    # the class or datatype it points to

            if g.value(p, KG.store) is not None:
                # Has its own tag (e.g. :meetingSummary): the tag decides
                if not tagged_for(p):
                    continue
            elif domain not in classes:
                # No tag: skip it if it starts from a class this store doesn't have
                continue
            elif kind == OWL.ObjectProperty and range_ not in classes:
                # A link must also point to a class this store has
                continue

            comment = g.value(p, RDFS.comment)
            line = f"- {short(p)}: {short(domain)} -> {short(range_)}"
            if comment:
                line += f". {comment}"
            lines.append(line)

    return "\n".join(lines)


if __name__ == "__main__":
    # uv run python -m api.context stardog
    import sys
    print(ontology_summary(sys.argv[1] if len(sys.argv) > 1 else "stardog"))