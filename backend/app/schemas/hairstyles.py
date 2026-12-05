from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

HairstyleDifficulty = Literal[
    "beginner",
    "intermediate",
    "advanced",
]

TutorialDifficulty = Literal[
    "beginner",
    "intermediate",
    "advanced",
    "unknown",
]

TutorialPlatform = Literal[
    "youtube",
    "instagram",
    "tiktok",
]

TutorialFeedbackValue = Literal[
    "useful",
    "unavailable",
    "inappropriate",
]

TutorialDuration = Literal[
    "any",
    "short",
    "medium",
    "long",
]

TutorialLanguage = Literal[
    "pt",
    "en",
    "es",
]


class HairstyleTutorialRead(BaseModel):
    """Representa um vídeo ou link de tutorial."""

    video_key: str
    platform: TutorialPlatform
    url: HttpUrl
    title: str
    description: str | None = None
    thumbnail_url: HttpUrl | None = None
    channel_title: str | None = None
    duration_seconds: int | None = None
    published_at: datetime | None = None
    feedback: TutorialFeedbackValue | None = None


class HairstyleLevelRead(BaseModel):
    """Representa uma recomendação de penteado."""

    level: Literal["simple", "elaborate"]
    name: str
    description: str
    difficulty: HairstyleDifficulty
    estimated_minutes: int
    requires_help: bool
    materials: list[str] = Field(default_factory=list)
    steps: list[str] = Field(default_factory=list)
    tips: list[str] = Field(default_factory=list)
    search_query: str
    tutorials: list[HairstyleTutorialRead] = Field(default_factory=list)


class HairstyleRecommendationRead(BaseModel):
    """Resposta completa das recomendações de penteados."""

    outfit_id: UUID
    occasion: str | None
    formality: int | None
    simple: HairstyleLevelRead
    elaborate: HairstyleLevelRead
    notes: list[str] = Field(default_factory=list)
    disclaimer: str


class HairstyleTutorialSearchRead(BaseModel):
    """Resultado de uma pesquisa de vídeos."""

    query: str
    search_url: HttpUrl
    results: list[HairstyleTutorialRead]
    cached: bool
    warning: str | None = None


class HairstyleTutorialFeedbackCreate(BaseModel):
    """Dados necessários para registrar um feedback."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    platform: TutorialPlatform
    video_key: str = Field(min_length=1, max_length=64)
    video_url: HttpUrl
    title: str | None = Field(default=None, max_length=300)
    feedback: TutorialFeedbackValue


class HairstyleTutorialFeedbackRead(BaseModel):
    """Confirmação do feedback registrado."""

    id: UUID
    platform: TutorialPlatform
    video_key: str
    feedback: TutorialFeedbackValue
    updated_at: datetime


class SavedHairstyleTutorialCreate(BaseModel):
    """Dados para salvar um tutorial público."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    platform: TutorialPlatform
    url: HttpUrl
    title: str | None = Field(default=None, max_length=300)
    creator: str | None = Field(default=None, max_length=150)
    language: TutorialLanguage = "pt"
    duration_seconds: int | None = Field(default=None, ge=0, le=86400)
    difficulty: HairstyleDifficulty | None = None
    step_by_step: bool | None = None
    notes: str | None = Field(default=None, max_length=1000)


class SavedHairstyleTutorialRead(BaseModel):
    """Representa um tutorial salvo."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    platform: TutorialPlatform
    url: HttpUrl
    title: str | None
    creator: str | None
    language: TutorialLanguage
    duration_seconds: int | None
    difficulty: HairstyleDifficulty | None
    step_by_step: bool | None
    notes: str | None
    created_at: datetime


class SavedHairstyleTutorialList(BaseModel):
    """Lista paginada de tutoriais salvos."""

    items: list[SavedHairstyleTutorialRead]
    total: int
