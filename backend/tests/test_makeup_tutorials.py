from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.v1.makeup import _validate_platform_url
from app.services import makeup_tutorial_service


def test_duration_parser_handles_hours_minutes_and_seconds():
    assert makeup_tutorial_service._duration_to_seconds("PT1H2M3S") == 3723


def test_duration_parser_handles_minutes():
    assert makeup_tutorial_service._duration_to_seconds("PT12M30S") == 750


def test_duration_parser_handles_seconds():
    assert makeup_tutorial_service._duration_to_seconds("PT45S") == 45


def test_duration_parser_rejects_invalid_value():
    assert makeup_tutorial_service._duration_to_seconds("invalid") is None


def test_query_includes_step_by_step_term():
    query = makeup_tutorial_service._build_query(
        query="maquiagem natural",
        difficulty="beginner",
        step_by_step=True,
        language="pt",
    )

    assert "iniciante" in query
    assert "passo a passo" in query
    assert "português" in query


def test_query_uses_language():
    query = makeup_tutorial_service._build_query(
        query="natural makeup",
        difficulty="any",
        step_by_step=True,
        language="en",
    )

    assert "step by step tutorial" in query
    assert "english" in query


def test_search_works_without_api_key(monkeypatch):
    """Sem chave, o serviço oferece pesquisa pública como fallback."""

    monkeypatch.delenv(
        "YOUTUBE_API_KEY",
        raising=False,
    )

    class FakeRepository:
        @staticmethod
        def get_valid_cache(
            db,
            *,
            query_hash,
            now,
        ):
            return None

    monkeypatch.setattr(
        makeup_tutorial_service,
        "makeup_repository",
        FakeRepository,
    )

    result = makeup_tutorial_service.search_tutorials(
        object(),
        query="maquiagem para casamento",
        language="pt",
        duration="any",
        difficulty="beginner",
        step_by_step=True,
    )

    assert result["results"] == []
    assert result["cached"] is False
    assert "youtube.com/results" in result["search_url"]
    assert result["warning"] is not None


def test_search_rejects_invalid_language():
    with pytest.raises(makeup_tutorial_service.MakeupTutorialSearchError):
        makeup_tutorial_service.search_tutorials(
            object(),
            query="maquiagem",
            language="fr",
        )


def test_search_rejects_empty_query():
    with pytest.raises(makeup_tutorial_service.MakeupTutorialSearchError):
        makeup_tutorial_service.search_tutorials(
            object(),
            query="   ",
        )


@pytest.mark.parametrize(
    ("platform", "url"),
    [
        (
            "youtube",
            "https://www.youtube.com/watch?v=abc123",
        ),
        (
            "youtube",
            "https://youtu.be/abc123",
        ),
        (
            "instagram",
            "https://www.instagram.com/reel/abc123/",
        ),
        (
            "tiktok",
            "https://www.tiktok.com/@creator/video/123456",
        ),
    ],
)
def test_platform_url_accepts_official_domains(platform, url):
    _validate_platform_url(platform, url)


def test_platform_url_rejects_domain_mismatch():
    with pytest.raises(HTTPException) as error:
        _validate_platform_url(
            "youtube",
            "https://example.com/video",
        )

    assert error.value.status_code == 422


def test_platform_url_rejects_http():
    with pytest.raises(HTTPException) as error:
        _validate_platform_url(
            "youtube",
            "http://youtube.com/watch?v=abc123",
        )

    assert error.value.status_code == 422


def test_makeup_endpoints_require_authentication(client):
    response = client.get("/api/v1/makeup/tutorials/saved")

    assert response.status_code == 401

    response = client.get(f"/api/v1/makeup/outfits/{uuid4()}/recommendations")

    assert response.status_code == 401
