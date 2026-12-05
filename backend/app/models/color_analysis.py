from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ColorAnalysisResult(Base):
    """
    Resultado de uma análise estimada de paleta pessoal.

    A fotografia original não é armazenada nesta tabela.
    Somente os dados cromáticos calculados e o registro do
    consentimento são persistidos.
    """

    __tablename__ = "color_analysis_results"

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    # Cada resultado pertence exclusivamente a um perfil.
    # A exclusão do perfil remove seus resultados associados.
    profile_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )

    # Estrutura JSON com grupos de cores, nomes e códigos HEX.
    palette: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
    )

    # Estimativa cromática, não uma classificação definitiva.
    undertone_estimate: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    # Estimativa baseada na diferença entre pele e sobrancelhas.
    contrast_estimate: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    # Indicador heurístico de consistência da análise.
    # Não representa probabilidade estatística de acerto.
    confidence: Mapped[float] = mapped_column(
        Float,
        nullable=False,
    )

    # Versão do algoritmo. Permite identificar resultados antigos
    # quando as regras de análise forem atualizadas.
    model_version: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
    )

    # Evidência temporal de que a pessoa autorizou esta análise.
    consented_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        CheckConstraint(
            "confidence >= 0 AND confidence <= 1",
            name="ck_color_analysis_confidence_range",
        ),
        CheckConstraint(
            "undertone_estimate IN ('warm', 'cool', 'neutral', 'undetermined')",
            name="ck_color_analysis_undertone",
        ),
        CheckConstraint(
            "contrast_estimate IN ('low', 'medium', 'high', 'undetermined')",
            name="ck_color_analysis_contrast",
        ),
        Index(
            "ix_color_analysis_profile_created",
            "profile_id",
            "created_at",
        ),
    )
