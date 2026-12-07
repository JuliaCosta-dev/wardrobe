from uuid import uuid4

import pytest


def create_user(client, email: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "display_name": "Tutorial User",
        },
    )

    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.mark.parametrize(
    ("prefix", "payload"),
    [
        (
            "/api/v1/makeup",
            {
                "platform": "youtube",
                "url": "https://www.youtube.com/watch?v=makeup-video",
                "title": "Synthetic makeup tutorial",
            },
        ),
        (
            "/api/v1/hairstyles",
            {
                "platform": "youtube",
                "url": "https://www.youtube.com/watch?v=hair-video",
                "title": "Synthetic hairstyle tutorial",
            },
        ),
    ],
)
def test_saved_tutorial_endpoints_enforce_profile_ownership(
    client,
    prefix,
    payload,
):
    owner_headers = create_user(client, f"owner-{uuid4()}@example.com")
    other_headers = create_user(client, f"other-{uuid4()}@example.com")

    created = client.post(
        f"{prefix}/tutorials/saved",
        headers=owner_headers,
        json=payload,
    )
    assert created.status_code == 201
    tutorial_id = created.json()["id"]

    duplicate = client.post(
        f"{prefix}/tutorials/saved",
        headers=owner_headers,
        json=payload,
    )
    assert duplicate.status_code == 409

    owner_list = client.get(
        f"{prefix}/tutorials/saved",
        headers=owner_headers,
        params={"skip": 0, "limit": 1},
    )
    assert owner_list.status_code == 200
    assert owner_list.json()["total"] == 1
    assert len(owner_list.json()["items"]) == 1

    other_list = client.get(
        f"{prefix}/tutorials/saved",
        headers=other_headers,
    )
    assert other_list.status_code == 200
    assert other_list.json()["total"] == 0

    foreign_delete = client.delete(
        f"{prefix}/tutorials/saved/{tutorial_id}",
        headers=other_headers,
    )
    assert foreign_delete.status_code == 404

    deleted = client.delete(
        f"{prefix}/tutorials/saved/{tutorial_id}",
        headers=owner_headers,
    )
    assert deleted.status_code == 204

    missing_delete = client.delete(
        f"{prefix}/tutorials/saved/{tutorial_id}",
        headers=owner_headers,
    )
    assert missing_delete.status_code == 404


@pytest.mark.parametrize(
    ("prefix", "url"),
    [
        ("/api/v1/makeup", "https://www.youtube.com/watch?v=makeup-video"),
        ("/api/v1/hairstyles", "https://www.youtube.com/watch?v=hair-video"),
    ],
)
def test_feedback_endpoints_persist_and_reject_mismatched_platform(
    client,
    prefix,
    url,
):
    headers = create_user(client, f"feedback-{uuid4()}@example.com")
    response = client.post(
        f"{prefix}/tutorials/feedback",
        headers=headers,
        json={
            "platform": "youtube",
            "video_key": "synthetic-video",
            "video_url": url,
            "title": "Synthetic tutorial",
            "feedback": "useful",
        },
    )
    assert response.status_code == 200
    assert response.json()["feedback"] == "useful"

    invalid_url = client.post(
        f"{prefix}/tutorials/feedback",
        headers=headers,
        json={
            "platform": "youtube",
            "video_key": "other-video",
            "video_url": "https://example.com/video",
            "feedback": "unavailable",
        },
    )
    assert invalid_url.status_code == 422


@pytest.mark.parametrize(
    ("prefix", "query"),
    [
        ("/api/v1/makeup", "maquiagem"),
        ("/api/v1/hairstyles", "penteado"),
    ],
)
def test_tutorial_search_endpoint_returns_fallback_without_provider_key(
    client,
    monkeypatch,
    prefix,
    query,
):
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    headers = create_user(client, f"search-{uuid4()}@example.com")

    response = client.get(
        f"{prefix}/tutorials/search",
        headers=headers,
        params={"q": query},
    )

    assert response.status_code == 200
    assert response.json()["results"] == []
    assert response.json()["cached"] is False
    assert response.json()["warning"]


@pytest.mark.parametrize(
    ("prefix", "suffix"),
    [
        ("/api/v1/makeup", "recommendations"),
        ("/api/v1/hairstyles", "recommendations"),
    ],
)
def test_recommendation_endpoint_hides_outfits_outside_profile(
    client,
    prefix,
    suffix,
):
    headers = create_user(client, f"recommendation-{uuid4()}@example.com")

    response = client.get(
        f"{prefix}/outfits/{uuid4()}/{suffix}",
        headers=headers,
    )

    assert response.status_code == 404
