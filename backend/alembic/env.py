from alembic import context
from app.db import database_url, open_database
from app.models import Base

url = context.config.attributes.get("database_url", database_url())
metadata = Base.metadata

if context.is_offline_mode():
    context.configure(url=url, target_metadata=metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = open_database(url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()
