from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool
from src.storage.models import Base


def get_engine(database_url: str):
    if not database_url.startswith("sqlite"):
        return create_engine(database_url)

    connect_args = {"check_same_thread": False}
    if ":memory:" in database_url:
        # In-memory SQLite ties its single connection to the creating thread
        # by default (SingletonThreadPool), which breaks access from other
        # threads (e.g. FastAPI's TestClient runs the app in its own thread).
        # StaticPool shares one connection across all threads/callers so the
        # same in-memory database is visible everywhere.
        return create_engine(database_url, connect_args=connect_args, poolclass=StaticPool)
    return create_engine(database_url, connect_args=connect_args)


def init_db(engine) -> None:
    Base.metadata.create_all(engine)


def get_session(engine) -> Session:
    SessionLocal = sessionmaker(bind=engine)
    return SessionLocal()
