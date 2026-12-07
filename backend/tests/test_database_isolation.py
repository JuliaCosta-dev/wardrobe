from sqlalchemy import text

from app.core.config import settings


def test_database_session_uses_test_database(db_session):
    """
    Garante que a sessão disponibilizada aos testes está conectada
    ao banco configurado especificamente para testes.

    Se alguém alterar o test_engine por engano para usar o banco
    principal, este teste falhará antes de os demais testes rodarem.
    """
    current_database = db_session.execute(text("SELECT current_database()")).scalar_one()

    assert current_database == settings.postgres_test_db
    assert current_database != settings.postgres_db
