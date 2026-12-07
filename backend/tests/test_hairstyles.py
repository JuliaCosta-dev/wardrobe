import pytest
from fastapi import HTTPException

from app.api.v1.hairstyles import _validate_platform_url
from app.services import hairstyle_recommendation_service, hairstyle_tutorial_service


def test_search_without_api_key_returns_public_search_fallback(monkeypatch):
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)

    class EmptyCacheRepository:
        @staticmethod
        def get_valid_cache(db, *, query_hash, now):
            return None

    monkeypatch.setattr(
        hairstyle_tutorial_service,
        "hairstyle_repository",
        EmptyCacheRepository,
    )

    result = hairstyle_tutorial_service.search_tutorials(
        object(),
        query="  penteados para festa  ",
        language="pt",
        difficulty="beginner",
    )

    assert result["cached"] is False
    assert result["results"] == []
    assert "português" in result["query"]
    assert "passo a passo tutorial" in result["query"]
    assert result["search_url"].startswith("https://www.youtube.com/results?")
    assert result["warning"]


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"query": " "}, "entre 1 e 300"),
        ({"query": "coque", "language": "fr"}, "Idioma"),
        ({"query": "coque", "duration": "invalid"}, "duração"),
        ({"query": "coque", "difficulty": "invalid"}, "dificuldade"),
        ({"query": "coque", "max_results": 11}, "quantidade"),
    ],
)
def test_search_rejects_invalid_parameters(kwargs, message):
    with pytest.raises(hairstyle_tutorial_service.HairstyleTutorialSearchError, match=message):
        hairstyle_tutorial_service.search_tutorials(object(), **kwargs)


@pytest.mark.parametrize(
    ("seconds", "duration", "expected"),
    [
        (240, "short", True),
        (241, "short", False),
        (241, "medium", True),
        (1200, "medium", True),
        (1201, "long", True),
        (None, "long", False),
    ],
)
def test_saved_tutorial_duration_boundaries(seconds, duration, expected):
    assert hairstyle_tutorial_service._matches_duration(seconds, duration) is expected


def test_platform_url_rejects_credentials_in_url():
    with pytest.raises(HTTPException) as error:
        _validate_platform_url(
            "youtube",
            "https://user:password@youtube.com/watch?v=video",
        )

    assert error.value.status_code == 422


@pytest.mark.parametrize(
    ("preferences", "occasion", "formality", "expected"),
    [
        ({"preferred_styles": ["  romântico ", "clássico"]}, "casual", 1, "romântico"),
        ({}, "gala", 1, "elegante"),
        ({}, "casual", 4, "elegante"),
        ({}, "entrevista de trabalho", 1, "discreto e alinhado"),
        ({}, "dia a dia", None, "versátil e natural"),
    ],
)
def test_hairstyle_style_context_follows_preferences_and_occasion(
    preferences,
    occasion,
    formality,
    expected,
):
    assert (
        hairstyle_recommendation_service._get_style_context(
            preferences,
            occasion,
            formality,
        )
        == expected
    )


def test_hair_preference_helpers_ignore_invalid_and_blank_values():
    assert hairstyle_recommendation_service._clean_list("not-a-list") == []
    assert hairstyle_recommendation_service._clean_list(
        [" valid ", None, "", "   ", *[str(index) for index in range(25)]]
    ) == ["valid", *[str(index) for index in range(19)]]
    assert (
        hairstyle_recommendation_service._get_hair_context(
            {"length": " long ", "texture": " wavy ", "density": " dense "}
        )
        == "cabelo long, textura wavy, volume dense"
    )
    assert hairstyle_recommendation_service._get_hair_context({}) == ""


@pytest.mark.parametrize(
    ("platform", "url", "expected"),
    [
        ("youtube", "https://youtube.com/watch?v=video123", "video123"),
        ("youtube", "https://youtu.be/short123", "short123"),
        ("instagram", "https://www.instagram.com/reel/123/", None),
        ("tiktok", "https://www.tiktok.com/@creator/video/456", None),
    ],
)
def test_saved_hairstyle_video_key_is_stable(platform, url, expected):
    key = hairstyle_recommendation_service._video_key_from_url(platform, url)

    if expected is not None:
        assert key == expected
    else:
        assert len(key) == 64
