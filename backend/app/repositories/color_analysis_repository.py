from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.color_analysis import ColorAnalysisResult


def create(
    db: Session,
    result: ColorAnalysisResult,
) -> ColorAnalysisResult:
    """Adiciona um resultado à sessão e obtém seu ID."""

    db.add(result)
    db.flush()

    return result


def get_latest(
    db: Session,
    profile_id: UUID,
) -> ColorAnalysisResult | None:
    """Busca a análise mais recente do perfil."""

    statement = (
        select(ColorAnalysisResult)
        .where(ColorAnalysisResult.profile_id == profile_id)
        .order_by(
            ColorAnalysisResult.created_at.desc(),
            ColorAnalysisResult.id.desc(),
        )
        .limit(1)
    )

    return db.scalar(statement)


def list_by_profile(
    db: Session,
    profile_id: UUID,
    *,
    skip: int,
    limit: int,
) -> tuple[list[ColorAnalysisResult], int]:
    """Lista o histórico de análises de um perfil."""

    filters = ColorAnalysisResult.profile_id == profile_id

    items_statement = (
        select(ColorAnalysisResult)
        .where(filters)
        .order_by(
            ColorAnalysisResult.created_at.desc(),
            ColorAnalysisResult.id.desc(),
        )
        .offset(skip)
        .limit(limit)
    )

    count_statement = select(func.count()).select_from(ColorAnalysisResult).where(filters)

    items = list(db.scalars(items_statement).all())
    total = db.scalar(count_statement) or 0

    return items, total


def get_by_id(
    db: Session,
    *,
    profile_id: UUID,
    analysis_id: UUID,
) -> ColorAnalysisResult | None:
    """Busca um resultado sem sair do escopo do perfil."""

    statement = select(ColorAnalysisResult).where(
        ColorAnalysisResult.id == analysis_id,
        ColorAnalysisResult.profile_id == profile_id,
    )

    return db.scalar(statement)


def delete(
    db: Session,
    result: ColorAnalysisResult,
) -> None:
    """Remove somente o resultado explicitamente selecionado."""

    db.delete(result)
    db.flush()
