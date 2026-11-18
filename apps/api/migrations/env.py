from alembic import context

from offcut_api.database import database_engine


def run_migrations():
    engine = database_engine()
    if context.is_offline_mode():
        context.configure(url=engine.url, literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
    else:
        with engine.connect() as connection:
            context.configure(connection=connection)
            with context.begin_transaction():
                context.run_migrations()


run_migrations()
