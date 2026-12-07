from logging.config import fileConfig

from alembic import context
from sqlalchemy.engine import Connection

from app import models  # noqa: F401 - register application models with Base.metadata
from app.database import DATABASE_URL, Base, engine

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Generate SQL without opening a database connection."""
    context.configure(
        url=DATABASE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def configure_connection(connection: Connection) -> None:
    """Configure migrations, including externally managed transactions."""
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Reuse the application's engine or a caller-provided connection."""
    connection = config.attributes.get("connection")
    if connection is not None:
        configure_connection(connection)
    else:
        with engine.connect() as connection:
            configure_connection(connection)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
