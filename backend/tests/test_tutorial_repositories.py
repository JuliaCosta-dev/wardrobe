from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.hairstyle_tutorial import (
    HairstyleTutorialCache,
    HairstyleTutorialFeedback,
    SavedHairstyleTutorial,
)
from app.models.makeup_tutorial import (
    MakeupTutorialCache,
    MakeupTutorialFeedback,
    SavedMakeupTutorial,
)
from app.models.profile import Profile
from app.models.user import User
from app.repositories import hairstyle_repository, makeup_repository


def create_profile(db_session) -> Profile:
    user = User(
        email=f"{uuid4()}@example.com",
        password_hash="synthetic-test-hash",
    )
    db_session.add(user)
    db_session.flush()

    profile = Profile(
        user_id=user.id,
        display_name="Test Profile",
        preferences={},
    )
    db_session.add(profile)
    db_session.flush()

    return profile


@pytest.mark.parametrize(
    ("repository", "cache_model"),
    [
        (hairstyle_repository, HairstyleTutorialCache),
        (makeup_repository, MakeupTutorialCache),
    ],
)
def test_tutorial_cache_create_update_and_expiration(
    db_session,
    repository,
    cache_model,
):
    now = datetime.now(UTC)
    query_hash = uuid4().hex

    cache = repository.save_cache(
        db_session,
        query_hash=query_hash,
        query="tutorial inicial",
        language="pt",
        duration_filter="any",
        difficulty_filter="beginner",
        step_by_step=True,
        results=[{"video_key": "first"}],
        expires_at=now + timedelta(hours=1),
    )
    db_session.flush()
    cache_id = cache.id

    assert repository.get_valid_cache(
        db_session,
        query_hash=query_hash,
        now=now,
    ).results == [{"video_key": "first"}]

    updated = repository.save_cache(
        db_session,
        query_hash=query_hash,
        query="tutorial atualizado",
        language="en",
        duration_filter="short",
        difficulty_filter="advanced",
        step_by_step=False,
        results=[{"video_key": "second"}],
        expires_at=now,
    )

    assert updated.id == cache_id
    assert updated.query == "tutorial atualizado"
    assert updated.language == "en"
    assert updated.duration_filter == "short"
    assert updated.difficulty_filter == "advanced"
    assert updated.step_by_step is False
    assert updated.results == [{"video_key": "second"}]
    assert (
        repository.get_valid_cache(
            db_session,
            query_hash=query_hash,
            now=now,
        )
        is None
    )
    assert (
        db_session.scalar(select(cache_model).where(cache_model.query_hash == query_hash))
        is updated
    )


@pytest.mark.parametrize(
    ("repository", "feedback_model"),
    [
        (hairstyle_repository, HairstyleTutorialFeedback),
        (makeup_repository, MakeupTutorialFeedback),
    ],
)
def test_tutorial_feedback_upsert_is_scoped_to_profile(
    db_session,
    repository,
    feedback_model,
):
    first_profile = create_profile(db_session)
    second_profile = create_profile(db_session)
    shared_key = "shared-video"

    first_record = repository.save_feedback(
        db_session,
        profile_id=first_profile.id,
        platform="youtube",
        video_key=shared_key,
        video_url="https://youtube.com/watch?v=shared-video",
        title="Initial title",
        feedback="useful",
    )
    db_session.flush()

    updated_record = repository.save_feedback(
        db_session,
        profile_id=first_profile.id,
        platform="youtube",
        video_key=shared_key,
        video_url="https://youtube.com/watch?v=shared-video",
        title="Updated title",
        feedback="inappropriate",
    )
    other_profile_record = repository.save_feedback(
        db_session,
        profile_id=second_profile.id,
        platform="youtube",
        video_key=shared_key,
        video_url="https://youtube.com/watch?v=shared-video",
        title="Other profile",
        feedback="useful",
    )

    assert updated_record.id == first_record.id
    assert updated_record.title == "Updated title"
    assert updated_record.feedback == "inappropriate"
    assert other_profile_record.id != first_record.id
    assert repository.get_feedback_map(
        db_session,
        profile_id=first_profile.id,
        platform="youtube",
        video_keys=[shared_key, "missing-video"],
    ) == {shared_key: "inappropriate"}
    assert repository.get_feedback_map(
        db_session,
        profile_id=second_profile.id,
        platform="youtube",
        video_keys=[shared_key],
    ) == {shared_key: "useful"}
    assert (
        repository.get_feedback_map(
            db_session,
            profile_id=first_profile.id,
            platform="youtube",
            video_keys=[],
        )
        == {}
    )
    assert (
        len(
            list(
                db_session.scalars(
                    select(feedback_model).where(feedback_model.video_key == shared_key)
                )
            )
        )
        == 2
    )


@pytest.mark.parametrize(
    ("repository", "tutorial_model"),
    [
        (hairstyle_repository, SavedHairstyleTutorial),
        (makeup_repository, SavedMakeupTutorial),
    ],
)
def test_saved_tutorial_queries_and_deletion_are_profile_scoped(
    db_session,
    repository,
    tutorial_model,
):
    first_profile = create_profile(db_session)
    second_profile = create_profile(db_session)

    own_tutorials = [
        tutorial_model(
            profile_id=first_profile.id,
            platform="youtube",
            url=f"https://youtube.com/watch?v={uuid4().hex}",
            title=f"Tutorial {index}",
            language="pt",
            duration_seconds=180 + index,
            difficulty="beginner",
            step_by_step=True,
        )
        for index in range(2)
    ]
    other_tutorial = tutorial_model(
        profile_id=second_profile.id,
        platform="youtube",
        url=f"https://youtube.com/watch?v={uuid4().hex}",
        title="Other profile tutorial",
        language="pt",
        duration_seconds=300,
        difficulty="advanced",
        step_by_step=False,
    )
    for tutorial in [*own_tutorials, other_tutorial]:
        repository.create_saved_tutorial(db_session, tutorial)
    db_session.flush()

    items, total = repository.list_saved_tutorials(
        db_session,
        profile_id=first_profile.id,
        skip=0,
        limit=1,
    )
    assert total == 2
    assert len(items) == 1
    assert items[0].profile_id == first_profile.id

    assert (
        repository.get_saved_tutorial(
            db_session,
            profile_id=first_profile.id,
            tutorial_id=other_tutorial.id,
        )
        is None
    )
    own_tutorial = repository.get_saved_tutorial(
        db_session,
        profile_id=first_profile.id,
        tutorial_id=own_tutorials[0].id,
    )
    assert own_tutorial is not None

    repository.delete_saved_tutorial(db_session, own_tutorial)
    db_session.flush()

    assert (
        db_session.scalar(select(tutorial_model).where(tutorial_model.id == own_tutorials[0].id))
        is None
    )
