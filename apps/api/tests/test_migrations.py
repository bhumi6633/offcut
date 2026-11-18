from sqlalchemy import inspect, text

from offcut_api.database import transaction


def test_postgresql_schema_is_migrated(migrated_database):
    with transaction() as connection:
        assert connection.dialect.name == "postgresql"
        assert {"stock", "materials", "alembic_version"} <= set(inspect(connection).get_table_names())
        assert connection.execute(text("select version_num from alembic_version")).scalar_one()
