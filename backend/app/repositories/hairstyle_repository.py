from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.hairstyle_tutorial import (
    HairstyleTutorialCache,
    HairstyleTutorialFeedback,
    SavedHairstyleTutorial,
)


def get_valid_cache(
    db: Session,
    *,
    query_hash: str,
    now: datetime,
) -> HairstyleTutorialCache | None:
    """Retorna somente um cache que ainda não expirou."""

    statement = select(HairstyleTutorialCache).where(
        HairstyleTutorialCache.query_hash == query_hash,
        HairstyleTutorialCache.expires_at > now,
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
) -> HairstyleTutorialCache:
    """Cria ou atualiza o cache de uma pesquisa."""

    cache = db.scalar(
        select(HairstyleTutorialCache).where(
            HairstyleTutorialCache.query_hash == query_hash,
        )
    )

    if cache is None:
        cache = HairstyleTutorialCache(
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
) -> HairstyleTutorialFeedback:
    """Cria ou atualiza o feedback de um vídeo."""

    statement = select(HairstyleTutorialFeedback).where(
        HairstyleTutorialFeedback.profile_id == profile_id,
        HairstyleTutorialFeedback.platform == platform,
        HairstyleTutorialFeedback.video_key == video_key,
    )

    record = db.scalar(statement)

    if record is None:
        record = HairstyleTutorialFeedback(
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
    """Retorna os feedbacks do perfil para os vídeos consultados."""

    if not video_keys:
        return {}

    statement = select(
        HairstyleTutorialFeedback.video_key,
        HairstyleTutorialFeedback.feedback,
    ).where(
        HairstyleTutorialFeedback.profile_id == profile_id,
        HairstyleTutorialFeedback.platform == platform,
        HairstyleTutorialFeedback.video_key.in_(video_keys),
    )

    return {video_key: feedback for video_key, feedback in db.execute(statement).all()}


def create_saved_tutorial(
    db: Session,
    tutorial: SavedHairstyleTutorial,
) -> SavedHairstyleTutorial:
    """Persiste um link salvo."""

    db.add(tutorial)
    db.flush()

    return tutorial


def list_saved_tutorials(
    db: Session,
    *,
    profile_id: UUID,
    skip: int,
    limit: int,
) -> tuple[list[SavedHairstyleTutorial], int]:
    """Lista exclusivamente os links do perfil autenticado."""

    filters = SavedHairstyleTutorial.profile_id == profile_id

    statement = (
        select(SavedHairstyleTutorial)
        .where(filters)
        .order_by(SavedHairstyleTutorial.created_at.desc())
        .offset(skip)
        .limit(limit)
    )

    count_statement = select(func.count()).select_from(SavedHairstyleTutorial).where(filters)

    items = list(db.scalars(statement).all())
    total = db.scalar(count_statement) or 0

    return items, total


def get_saved_tutorial(
    db: Session,
    *,
    profile_id: UUID,
    tutorial_id: UUID,
) -> SavedHairstyleTutorial | None:
    """Busca um tutorial sem sair do escopo do perfil."""

    statement = select(SavedHairstyleTutorial).where(
        SavedHairstyleTutorial.id == tutorial_id,
        SavedHairstyleTutorial.profile_id == profile_id,
    )

    return db.scalar(statement)


def delete_saved_tutorial(
    db: Session,
    tutorial: SavedHairstyleTutorial,
) -> None:
    """Exclui um tutorial salvo."""

    db.delete(tutorial)
    db.flush()
