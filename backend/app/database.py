from sqlmodel import Session, SQLModel, create_engine

from app.config import settings, validate_production_database_url

validate_production_database_url(settings.DATABASE_URL, settings.IS_PRODUCTION)

# Create SQLAlchemy engine with SQL query logging disabled by default (opt-in via SQL_ECHO)
engine = create_engine(settings.DATABASE_URL, echo=settings.SQL_ECHO)


def create_db_and_tables():
    # Re-validate on startup in case environment overrides were applied after import
    validate_production_database_url(settings.DATABASE_URL, settings.IS_PRODUCTION)
    # Import models here to make sure they are registered on SQLModel.metadata
    from app.models import IssueTriage, Repository

    SQLModel.metadata.create_all(engine)


def get_session():
    with Session(engine) as session:
        yield session
