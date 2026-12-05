from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI , Request
from neo4j import Driver, GraphDatabase
from meeting_kg.config import get_Settings

@asynccontextmanager
async def lifeSpan(app:FastAPI):
    settings = get_Settings()
    driver = GraphDatabase.driver(settings.NEO4J_URL , auth=(settings.NEO4J_USERNAME , settings.NEO4J_PASSWORD.get_secret_value()))
    driver.verify_connectivity()
    app.state.neo4j = driver
    yield
    driver.close()

app = FastAPI(title="knowledge Graph" , lifespan= lifeSpan)

# app.state is untyped, so read the driver through this one typed function.
def get_neo4j(request:Request) -> Driver:
    return request.app.state.neo4j

Neo4jDriver = Annotated[Driver, Depends(get_neo4j)]

@app.get("/health")
def health(neo4j:Neo4jDriver):
    neo4j.verify_connectivity()
    return {"api":"ok" , "neo4j":"ok"}
