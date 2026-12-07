import httpx
import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.services import hairstyle_tutorial_service, makeup_tutorial_service


def install_transport(monkeypatch, service, handler):
    real_client = httpx.Client

    def build_client(*args, **kwargs):
        return real_client(
            *args,
            transport=httpx.MockTransport(handler),
            **kwargs,
        )

    monkeypatch.setattr(service.httpx, "Client", build_client)


def search_response():
    return {
        "items": [
            {
                "id": {"videoId": "video-short"},
                "snippet": {
                    "title": "Short tutorial",
                    "description": "Synthetic description",
                    "channelTitle": "Synthetic channel",
                    "publishedAt": "2026-01-01T12:00:00Z",
                    "thumbnails": {
                        "default": {"url": "https://img.example.com/default.jpg"},
                    },
                },
            },
            {
                "id": {"videoId": "video-long"},
                "snippet": {
                    "title": "Long tutorial",
                    "thumbnails": {
                        "medium": {"url": "https://img.example.com/medium.jpg"},
                    },
                },
            },
            {
                "id": {},
                "snippet": {},
            },
        ]
    }


def test_makeup_search_calls_youtube_and_reuses_database_cache(
    db_session,
    monkeypatch,
):
    monkeypatch.setenv("YOUTUBE_API_KEY", "synthetic-test-key")
    requests = []

    def handler(request):
        requests.append(request)
        if request.url.path.endswith("/search"):
            return httpx.Response(200, json=search_response())
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": "video-short",
                        "contentDetails": {"duration": "PT4M"},
                    }
                ]
            },
        )

    install_transport(monkeypatch, makeup_tutorial_service, handler)

    result = makeup_tutorial_service.search_tutorials(
        db_session,
        query="  maquiagem natural  ",
        language="en",
        duration="short",
        difficulty="beginner",
        step_by_step=False,
        max_results=2,
    )

    assert result["cached"] is False
    assert len(result["results"]) == 2
    assert result["results"][0]["video_key"] == "video-short"
    assert result["results"][0]["duration_seconds"] == 240
    assert result["results"][0]["thumbnail_url"] == "https://img.example.com/default.jpg"
    assert result["results"][1]["duration_seconds"] is None
    assert result["results"][0]["step_by_step_requested"] is False
    assert requests[0].url.params["videoDuration"] == "short"
    assert requests[0].url.params["relevanceLanguage"] == "en"

    def unexpected_request(request):
        raise AssertionError(f"Cache miss unexpectedly made request: {request.url}")

    install_transport(monkeypatch, makeup_tutorial_service, unexpected_request)
    cached = makeup_tutorial_service.search_tutorials(
        db_session,
        query="maquiagem natural",
        language="en",
        duration="short",
        difficulty="beginner",
        step_by_step=False,
        max_results=1,
    )

    assert cached["cached"] is True
    assert len(cached["results"]) == 1
    assert cached["results"][0]["video_key"] == "video-short"


@pytest.mark.parametrize(
    "failure",
    [
        httpx.Response(503, json={"error": "unavailable"}),
        httpx.Response(200, text="not-json"),
        httpx.ReadTimeout("synthetic timeout"),
    ],
)
def test_makeup_search_returns_public_fallback_for_provider_failures(
    db_session,
    monkeypatch,
    failure,
):
    monkeypatch.setenv("YOUTUBE_API_KEY", "synthetic-test-key")

    def handler(request):
        if isinstance(failure, Exception):
            raise failure
        return failure

    install_transport(monkeypatch, makeup_tutorial_service, handler)
    result = makeup_tutorial_service.search_tutorials(
        db_session,
        query="maquiagem para festa",
    )

    assert result["results"] == []
    assert result["cached"] is False
    assert result["warning"]
    assert result["search_url"].startswith("https://www.youtube.com/results?")


def test_makeup_search_survives_video_details_failure(db_session, monkeypatch):
    monkeypatch.setenv("YOUTUBE_API_KEY", "synthetic-test-key")
    requests = []

    def handler(request):
        requests.append(request.url.path)
        if request.url.path.endswith("/search"):
            return httpx.Response(200, json=search_response())
        return httpx.Response(503, json={"error": "details unavailable"})

    install_transport(monkeypatch, makeup_tutorial_service, handler)
    result = makeup_tutorial_service.search_tutorials(
        db_session,
        query="maquiagem",
        duration="any",
    )

    assert len(result["results"]) == 2
    assert all(item["duration_seconds"] is None for item in result["results"])
    assert requests == [
        "/youtube/v3/search",
        "/youtube/v3/videos",
    ]


def test_makeup_search_keeps_results_when_cache_write_fails(
    db_session,
    monkeypatch,
):
    monkeypatch.setenv("YOUTUBE_API_KEY", "synthetic-test-key")

    def handler(request):
        if request.url.path.endswith("/search"):
            return httpx.Response(200, json=search_response())
        return httpx.Response(200, json={"items": []})

    install_transport(monkeypatch, makeup_tutorial_service, handler)
    monkeypatch.setattr(
        makeup_tutorial_service.makeup_repository,
        "save_cache",
        lambda *args, **kwargs: (_ for _ in ()).throw(SQLAlchemyError("cache unavailable")),
    )

    result = makeup_tutorial_service.search_tutorials(
        db_session,
        query="maquiagem",
    )

    assert result["results"]
    assert result["warning"] is None


def test_hairstyle_search_filters_duration_and_caches_results(db_session, monkeypatch):
    monkeypatch.setenv("YOUTUBE_API_KEY", "synthetic-test-key")
    requests = []

    def handler(request):
        requests.append(request)
        if request.url.path.endswith("/search"):
            return httpx.Response(200, json=search_response())
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": "video-short",
                        "contentDetails": {"duration": "PT2M30S"},
                    },
                    {
                        "id": "video-long",
                        "contentDetails": {"duration": "PT8M"},
                    },
                ]
            },
        )

    install_transport(monkeypatch, hairstyle_tutorial_service, handler)
    result = hairstyle_tutorial_service.search_tutorials(
        db_session,
        query="  coque para festa ",
        language="es",
        duration="short",
        difficulty="advanced",
        max_results=5,
    )

    assert result["cached"] is False
    assert len(result["results"]) == 1
    assert result["results"][0]["video_key"] == "video-short"
    assert result["results"][0]["duration_seconds"] == 150
    assert result["results"][0]["thumbnail_url"] == "https://img.example.com/default.jpg"
    assert requests[0].url.params["videoDuration"] == "short"
    assert requests[0].url.params["relevanceLanguage"] == "es"

    install_transport(
        monkeypatch,
        hairstyle_tutorial_service,
        lambda request: (_ for _ in ()).throw(AssertionError("expected cache hit")),
    )
    cached = hairstyle_tutorial_service.search_tutorials(
        db_session,
        query="coque para festa",
        language="es",
        duration="short",
        difficulty="advanced",
        max_results=1,
    )

    assert cached["cached"] is True
    assert len(cached["results"]) == 1


@pytest.mark.parametrize(
    "failure",
    [
        httpx.Response(503, json={"error": "unavailable"}),
        httpx.ReadTimeout("synthetic timeout"),
    ],
)
def test_hairstyle_search_converts_provider_http_errors(
    db_session,
    monkeypatch,
    failure,
):
    monkeypatch.setenv("YOUTUBE_API_KEY", "synthetic-test-key")

    def handler(request):
        if isinstance(failure, Exception):
            raise failure
        return failure

    install_transport(monkeypatch, hairstyle_tutorial_service, handler)

    with pytest.raises(hairstyle_tutorial_service.HairstyleTutorialSearchError):
        hairstyle_tutorial_service.search_tutorials(
            db_session,
            query="penteado",
        )


def test_hairstyle_search_rejects_malformed_provider_json(db_session, monkeypatch):
    monkeypatch.setenv("YOUTUBE_API_KEY", "synthetic-test-key")
    install_transport(
        monkeypatch,
        hairstyle_tutorial_service,
        lambda request: httpx.Response(200, text="not-json"),
    )

    with pytest.raises(hairstyle_tutorial_service.HairstyleTutorialSearchError):
        hairstyle_tutorial_service.search_tutorials(
            db_session,
            query="penteado",
        )


def test_hairstyle_search_keeps_results_when_details_json_is_invalid(
    db_session,
    monkeypatch,
):
    monkeypatch.setenv("YOUTUBE_API_KEY", "synthetic-test-key")

    def handler(request):
        if request.url.path.endswith("/search"):
            return httpx.Response(200, json=search_response())
        return httpx.Response(200, text="not-json")

    install_transport(monkeypatch, hairstyle_tutorial_service, handler)
    result = hairstyle_tutorial_service.search_tutorials(
        db_session,
        query="penteado",
    )

    assert len(result["results"]) == 2
    assert all(item["duration_seconds"] is None for item in result["results"])


def test_hairstyle_search_does_not_cache_when_cache_persistence_fails(
    db_session,
    monkeypatch,
):
    monkeypatch.setenv("YOUTUBE_API_KEY", "synthetic-test-key")

    def handler(request):
        if request.url.path.endswith("/search"):
            return httpx.Response(200, json=search_response())
        return httpx.Response(200, json={"items": []})

    install_transport(monkeypatch, hairstyle_tutorial_service, handler)
    monkeypatch.setattr(
        hairstyle_tutorial_service.hairstyle_repository,
        "save_cache",
        lambda *args, **kwargs: (_ for _ in ()).throw(SQLAlchemyError("cache unavailable")),
    )

    with pytest.raises(SQLAlchemyError, match="cache unavailable"):
        hairstyle_tutorial_service.search_tutorials(
            db_session,
            query="penteado",
        )
