import os
from pathlib import Path
from sqlite3 import Connection

from sqlalchemy import URL, Engine, MetaData, create_engine, event
from sqlalchemy.pool import ConnectionPoolEntry, NullPool

from .models import Base


def database_url() -> URL:
    return URL.create(
        "sqlite", database=os.getenv("CONSENTGATE_DATABASE", "consentgate.sqlite3")
    )


def open_database(
    url: URL, *, journal_path: Path | None = None, short_lived: bool = False
) -> Engine:
    engine = create_engine(
        url,
        connect_args={"uri": True} if journal_path else {},
        poolclass=NullPool if short_lived else None,
    )
    records = Base.metadata.tables["audit_records"]
    if journal_path is not None:
        if not url.database or journal_path.resolve() == Path(url.database).resolve():
            raise ValueError("The journal must have a separate file")
        records = records.to_metadata(MetaData(), schema="journal")

    @event.listens_for(engine, "connect")
    def configure(connection: Connection, entry: ConnectionPoolEntry) -> None:
        connection.execute("PRAGMA foreign_keys=ON")
        if journal_path is not None:
            connection.execute(
                "ATTACH DATABASE ? AS journal",
                (journal_path.resolve().as_uri() + "?mode=rw",),
            )
        entry.info["audit_records"] = records

    return engine
