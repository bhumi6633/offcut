from contextlib import contextmanager
from functools import lru_cache
from os import environ

from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError, InterfaceError, OperationalError, ProgrammingError


class PersistenceError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code


async def persistence_error(_request: Request, error: PersistenceError) -> JSONResponse:
    return JSONResponse(status_code=error.status, content={"code": error.code, "message": str(error)})


def unavailable():
    return PersistenceError(503, "database_unavailable", "Start PostgreSQL and apply Offcut's migrations.")


@lru_cache(maxsize=4)
def engine_for(url: str):
    return create_engine(
        url, pool_pre_ping=True, pool_size=5, max_overflow=5,
        connect_args={"connect_timeout": 3}, hide_parameters=True,
    )


def database_engine():
    url = environ.get("OFFCUT_DATABASE_URL")
    try:
        if not url or make_url(url).drivername != "postgresql+psycopg":
            raise unavailable()
    except ArgumentError as error:
        raise unavailable() from error
    return engine_for(url)


@contextmanager
def transaction():
    try:
        with database_engine().begin() as connection:
            yield connection
    except (OperationalError, InterfaceError) as error:
        raise unavailable() from error
    except ProgrammingError as error:
        if getattr(error.orig, "sqlstate", None) in ("42P01", "42703"):
            raise unavailable() from error
        raise


def require_row(row, entity: str):
    if row is None:
        raise PersistenceError(404, "not_found", f"{entity} was not found.")
    return row


def require_revision(row, revision: int):
    if row["revision"] != revision:
        raise PersistenceError(409, "revision_conflict", "This record changed. Reload the latest revision before saving.")
