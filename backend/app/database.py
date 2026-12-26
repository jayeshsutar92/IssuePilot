from sqlalchemy import inspect, text
from sqlmodel import Session, SQLModel, create_engine

from app.config import settings, validate_database_url

validate_database_url(settings.DATABASE_URL, settings.IS_PRODUCTION)

# Create SQLAlchemy engine solely from settings.DATABASE_URL (SQL logging opt-in via SQL_ECHO)
engine = create_engine(settings.DATABASE_URL, echo=settings.SQL_ECHO)


def _sync_repositories_owner_column() -> None:
    """Idempotently add repositories.owner_user_id, index, and NOT NULL (when safe) on existing DBs."""
    if engine.dialect.name != "postgresql":
        return
    with engine.begin() as conn:
        inspector = inspect(conn)
        if "repositories" not in inspector.get_table_names():
            return
        existing_cols = {col["name"] for col in inspector.get_columns("repositories")}
        if "owner_user_id" not in existing_cols:
            conn.execute(
                text(
                    "ALTER TABLE repositories ADD COLUMN IF NOT EXISTS owner_user_id UUID REFERENCES users(id);"
                )
            )
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_repositories_owner_user_id ON repositories (owner_user_id);"
            )
        )
        null_count = conn.execute(
            text("SELECT COUNT(*) FROM repositories WHERE owner_user_id IS NULL;")
        ).scalar()
        if null_count == 0:
            conn.execute(
                text("ALTER TABLE repositories ALTER COLUMN owner_user_id SET NOT NULL;")
            )


def create_db_and_tables():
    # Re-validate on startup in case environment overrides were applied after import
    validate_database_url(settings.DATABASE_URL, settings.IS_PRODUCTION)
    # Import models here to make sure they are registered on SQLModel.metadata
    from app.models import IssueTriage, Repository, User  # noqa: F401

    SQLModel.metadata.create_all(engine)
    _sync_repositories_owner_column()


def get_session():
    with Session(engine) as session:
        yield session
