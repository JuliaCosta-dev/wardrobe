from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.models.garment import Garment
from app.models.makeup_tutorial import SavedMakeupTutorial
from app.models.outfit import Outfit, OutfitItem
from app.models.profile import Profile
from app.models.user import User
from app.repositories import makeup_repository
from app.services import makeup_recommendation_service


def test_recommendation_requires_an_outfit():
    """Um look inexistente não pode gerar uma recomendação."""

    profile = SimpleNamespace(
        id=uuid4(),
        preferences={},
    )

    db = SimpleNamespace(
        scalar=lambda statement: None,
    )

    with pytest.raises(makeup_recommendation_service.MakeupOutfitNotFoundError):
        makeup_recommendation_service.get_makeup_recommendation(
            db,
            profile=profile,
            outfit_id=uuid4(),
        )


def test_recommendation_generates_two_levels(monkeypatch):
    """O motor deve devolver uma opção simples e outra elaborada."""

    outfit_id = uuid4()

    outfit = SimpleNamespace(
        id=outfit_id,
        profile_id=uuid4(),
        occasion="jantar",
        formality=2,
        items=[],
    )

    profile = SimpleNamespace(
        id=outfit.profile_id,
        preferences={},
    )

    db = SimpleNamespace(
        scalar=lambda statement: outfit,
    )

    monkeypatch.setattr(
        makeup_recommendation_service,
        "_get_owned_makeup",
        lambda db, profile_id: [],
    )

    def fake_search(
        db,
        *,
        query,
        language,
        duration,
        difficulty,
        step_by_step,
        max_results,
    ):
        return {
            "query": query,
            "platform": "youtube",
            "results": [],
            "search_url": ("https://www.youtube.com/results?search_query=makeup"),
            "cached": False,
            "warning": None,
        }

    monkeypatch.setattr(
        makeup_recommendation_service.makeup_tutorial_service,
        "search_tutorials",
        fake_search,
    )

    monkeypatch.setattr(
        makeup_recommendation_service.makeup_repository,
        "get_feedback_map",
        lambda *args, **kwargs: {},
    )

    monkeypatch.setattr(
        makeup_recommendation_service.makeup_repository,
        "list_saved_tutorials",
        lambda *args, **kwargs: ([], 0),
    )

    result = makeup_recommendation_service.get_makeup_recommendation(
        db,
        profile=profile,
        outfit_id=outfit_id,
    )

    assert result["outfit_id"] == outfit_id

    assert result["simple"].level == "simple"
    assert result["simple"].difficulty == "beginner"

    assert result["elaborate"].level == "elaborate"
    assert result["elaborate"].difficulty == "advanced"

    assert result["simple"].steps
    assert result["elaborate"].steps

    assert result["simple"].products
    assert result["elaborate"].products


def test_recommendation_does_not_assume_personal_colors():
    """Sem preferências, a recomendação deve usar sugestões neutras."""

    preferences = {}

    colors = makeup_recommendation_service._get_color_suggestions(
        preferences,
        [],
    )

    assert colors
    assert "tons neutros" in colors


def test_declared_color_preferences_have_priority():
    """As cores declaradas pela usuária têm prioridade."""

    preferences = {
        "preferred_colors": [
            "vinho",
            "marrom",
        ]
    }

    colors = makeup_recommendation_service._get_color_suggestions(
        preferences,
        ["azul"],
    )

    assert colors == ["vinho", "marrom"]


def test_style_uses_declared_preference():
    """O estilo declarado deve ter prioridade sobre a ocasião."""

    outfit = SimpleNamespace(
        occasion="casamento",
        formality=4,
    )

    preferences = {
        "preferred_style": "romântico",
    }

    result = makeup_recommendation_service._get_style_context(
        outfit,
        preferences,
    )

    assert result == "romântico"


def test_style_falls_back_to_formality():
    """Sem estilo informado, a formalidade ajuda a escolher o contexto."""

    outfit = SimpleNamespace(
        occasion="evento",
        formality=4,
    )

    result = makeup_recommendation_service._get_style_context(
        outfit,
        {},
    )

    assert result == "elegante"


def test_style_falls_back_to_versatile():
    """Looks sem ocasião formal recebem uma sugestão versátil."""

    outfit = SimpleNamespace(
        occasion="dia a dia",
        formality=1,
    )

    result = makeup_recommendation_service._get_style_context(
        outfit,
        {},
    )

    assert result == "natural e versátil"


def test_recommendation_uses_owned_products_saved_tutorials_and_feedback(
    db_session,
    monkeypatch,
):
    user = User(
        email=f"{uuid4()}@example.com",
        password_hash="synthetic-test-hash",
    )
    db_session.add(user)
    db_session.flush()
    profile = Profile(
        user_id=user.id,
        display_name="Makeup Recommendation Profile",
        preferences={
            "makeup_preferences": {
                "preferred_colors": ["vinho", "marrom"],
                "preferred_style": "romântico",
            }
        },
    )
    db_session.add(profile)
    db_session.flush()

    top = Garment(
        profile_id=profile.id,
        name="Blusa azul",
        category="tops",
        primary_color="azul",
        colors=["azul", "branco"],
        occasion_tags=["elegante"],
        status="available",
    )
    owned_makeup = Garment(
        profile_id=profile.id,
        name="Hidratante facial",
        category="makeup",
        status="available",
    )
    unavailable_makeup = Garment(
        profile_id=profile.id,
        name="Blush indisponível",
        category="makeup",
        status="laundry",
    )
    db_session.add_all([top, owned_makeup, unavailable_makeup])
    db_session.flush()

    outfit = Outfit(
        profile_id=profile.id,
        occasion="jantar",
        formality=2,
        signature="a" * 64,
        generated_at=datetime.now(UTC),
        expires_at=datetime.now(UTC) + timedelta(days=30),
    )
    db_session.add(outfit)
    db_session.flush()
    db_session.add(
        OutfitItem(
            outfit_id=outfit.id,
            garment_id=top.id,
            role="top",
        )
    )

    saved_records = [
        {
            "platform": "tiktok",
            "url": "https://www.tiktok.com/@creator/video/eligible",
            "title": "Eligible saved video",
            "language": "pt",
            "duration_seconds": 120,
            "difficulty": "beginner",
            "step_by_step": True,
            "feedback": "useful",
            "video_key": "eligible",
        },
        {
            "platform": "instagram",
            "url": "https://www.instagram.com/reel/blocked/",
            "title": "Blocked saved video",
            "language": "pt",
            "duration_seconds": 120,
            "difficulty": "beginner",
            "step_by_step": True,
            "feedback": "unavailable",
            "video_key": "blocked",
        },
        {
            "platform": "tiktok",
            "url": "https://www.tiktok.com/@creator/wrong-language",
            "title": "Wrong language",
            "language": "en",
            "duration_seconds": 120,
            "difficulty": "beginner",
            "step_by_step": True,
            "feedback": None,
        },
        {
            "platform": "tiktok",
            "url": "https://www.tiktok.com/@creator/too-long",
            "title": "Duration boundary",
            "language": "pt",
            "duration_seconds": 240,
            "difficulty": "beginner",
            "step_by_step": True,
            "feedback": None,
        },
        {
            "platform": "tiktok",
            "url": "https://www.tiktok.com/@creator/wrong-difficulty",
            "title": "Wrong difficulty",
            "language": "pt",
            "duration_seconds": 120,
            "difficulty": "advanced",
            "step_by_step": True,
            "feedback": None,
        },
        {
            "platform": "tiktok",
            "url": "https://www.tiktok.com/@creator/not-step-by-step",
            "title": "Not step by step",
            "language": "pt",
            "duration_seconds": 120,
            "difficulty": "beginner",
            "step_by_step": False,
            "feedback": None,
        },
        {
            "platform": "youtube",
            "url": "https://www.youtube.com/watch?v=saved-youtube",
            "title": "YouTube saved link excluded",
            "language": "pt",
            "duration_seconds": 120,
            "difficulty": "beginner",
            "step_by_step": True,
            "feedback": None,
        },
    ]
    for saved in saved_records:
        makeup_repository.create_saved_tutorial(
            db_session,
            SavedMakeupTutorial(
                profile_id=profile.id,
                platform=saved["platform"],
                url=saved["url"],
                title=saved["title"],
                language=saved["language"],
                duration_seconds=saved["duration_seconds"],
                difficulty=saved["difficulty"],
                step_by_step=saved["step_by_step"],
            ),
        )
        if saved["feedback"]:
            makeup_repository.save_feedback(
                db_session,
                profile_id=profile.id,
                platform=saved["platform"],
                video_key=saved["video_key"],
                video_url=saved["url"],
                title=saved["title"],
                feedback=saved["feedback"],
            )

    def search_tutorials(
        db,
        *,
        query,
        language,
        duration,
        difficulty,
        step_by_step,
        max_results,
    ):
        return {
            "query": query,
            "platform": "youtube",
            "results": [
                {
                    "platform": "youtube",
                    "video_key": "blocked-youtube",
                    "title": "Unavailable YouTube video",
                    "url": "https://www.youtube.com/watch?v=blocked-youtube",
                    "duration_seconds": 100,
                    "difficulty": "beginner",
                    "step_by_step_requested": True,
                    "source": "youtube_api",
                },
                {
                    "platform": "youtube",
                    "video_key": "available-youtube",
                    "title": "Available YouTube video",
                    "url": "https://www.youtube.com/watch?v=available-youtube",
                    "duration_seconds": 100,
                    "difficulty": "beginner",
                    "step_by_step_requested": True,
                    "source": "youtube_api",
                },
            ],
            "search_url": "https://www.youtube.com/results?search_query=makeup",
            "cached": False,
            "warning": None,
        }

    monkeypatch.setattr(
        makeup_recommendation_service.makeup_tutorial_service,
        "search_tutorials",
        search_tutorials,
    )
    makeup_repository.save_feedback(
        db_session,
        profile_id=profile.id,
        platform="youtube",
        video_key="blocked-youtube",
        video_url="https://www.youtube.com/watch?v=blocked-youtube",
        title="Unavailable YouTube video",
        feedback="inappropriate",
    )

    result = makeup_recommendation_service.get_makeup_recommendation(
        db_session,
        profile=profile,
        outfit_id=outfit.id,
        duration="short",
        difficulty="beginner",
        step_by_step=True,
    )

    assert result["simple"].color_suggestions == ["vinho", "marrom"]
    assert result["simple"].products[0].owned is True
    for level in (result["simple"], result["elaborate"]):
        assert [tutorial.video_key for tutorial in level.tutorials] == [
            "available-youtube",
            "eligible",
        ]
        assert level.tutorials[0].feedback is None
        assert level.tutorials[1].feedback == "useful"


@pytest.mark.parametrize(
    ("platform", "url", "expected_key"),
    [
        ("youtube", "https://www.youtube.com/watch?v=video123", "video123"),
        ("youtube", "https://youtu.be/short123", "short123"),
        ("instagram", "https://www.instagram.com/reel/reel123/", "reel123"),
        ("instagram", "https://www.instagram.com/profile/", None),
        ("tiktok", "https://www.tiktok.com/@creator/video/12345", "12345"),
        ("tiktok", "https://www.tiktok.com/@creator", None),
    ],
)
def test_saved_tutorial_conversion_extracts_or_derives_video_key(
    platform,
    url,
    expected_key,
):
    tutorial = SimpleNamespace(
        id=uuid4(),
        platform=platform,
        url=url,
        title="Synthetic tutorial",
        creator="Synthetic creator",
        duration_seconds=120,
        language="pt",
        difficulty="beginner",
        step_by_step=True,
    )

    converted = makeup_recommendation_service._saved_tutorial_to_read(tutorial)

    if expected_key is not None:
        assert converted.video_key == expected_key
    else:
        assert len(converted.video_key) == 64


@pytest.mark.parametrize(
    ("seconds", "duration_filter", "expected"),
    [
        (None, "any", True),
        (None, "short", False),
        (239, "short", True),
        (240, "short", False),
        (240, "medium", True),
        (1200, "medium", True),
        (1201, "medium", False),
        (1201, "long", True),
        (1200, "long", False),
        (120, "invalid", False),
    ],
)
def test_saved_tutorial_duration_filter_boundaries(seconds, duration_filter, expected):
    assert makeup_recommendation_service._matches_duration(seconds, duration_filter) is expected
