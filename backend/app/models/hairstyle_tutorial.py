from __future__ import annotations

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


class HairstyleTutorialCache(Base):
    """
    Armazena resultados de pesquisas de tutoriais de penteados.

    O cache evita chamadas repetidas à API do YouTube para
    consultas que possuem os mesmos parâmetros.
    """

    __tablename__ = "hairstyle_tutorial_cache"

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    query_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True,
    )

    query: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )

    language: Mapped[str] = mapped_column(
        String(5),
        nullable=False,
    )

    duration_filter: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    difficulty_filter: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    step_by_step: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    # JSONB permite guardar os resultados estruturados
    # retornados pelo serviço de pesquisa.
    results: Mapped[list[dict]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    __table_args__ = (
        Index(
            "ix_hairstyle_tutorial_cache_expires",
            "expires_at",
        ),
    )


class HairstyleTutorialFeedback(Base):
    """
    Armazena o feedback de uma usuária sobre um tutorial.

    O feedback é isolado por perfil: uma avaliação feita
    por uma usuária não altera a experiência de outra.
    """

    __tablename__ = "hairstyle_tutorial_feedback"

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

    video_key: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    video_url: Mapped[str] = mapped_column(
        String(1000),
        nullable=False,
    )

    title: Mapped[str | None] = mapped_column(
        String(300),
        nullable=True,
    )

    feedback: Mapped[str] = mapped_column(
        String(30),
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
            name="uq_hairstyle_feedback_profile_video",
        ),
        CheckConstraint(
            "platform IN ('youtube', 'instagram', 'tiktok')",
            name="ck_hairstyle_feedback_platform",
        ),
        CheckConstraint(
            "feedback IN ('useful', 'unavailable', 'inappropriate')",
            name="ck_hairstyle_feedback_value",
        ),
        Index(
            "ix_hairstyle_feedback_profile",
            "profile_id",
        ),
    )


class SavedHairstyleTutorial(Base):
    """
    Armazena links de tutoriais salvos pela própria usuária.

    A tabela aceita links públicos do YouTube, Instagram
    e TikTok, sem realizar scraping dessas plataformas.
    """

    __tablename__ = "saved_hairstyle_tutorials"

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
        String(1000),
        nullable=False,
    )

    title: Mapped[str | None] = mapped_column(
        String(300),
        nullable=True,
    )

    creator: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
    )

    language: Mapped[str] = mapped_column(
        String(5),
        nullable=False,
        default="pt",
        server_default="pt",
    )

    duration_seconds: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    difficulty: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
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
            name="uq_saved_hairstyle_tutorial_profile_url",
        ),
        CheckConstraint(
            "platform IN ('youtube', 'instagram', 'tiktok')",
            name="ck_saved_hairstyle_tutorial_platform",
        ),
        CheckConstraint(
            "language IN ('pt', 'en', 'es')",
            name="ck_saved_hairstyle_tutorial_language",
        ),
        CheckConstraint(
            "duration_seconds IS NULL OR duration_seconds >= 0",
            name="ck_saved_hairstyle_tutorial_duration",
        ),
        CheckConstraint(
            "difficulty IS NULL OR difficulty IN ('beginner', 'intermediate', 'advanced')",
            name="ck_saved_hairstyle_tutorial_difficulty",
        ),
        Index(
            "ix_saved_hairstyle_tutorials_profile_created",
            "profile_id",
            "created_at",
        ),
    )
