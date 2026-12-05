"""add personal color analysis

Revision ID: d30d782fe0d7
Revises: 11a3b7c9d201
Create Date: 2026-11-28 22:39:04.379560

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# Revision identifiers used by Alembic.
revision: str = "d30d782fe0d7"
down_revision: str | Sequence[str] | None = "11a3b7c9d201"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""

    connection = op.get_bind()
    inspector = sa.inspect(connection)

    # Obtém as tabelas existentes no banco.
    existing_tables = set(inspector.get_table_names())

    # =========================================================
    # 1. PERSONAL COLOR ANALYSIS
    # =========================================================

    # Cria a tabela somente se ela ainda não existir.
    if "color_analysis_results" not in existing_tables:
        op.create_table(
            "color_analysis_results",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("profile_id", sa.Uuid(), nullable=False),
            sa.Column(
                "palette",
                postgresql.JSONB(astext_type=sa.Text()),
                nullable=False,
            ),
            sa.Column(
                "undertone_estimate",
                sa.String(length=20),
                nullable=False,
            ),
            sa.Column(
                "contrast_estimate",
                sa.String(length=20),
                nullable=False,
            ),
            sa.Column("confidence", sa.Float(), nullable=False),
            sa.Column("model_version", sa.String(length=80), nullable=False),
            sa.Column(
                "consented_at",
                sa.DateTime(timezone=True),
                nullable=False,
            ),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=False,
            ),
            sa.CheckConstraint(
                "contrast_estimate IN ('low', 'medium', 'high', 'undetermined')",
                name="ck_color_analysis_contrast",
            ),
            sa.CheckConstraint(
                "undertone_estimate IN ('warm', 'cool', 'neutral', 'undetermined')",
                name="ck_color_analysis_undertone",
            ),
            sa.CheckConstraint(
                "confidence >= 0 AND confidence <= 1",
                name="ck_color_analysis_confidence_range",
            ),
            sa.ForeignKeyConstraint(
                ["profile_id"],
                ["profiles.id"],
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id"),
        )

    # Atualiza a inspeção depois da possível criação da tabela.
    inspector = sa.inspect(connection)

    # Cria o índice somente se ainda não existir.
    if "color_analysis_results" in inspector.get_table_names():
        color_indexes = {index["name"] for index in inspector.get_indexes("color_analysis_results")}

        if "ix_color_analysis_profile_created" not in color_indexes:
            op.create_index(
                "ix_color_analysis_profile_created",
                "color_analysis_results",
                ["profile_id", "created_at"],
                unique=False,
            )

    # =========================================================
    # 2. REMOVE O HISTÓRICO ANTIGO DE UTILIZAÇÃO
    # =========================================================

    # A tabela outfit_usages foi substituída pelo histórico
    # permanente de looks. Remove sua estrutura caso ainda exista.
    inspector = sa.inspect(connection)
    existing_tables = set(inspector.get_table_names())

    if "outfit_usages" in existing_tables:
        usage_indexes = {index["name"] for index in inspector.get_indexes("outfit_usages")}

        if "ix_outfit_usages_outfit_used_at" in usage_indexes:
            op.drop_index(
                "ix_outfit_usages_outfit_used_at",
                table_name="outfit_usages",
            )

        op.drop_table("outfit_usages")

    # =========================================================
    # 3. EXPIRAÇÃO DOS LOOKS
    # =========================================================

    # Verifica se expires_at já existe antes de adicioná-la.
    # Isso evita DuplicateColumn quando a coluna já foi criada
    # por uma alteração anterior no banco.
    inspector = sa.inspect(connection)
    outfit_columns = {column["name"] for column in inspector.get_columns("outfits")}

    if "expires_at" not in outfit_columns:
        op.add_column(
            "outfits",
            sa.Column(
                "expires_at",
                sa.DateTime(timezone=True),
                nullable=True,
            ),
        )

    # Preenche os registros antigos que ainda não possuem
    # data de expiração.
    op.execute(
        """
        UPDATE outfits
        SET expires_at = generated_at + INTERVAL '30 days'
        WHERE expires_at IS NULL
        """
    )

    # Atualiza a inspeção para verificar a nulabilidade atual.
    inspector = sa.inspect(connection)
    outfit_columns = {column["name"]: column for column in inspector.get_columns("outfits")}

    expires_column = outfit_columns.get("expires_at")

    # Torna a coluna obrigatória somente se necessário.
    if expires_column is not None and expires_column["nullable"]:
        op.alter_column(
            "outfits",
            "expires_at",
            existing_type=sa.DateTime(timezone=True),
            nullable=False,
        )

    # =========================================================
    # 4. ÍNDICE DE EXPIRAÇÃO
    # =========================================================

    inspector = sa.inspect(connection)
    outfit_indexes = {index["name"] for index in inspector.get_indexes("outfits")}

    if "ix_outfits_profile_expiration" not in outfit_indexes:
        op.create_index(
            "ix_outfits_profile_expiration",
            "outfits",
            ["profile_id", "expires_at"],
            unique=False,
        )


def downgrade() -> None:
    """Downgrade schema."""

    connection = op.get_bind()
    inspector = sa.inspect(connection)
    existing_tables = set(inspector.get_table_names())

    # =========================================================
    # 1. REMOVE O ÍNDICE E A COLUNA DE EXPIRAÇÃO
    # =========================================================

    if "outfits" in existing_tables:
        outfit_indexes = {index["name"] for index in inspector.get_indexes("outfits")}

        if "ix_outfits_profile_expiration" in outfit_indexes:
            op.drop_index(
                "ix_outfits_profile_expiration",
                table_name="outfits",
            )

        outfit_columns = {column["name"] for column in inspector.get_columns("outfits")}

        if "expires_at" in outfit_columns:
            op.drop_column("outfits", "expires_at")

    # =========================================================
    # 2. RECRIA A TABELA OUTFIT_USAGES
    # =========================================================

    inspector = sa.inspect(connection)
    existing_tables = set(inspector.get_table_names())

    if "outfit_usages" not in existing_tables:
        op.create_table(
            "outfit_usages",
            sa.Column(
                "id",
                sa.UUID(),
                autoincrement=False,
                nullable=False,
            ),
            sa.Column(
                "outfit_id",
                sa.UUID(),
                autoincrement=False,
                nullable=False,
            ),
            sa.Column(
                "used_at",
                postgresql.TIMESTAMP(timezone=True),
                autoincrement=False,
                nullable=False,
            ),
            sa.Column(
                "notes",
                sa.VARCHAR(length=500),
                autoincrement=False,
                nullable=True,
            ),
            sa.Column(
                "created_at",
                postgresql.TIMESTAMP(timezone=True),
                server_default=sa.text("now()"),
                autoincrement=False,
                nullable=False,
            ),
            sa.ForeignKeyConstraint(
                ["outfit_id"],
                ["outfits.id"],
                name=op.f("outfit_usages_outfit_id_fkey"),
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint(
                "id",
                name=op.f("outfit_usages_pkey"),
            ),
        )

    # Recria o índice somente se ainda não existir.
    inspector = sa.inspect(connection)
    usage_indexes = {index["name"] for index in inspector.get_indexes("outfit_usages")}

    if "ix_outfit_usages_outfit_used_at" not in usage_indexes:
        op.create_index(
            op.f("ix_outfit_usages_outfit_used_at"),
            "outfit_usages",
            ["outfit_id", "used_at"],
            unique=False,
        )

    # =========================================================
    # 3. REMOVE A ANÁLISE DE CORES PESSOAIS
    # =========================================================

    inspector = sa.inspect(connection)
    existing_tables = set(inspector.get_table_names())

    if "color_analysis_results" in existing_tables:
        color_indexes = {index["name"] for index in inspector.get_indexes("color_analysis_results")}

        if "ix_color_analysis_profile_created" in color_indexes:
            op.drop_index(
                "ix_color_analysis_profile_created",
                table_name="color_analysis_results",
            )

        op.drop_table("color_analysis_results")
