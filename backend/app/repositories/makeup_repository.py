from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.makeup_tutorial import (
    MakeupTutorialCache,
    MakeupTutorialFeedback,
    SavedMakeupTutorial,
)


def get_valid_cache(
    db: Session,
    *,
    query_hash: str,
    now: datetime,
) -> MakeupTutorialCache | None:
    """Retorna o cache somente se ainda estiver dentro do prazo."""

    statement = select(MakeupTutorialCache).where(
        MakeupTutorialCache.query_hash == query_hash,
        MakeupTutorialCache.expires_at > now,
    )

    return db.scalar(statement)


def save_cache(
    db: Session,
    *,
    query_hash: str,
    query: str,
    language: str,
    duration_filter: str,
    difficulty_filter: str,
    step_by_step: bool,
    results: list[dict],
    expires_at: datetime,
) -> MakeupTutorialCache:
    """Cria ou atualiza o cache de uma consulta."""

    cache = db.scalar(
        select(MakeupTutorialCache).where(
            MakeupTutorialCache.query_hash == query_hash,
        )
    )

    if cache is None:
        cache = MakeupTutorialCache(
            query_hash=query_hash,
            query=query,
            language=language,
            duration_filter=duration_filter,
            difficulty_filter=difficulty_filter,
            step_by_step=step_by_step,
            results=results,
            expires_at=expires_at,
        )
        db.add(cache)

    else:
        cache.query = query
        cache.language = language
        cache.duration_filter = duration_filter
        cache.difficulty_filter = difficulty_filter
        cache.step_by_step = step_by_step
        cache.results = results
        cache.expires_at = expires_at

    db.flush()

    return cache


def save_feedback(
    db: Session,
    *,
    profile_id: UUID,
    platform: str,
    video_key: str,
    video_url: str,
    title: str | None,
    feedback: str,
) -> MakeupTutorialFeedback:
    """Cria ou atualiza o feedback do perfil sobre um vídeo."""

    statement = select(MakeupTutorialFeedback).where(
        MakeupTutorialFeedback.profile_id == profile_id,
        MakeupTutorialFeedback.platform == platform,
        MakeupTutorialFeedback.video_key == video_key,
    )

    record = db.scalar(statement)

    if record is None:
        record = MakeupTutorialFeedback(
            profile_id=profile_id,
            platform=platform,
            video_key=video_key,
            video_url=video_url,
            title=title,
            feedback=feedback,
        )
        db.add(record)

    else:
        record.video_url = video_url
        record.title = title
        record.feedback = feedback

    db.flush()

    return record


def get_feedback_map(
    db: Session,
    *,
    profile_id: UUID,
    platform: str,
    video_keys: list[str],
) -> dict[str, str]:
    """Retorna os feedbacks já registrados para os vídeos consultados."""

    if not video_keys:
        return {}

    statement = select(
        MakeupTutorialFeedback.video_key,
        MakeupTutorialFeedback.feedback,
    ).where(
        MakeupTutorialFeedback.profile_id == profile_id,
        MakeupTutorialFeedback.platform == platform,
        MakeupTutorialFeedback.video_key.in_(video_keys),
    )

    return {video_key: feedback for video_key, feedback in db.execute(statement).all()}


def create_saved_tutorial(
    db: Session,
    tutorial: SavedMakeupTutorial,
) -> SavedMakeupTutorial:
    """Persiste um link salvo pela usuária."""

    db.add(tutorial)
    db.flush()

    return tutorial


def list_saved_tutorials(
    db: Session,
    *,
    profile_id: UUID,
    skip: int,
    limit: int,
) -> tuple[list[SavedMakeupTutorial], int]:
    """Lista os links salvos exclusivamente pelo perfil."""

    filters = SavedMakeupTutorial.profile_id == profile_id

    statement = (
        select(SavedMakeupTutorial)
        .where(filters)
        .order_by(SavedMakeupTutorial.created_at.desc())
        .offset(skip)
        .limit(limit)
    )

    count_statement = select(func.count()).select_from(SavedMakeupTutorial).where(filters)

    items = list(db.scalars(statement).all())
    total = db.scalar(count_statement) or 0

    return items, total


def get_saved_tutorial(
    db: Session,
    *,
    profile_id: UUID,
    tutorial_id: UUID,
) -> SavedMakeupTutorial | None:
    """Busca um link salvo sem sair do escopo do perfil."""

    statement = select(SavedMakeupTutorial).where(
        SavedMakeupTutorial.id == tutorial_id,
        SavedMakeupTutorial.profile_id == profile_id,
    )

    return db.scalar(statement)


def delete_saved_tutorial(
    db: Session,
    tutorial: SavedMakeupTutorial,
) -> None:
    """Remove um link salvo explicitamente pela usuária."""

    db.delete(tutorial)
    db.flush()
