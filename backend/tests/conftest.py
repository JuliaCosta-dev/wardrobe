import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.database import DATABASE_URL, TEST_DATABASE_URL, get_db
from app.main import app

BACKEND_DIR = Path(__file__).resolve().parents[1]

test_engine = create_engine(
    TEST_DATABASE_URL,
    pool_pre_ping=True,
)


@pytest.fixture(scope="session", autouse=True)
def prepare_test_database():
    if TEST_DATABASE_URL.database == DATABASE_URL.database:
        raise RuntimeError("O banco de testes deve ser diferente do banco da aplicação.")

    if "test" not in TEST_DATABASE_URL.database.lower():
        raise RuntimeError("POSTGRES_TEST_DB deve identificar um banco dedicado de testes.")

    alembic_config = Config(str(BACKEND_DIR / "alembic.ini"))
    test_database_url = TEST_DATABASE_URL.render_as_string(hide_password=False)
    alembic_config.set_main_option("sqlalchemy.url", test_database_url.replace("%", "%%"))
    previous_database_target = os.environ.get("WARDROBE_DB_TARGET")
    os.environ["WARDROBE_DB_TARGET"] = "test"

    try:
        command.upgrade(alembic_config, "head")
        command.check(alembic_config)
        yield
    finally:
        if previous_database_target is None:
            os.environ.pop("WARDROBE_DB_TARGET", None)
        else:
            os.environ["WARDROBE_DB_TARGET"] = previous_database_target
        test_engine.dispose()


@pytest.fixture(scope="session")
def test_database_engine():
    return test_engine


@pytest.fixture(autouse=True)
def isolate_garment_storage(tmp_path, monkeypatch):
    from app.services import image_storage

    monkeypatch.setattr(
        image_storage,
        "GARMENT_STORAGE",
        tmp_path / "garments",
    )


@pytest.fixture
def db_session():
    connection = test_engine.connect()
    transaction = connection.begin()

    session = Session(
        bind=connection,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )

    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def client(db_session):
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
