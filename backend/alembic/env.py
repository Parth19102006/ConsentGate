import os

from sqlalchemy import URL, MetaData, create_engine

from alembic import context

database = os.environ.get("CONSENTGATE_DATABASE", "consentgate.sqlite3")
url = URL.create("sqlite", database=database)
metadata = MetaData()

if context.is_offline_mode():
    context.configure(url=url, target_metadata=metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()
