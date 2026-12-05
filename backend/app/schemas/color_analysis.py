from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

UndertoneEstimate = Literal[
    "warm",
    "cool",
    "neutral",
    "undetermined",
]

ContrastEstimate = Literal[
    "low",
    "medium",
    "high",
    "undetermined",
]


class PaletteColor(BaseModel):
    """Uma cor sugerida e sua representação hexadecimal."""

    name: str = Field(min_length=1, max_length=60)
    hex: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")


class PersonalPalette(BaseModel):
    """
    Grupos de cores sugeridos pela análise.

    Os grupos organizam as sugestões para facilitar a exibição
    no frontend e futuras recomendações de roupas.
    """

    neutrals: list[PaletteColor]
    highlights: list[PaletteColor]
    accents: list[PaletteColor]


class ColorAnalysisRead(BaseModel):
    """Resultado público da análise de paleta."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    palette: PersonalPalette
    undertone_estimate: UndertoneEstimate
    contrast_estimate: ContrastEstimate
    confidence: float = Field(ge=0, le=1)
    model_version: str
    consented_at: datetime
    created_at: datetime

    # A API deixa explícito que o resultado é estimativo.
    is_estimate: bool = True

    limitations: list[str] = Field(
        default_factory=list,
    )


class ColorAnalysisList(BaseModel):
    """Histórico paginado das análises do perfil."""

    items: list[ColorAnalysisRead]
    total: int
    skip: int
    limit: int
