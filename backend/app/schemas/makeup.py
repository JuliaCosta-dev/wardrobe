from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

MakeupDifficulty = Literal[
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


class MakeupProduct(BaseModel):
    """Produto ou ferramenta necessários para executar a maquiagem."""

    name: str = Field(min_length=1, max_length=100)
    category: str = Field(min_length=1, max_length=60)
    owned: bool
    alternative: str | None = Field(default=None, max_length=200)


class MakeupStep(BaseModel):
    """Uma etapa numerada da execução."""

    order: int = Field(ge=1, le=20)
    instruction: str = Field(min_length=1, max_length=500)


class MakeupTutorialRead(BaseModel):
    """Metadados de um vídeo encontrado ou salvo."""

    id: UUID | None = None
    platform: TutorialPlatform
    video_key: str
    title: str = Field(min_length=1, max_length=300)
    creator: str | None = Field(default=None, max_length=200)
    url: HttpUrl
    thumbnail_url: HttpUrl | None = None
    duration_seconds: int | None = Field(default=None, ge=1)
    published_at: datetime | None = None
    language: str | None = None

    # A API não classifica automaticamente a dificuldade real
    # de um vídeo. "unknown" evita inventar essa informação.
    difficulty: TutorialDifficulty = "unknown"

    # Indica se a consulta procurou especificamente um passo a passo.
    step_by_step_requested: bool = False

    # Feedback registrado pela usuária sobre o tutorial.
    feedback: TutorialFeedbackValue | None = None

    source: Literal["youtube_api", "user_saved"]


class MakeupLevelRead(BaseModel):
    """Uma das duas versões da recomendação."""

    level: Literal["simple", "elaborate"]
    name: str
    summary: str
    estimated_minutes: int = Field(ge=1, le=180)
    difficulty: MakeupDifficulty
    products: list[MakeupProduct]
    steps: list[MakeupStep]
    color_suggestions: list[str]
    tutorial_query: str
    youtube_search_url: HttpUrl
    tutorials: list[MakeupTutorialRead]


class MakeupRecommendationRead(BaseModel):
    """Recomendação de maquiagem vinculada a um look."""

    outfit_id: UUID
    occasion: str | None
    formality: int | None
    simple: MakeupLevelRead
    elaborate: MakeupLevelRead
    notes: list[str]
    disclaimer: str


class MakeupTutorialSearchRead(BaseModel):
    """Resposta de uma pesquisa de vídeos."""

    query: str
    platform: Literal["youtube"]
    results: list[MakeupTutorialRead]
    search_url: HttpUrl
    cached: bool
    warning: str | None = None


class MakeupTutorialFeedbackCreate(BaseModel):
    """Feedback de uma usuária sobre um tutorial."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    platform: TutorialPlatform
    video_key: str = Field(min_length=1, max_length=255)
    video_url: HttpUrl
    title: str | None = Field(default=None, max_length=300)
    feedback: TutorialFeedbackValue


class MakeupTutorialFeedbackRead(BaseModel):
    id: UUID
    platform: TutorialPlatform
    video_key: str
    feedback: TutorialFeedbackValue
    created_at: datetime
    updated_at: datetime


class SavedMakeupTutorialCreate(BaseModel):
    """Cadastro de link público de tutorial pela própria usuária."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    platform: TutorialPlatform
    url: HttpUrl
    title: str = Field(min_length=1, max_length=200)
    creator: str | None = Field(default=None, max_length=120)
    language: TutorialLanguage = "pt"
    duration_seconds: int | None = Field(default=None, ge=1)
    difficulty: TutorialDifficulty = "unknown"
    step_by_step: bool | None = None
    notes: str | None = Field(default=None, max_length=1000)


class SavedMakeupTutorialRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    platform: TutorialPlatform
    url: HttpUrl
    title: str
    creator: str | None
    language: str
    duration_seconds: int | None
    difficulty: TutorialDifficulty
    step_by_step: bool | None
    notes: str | None
    created_at: datetime


class SavedMakeupTutorialList(BaseModel):
    items: list[SavedMakeupTutorialRead]
    total: int
