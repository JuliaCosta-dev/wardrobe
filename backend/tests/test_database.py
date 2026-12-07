from types import SimpleNamespace

from app import database


def test_database_dependency_closes_session_when_consumer_finishes(monkeypatch):
    session = SimpleNamespace(closed=False, close=lambda: setattr(session, "closed", True))
    monkeypatch.setattr(database, "SessionLocal", lambda: session)

    dependency = database.get_db()

    assert next(dependency) is session
    dependency.close()

    assert session.closed is True
