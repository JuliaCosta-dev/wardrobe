"""restore outfit usages for current API

Revision ID: e908ac969fe1
Revises: f5b8b2cfef58
Create Date: 2026-12-05 22:47:27.042185

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e908ac969fe1"
down_revision: str | Sequence[str] | None = "f5b8b2cfef58"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Restaura a tabela usada pela API atual sem sobrescrever dados existentes."""
    connection = op.get_bind()
    existing_tables = set(sa.inspect(connection).get_table_names())

    if "outfit_usages" not in existing_tables:
        op.create_table(
            "outfit_usages",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("outfit_id", sa.Uuid(), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("notes", sa.String(length=500), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=False,
            ),
            sa.ForeignKeyConstraint(
                ["outfit_id"],
                ["outfits.id"],
                name="outfit_usages_outfit_id_fkey",
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id", name="outfit_usages_pkey"),
        )

    usage_indexes = {index["name"] for index in sa.inspect(connection).get_indexes("outfit_usages")}

    if "ix_outfit_usages_outfit_used_at" not in usage_indexes:
        op.create_index(
            "ix_outfit_usages_outfit_used_at",
            "outfit_usages",
            ["outfit_id", "used_at"],
            unique=False,
        )


def downgrade() -> None:
    """Preserva a tabela, que pode conter registros criados antes desta revisão."""
