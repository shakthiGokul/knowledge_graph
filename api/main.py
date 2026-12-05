import os

from neo4j import GraphDatabase
from fastapi import FastAPI
from dotenv import load_dotenv

load_dotenv()

app = FastAPI(title="knowledge Graph")
driver = GraphDatabase.driver(
    os.environ["NEO4J_URI"],
    auth=(os.environ["NEO4J_USERNAME"], os.environ["NEO4J_PASSWORD"]),
)

@app.get("/health")
def health():
    driver.verify_connectivity()
    return {"api": "ok", "neo4j": "ok"}

