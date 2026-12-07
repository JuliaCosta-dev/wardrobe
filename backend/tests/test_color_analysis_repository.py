from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import select

from app.models.color_analysis import ColorAnalysisResult
from app.models.profile import Profile
from app.models.user import User
from app.repositories import color_analysis_repository


def create_profile(db_session) -> Profile:
    user = User(
        email=f"{uuid4()}@example.com",
        password_hash="synthetic-test-hash",
    )
    db_session.add(user)
    db_session.flush()

    profile = Profile(
        user_id=user.id,
        display_name="Analysis Profile",
        preferences={},
    )
    db_session.add(profile)
    db_session.flush()

    return profile


def create_analysis(
    db_session,
    profile_id,
    *,
    created_at: datetime,
) -> ColorAnalysisResult:
    result = ColorAnalysisResult(
        profile_id=profile_id,
        palette={"neutrals": [], "highlights": [], "accents": []},
        undertone_estimate="neutral",
        contrast_estimate="medium",
        confidence=0.45,
        model_version="test-model",
        consented_at=created_at,
        created_at=created_at,
    )
    color_analysis_repository.create(db_session, result)
    return result


def test_color_analysis_history_is_ordered_paginated_and_profile_scoped(db_session):
    first_profile = create_profile(db_session)
    second_profile = create_profile(db_session)
    now = datetime.now(UTC)

    oldest = create_analysis(db_session, first_profile.id, created_at=now)
    newest = create_analysis(
        db_session,
        first_profile.id,
        created_at=now + timedelta(minutes=1),
    )
    other_profile = create_analysis(
        db_session,
        second_profile.id,
        created_at=now + timedelta(minutes=2),
    )

    assert color_analysis_repository.get_latest(db_session, first_profile.id).id == newest.id
    assert color_analysis_repository.get_latest(db_session, uuid4()) is None

    items, total = color_analysis_repository.list_by_profile(
        db_session,
        first_profile.id,
        skip=1,
        limit=1,
    )
    assert total == 2
    assert [item.id for item in items] == [oldest.id]

    assert (
        color_analysis_repository.get_by_id(
            db_session,
            profile_id=first_profile.id,
            analysis_id=other_profile.id,
        )
        is None
    )
    assert (
        color_analysis_repository.get_by_id(
            db_session,
            profile_id=first_profile.id,
            analysis_id=newest.id,
        )
        is newest
    )

    color_analysis_repository.delete(db_session, oldest)
    db_session.flush()

    assert (
        db_session.scalar(select(ColorAnalysisResult).where(ColorAnalysisResult.id == oldest.id))
        is None
    )
