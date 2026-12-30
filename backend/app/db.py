import os
from sqlite3 import Connection

from sqlalchemy import URL, Engine, create_engine, event


def database_url() -> URL:
    return URL.create(
        "sqlite", database=os.getenv("CONSENTGATE_DATABASE", "consentgate.sqlite3")
    )


def open_database(url: URL) -> Engine:
    engine = create_engine(url)

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection: Connection, _: object) -> None:
        connection.execute("PRAGMA foreign_keys=ON")

    return engine
