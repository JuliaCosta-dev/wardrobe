
"""add personal color analysis

Revision ID: d30d782fe0d7
Revises: 11a3b7c9d201
Create Date: 2026-11-28 22:39:04.379560

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "d30d782fe0d7"
down_revision: str | Sequence[str] | None = "11a3b7c9d201"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""

    # Cria a tabela que armazenará os resultados da análise de cores pessoais.
    op.create_table(
        "color_analysis_results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("profile_id", sa.Uuid(), nullable=False),
        sa.Column("palette", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("undertone_estimate", sa.String(length=20), nullable=False),
        sa.Column("contrast_estimate", sa.String(length=20), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("model_version", sa.String(length=80), nullable=False),
        sa.Column("consented_at", sa.DateTime(timezone=True), nullable=False),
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

    # Índice para consultar análises de um perfil por data.
    op.create_index(
        "ix_color_analysis_profile_created",
        "color_analysis_results",
        ["profile_id", "created_at"],
        unique=False,
    )

    # Remove a tabela antiga de utilização de looks.
    op.drop_index(
        op.f("ix_outfit_usages_outfit_used_at"),
        table_name="outfit_usages",
    )
    op.drop_table("outfit_usages")

    # Adiciona expires_at inicialmente permitindo valores nulos.
    # Isso evita falhas quando a tabela outfits já possui registros.
    op.add_column(
        "outfits",
        sa.Column(
            "expires_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )

    # Preenche os registros antigos utilizando a data de geração.
    # Nenhum look é excluído: o histórico permanece permanente.
    # A expiração continua controlando apenas a janela de não repetição.
    op.execute(
        """
        UPDATE outfits
        SET expires_at = generated_at + INTERVAL '30 days'
        WHERE expires_at IS NULL
        """
    )

    # Depois de preencher todos os registros, torna a coluna obrigatória.
    op.alter_column(
        "outfits",
        "expires_at",
        existing_type=sa.DateTime(timezone=True),
        nullable=False,
    )

    # Índice para consultar a expiração por perfil.
    op.create_index(
        "ix_outfits_profile_expiration",
        "outfits",
        ["profile_id", "expires_at"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""

    # Remove o índice e a coluna de expiração dos looks.
    op.drop_index(
        "ix_outfits_profile_expiration",
        table_name="outfits",
    )
    op.drop_column("outfits", "expires_at")

    # Recria a estrutura de outfit_usages.
    # Atenção: os registros removidos no upgrade não são recuperados.
    op.create_table(
        "outfit_usages",
        sa.Column("id", sa.UUID(), autoincrement=False, nullable=False),
        sa.Column("outfit_id", sa.UUID(), autoincrement=False, nullable=False),
        sa.Column(
            "used_at",
            postgresql.TIMESTAMP(timezone=True),
            autoincrement=False,
            nullable=False,
        ),
        sa.Column("notes", sa.VARCHAR(length=500), autoincrement=False, nullable=True),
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

    # Recria o índice da tabela outfit_usages.
    op.create_index(
        op.f("ix_outfit_usages_outfit_used_at"),
        "outfit_usages",
        ["outfit_id", "used_at"],
        unique=False,
    )

    # Remove a tabela de análises de cores pessoais.
    op.drop_index(
        "ix_color_analysis_profile_created",
        table_name="color_analysis_results",
    )
    op.drop_table("color_analysis_results")
