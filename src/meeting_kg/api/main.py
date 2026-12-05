from collections.abc import Iterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI , Request
from neo4j import Driver, GraphDatabase
from psycopg import Connection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool
from meeting_kg.config import get_Settings

# A pool whose connections return rows as dicts.
NeonPool = ConnectionPool[Connection[DictRow]]

@asynccontextmanager
async def lifeSpan(app:FastAPI):
    settings = get_Settings()
    driver = GraphDatabase.driver(settings.NEO4J_URL , auth=(settings.NEO4J_USERNAME , settings.NEO4J_PASSWORD.get_secret_value()))
    driver.verify_connectivity()
    app.state.neo4j = driver
    with NeonPool(
        settings.NEON_DATABASE_URL.get_secret_value(),
        connection_class=Connection[DictRow],
        kwargs={"row_factory": dict_row},
        check=NeonPool.check_connection,
    ) as pool:
        pool.wait()  # fail at startup if Neon is unreachable, like verify_connectivity above
        app.state.neon = pool
        yield
    driver.close()


app = FastAPI(title="knowledge Graph" , lifespan= lifeSpan)

# app.state is untyped, so read the driver through this one typed function.
def get_neo4j(request:Request) -> Driver:
    return request.app.state.neo4j

Neo4jDriver = Annotated[Driver, Depends(get_neo4j)]

# Borrows a Neon connection for one request and returns it to the pool afterwards.
def get_neon(request:Request) -> Iterator[Connection[DictRow]]:
    pool: NeonPool = request.app.state.neon
    with pool.connection() as connection:
        yield connection

NeonConnection = Annotated[Connection[DictRow], Depends(get_neon)]

@app.get("/health")
def health(neo4j:Neo4jDriver , neon:NeonConnection):
    neo4j.verify_connectivity()
    neon.execute("SELECT 1")
    return {"api":"ok" , "neo4j":"ok" , "neon":"ok"}
