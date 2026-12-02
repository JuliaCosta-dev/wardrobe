from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class MakeupTutorialCache(Base):
    """
    Cache das pesquisas de tutoriais.

    Armazena temporariamente os resultados do YouTube para evitar
    chamadas externas repetidas para a mesma combinação de filtros.
    """

    __tablename__ = "makeup_tutorial_cache"

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    # SHA-256 da consulta e dos filtros utilizados.
    # Uma mesma consulta reutiliza o registro existente.
    query_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True,
    )

    query: Mapped[str] = mapped_column(
        String(300),
        nullable=False,
    )

    language: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
    )

    duration_filter: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
    )

    difficulty_filter: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    step_by_step: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
    )

    # Metadados públicos retornados pela API do YouTube.
    # Não armazenamos o vídeo em si.
    results: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        Index(
            "ix_makeup_tutorial_cache_expires",
            "expires_at",
        ),
    )


class MakeupTutorialFeedback(Base):
    """
    Feedback individual sobre um tutorial.

    O mesmo vídeo pode receber avaliações diferentes de perfis
    diferentes, mas cada perfil mantém apenas sua avaliação atual.
    """

    __tablename__ = "makeup_tutorial_feedback"

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    profile_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )

    platform: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    # ID do vídeo ou identificador estável derivado da URL.
    video_key: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    video_url: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )

    title: Mapped[str | None] = mapped_column(
        String(300),
        nullable=True,
    )

    # useful, unavailable ou inappropriate.
    feedback: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        UniqueConstraint(
            "profile_id",
            "platform",
            "video_key",
            name="uq_makeup_feedback_profile_video",
        ),
        CheckConstraint(
            "platform IN ('youtube', 'instagram', 'tiktok')",
            name="ck_makeup_feedback_platform",
        ),
        CheckConstraint(
            "feedback IN ('useful', 'unavailable', 'inappropriate')",
            name="ck_makeup_feedback_value",
        ),
        Index(
            "ix_makeup_feedback_profile_created",
            "profile_id",
            "created_at",
        ),
    )


class SavedMakeupTutorial(Base):
    """
    Links de tutoriais salvos voluntariamente pela usuária.

    É o mecanismo de curadoria para Instagram e TikTok nesta versão,
    sem scraping ou pesquisa não autorizada nessas plataformas.
    """

    __tablename__ = "saved_makeup_tutorials"

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    profile_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )

    platform: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    url: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )

    title: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
    )

    creator: Mapped[str | None] = mapped_column(
        String(120),
        nullable=True,
    )

    language: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default="pt",
        server_default="pt",
    )

    duration_seconds: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    difficulty: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="unknown",
        server_default="unknown",
    )

    step_by_step: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
    )

    notes: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        UniqueConstraint(
            "profile_id",
            "url",
            name="uq_saved_makeup_tutorial_profile_url",
        ),
        CheckConstraint(
            "platform IN ('youtube', 'instagram', 'tiktok')",
            name="ck_saved_makeup_tutorial_platform",
        ),
        CheckConstraint(
            "difficulty IN ('beginner', 'intermediate', 'advanced', 'unknown')",
            name="ck_saved_makeup_tutorial_difficulty",
        ),
        CheckConstraint(
            "duration_seconds IS NULL OR duration_seconds > 0",
            name="ck_saved_makeup_tutorial_duration",
        ),
        Index(
            "ix_saved_makeup_tutorials_profile_created",
            "profile_id",
            "created_at",
        ),
    )
