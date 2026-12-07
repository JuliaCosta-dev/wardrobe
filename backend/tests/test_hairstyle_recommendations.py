from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.hairstyle_tutorial import (
    HairstyleTutorialFeedback,
    SavedHairstyleTutorial,
)
from app.models.outfit import Outfit
from app.models.profile import Profile
from app.models.user import User
from app.services import hairstyle_recommendation_service, hairstyle_tutorial_service


def create_owner(client, db_session, email: str):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "display_name": "Hair Test",
        },
    )
    assert response.status_code == 201

    profile = db_session.scalar(
        select(Profile).join(User, User.id == Profile.user_id).where(User.email == email)
    )
    assert profile is not None

    return profile, {"Authorization": f"Bearer {response.json()['access_token']}"}


def create_outfit(db_session, profile_id, *, occasion="casual", formality=2):
    now = datetime.now(UTC)
    outfit = Outfit(
        profile_id=profile_id,
        occasion=occasion,
        season="summer",
        formality=formality,
        signature=uuid4().hex + uuid4().hex,
        generated_at=now,
        expires_at=now + timedelta(days=30),
    )
    db_session.add(outfit)
    db_session.flush()
    return outfit


def tutorial_result(video_key: str, platform: str, url: str) -> dict:
    return {
        "video_key": video_key,
        "platform": platform,
        "url": url,
        "title": f"Tutorial {video_key}",
        "description": None,
        "thumbnail_url": None,
        "channel_title": "Synthetic channel",
        "duration_seconds": 180,
        "published_at": None,
        "feedback": None,
    }


def test_recommendation_endpoint_uses_preferences_saved_tutorials_and_feedback(
    client,
    db_session,
    monkeypatch,
):
    profile, headers = create_owner(client, db_session, "hair-recommendation@example.com")
    profile.preferences = {
        "hair_preferences": {
            "preferred_styles": ["romântico"],
            "length": " longo ",
            "texture": "ondulado",
            "density": " médio ",
            "heat_preference": "avoid",
        }
    }
    outfit = create_outfit(db_session, profile.id, occasion="casamento", formality=4)

    saved = SavedHairstyleTutorial(
        profile_id=profile.id,
        platform="youtube",
        url="https://youtu.be/saved-hair-video",
        title=None,
        creator="Synthetic creator",
        language="pt",
        duration_seconds=240,
        difficulty="beginner",
        step_by_step=True,
        notes="Minha opção salva",
    )
    excluded_saved = SavedHairstyleTutorial(
        profile_id=profile.id,
        platform="youtube",
        url="https://youtu.be/too-long-video",
        title="Long video",
        language="pt",
        duration_seconds=241,
        difficulty="beginner",
        step_by_step=True,
    )
    db_session.add_all([saved, excluded_saved])
    db_session.flush()

    db_session.add_all(
        [
            HairstyleTutorialFeedback(
                profile_id=profile.id,
                platform="youtube",
                video_key="search-video",
                video_url="https://youtube.com/watch?v=search-video",
                title="Search video",
                feedback="useful",
            ),
            HairstyleTutorialFeedback(
                profile_id=profile.id,
                platform="youtube",
                video_key="saved-hair-video",
                video_url="https://youtu.be/saved-hair-video",
                title="Saved video",
                feedback="useful",
            ),
            HairstyleTutorialFeedback(
                profile_id=profile.id,
                platform="instagram",
                video_key="instagram-video",
                video_url="https://www.instagram.com/reel/123/",
                title="Instagram video",
                feedback="unavailable",
            ),
        ]
    )

    queries = []

    def fake_search(db, **kwargs):
        queries.append(kwargs)
        return {
            "results": [
                tutorial_result(
                    "search-video",
                    "youtube",
                    "https://youtube.com/watch?v=search-video",
                ),
                tutorial_result(
                    "instagram-video",
                    "instagram",
                    "https://www.instagram.com/reel/123/",
                ),
            ]
        }

    monkeypatch.setattr(hairstyle_tutorial_service, "search_tutorials", fake_search)

    response = client.get(
        f"/api/v1/hairstyles/outfits/{outfit.id}/recommendations"
        "?language=pt&duration=short&difficulty=beginner&step_by_step=true",
        headers=headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["outfit_id"] == str(outfit.id)
    assert body["simple"]["name"] == "Penteado preso sem calor"
    assert body["elaborate"]["name"] == "Penteado elaborado com tranças e torções"
    assert "Creme ou finalizador de sua preferência" in body["simple"]["materials"]
    assert all("sem calor" in query["query"] for query in queries)
    assert all(query["language"] == "pt" for query in queries)
    assert all(query["step_by_step"] is True for query in queries)
    assert all(query["difficulty"] == "beginner" for query in queries)

    for level in (body["simple"], body["elaborate"]):
        videos = {item["video_key"]: item for item in level["tutorials"]}
        assert set(videos) == {"search-video", "saved-hair-video"}
        assert videos["search-video"]["feedback"] == "useful"
        assert videos["saved-hair-video"]["feedback"] == "useful"
        assert videos["saved-hair-video"]["title"] == "Tutorial salvo"


def test_recommendation_endpoint_uses_context_fallbacks_and_omits_bad_preferences(
    client,
    db_session,
    monkeypatch,
):
    profile, headers = create_owner(client, db_session, "hair-fallback@example.com")
    profile.preferences = {"hair_preferences": ["invalid-json-shape"]}
    outfit = create_outfit(db_session, profile.id, occasion="reunião de trabalho", formality=2)

    monkeypatch.setattr(
        hairstyle_tutorial_service,
        "search_tutorials",
        lambda db, **kwargs: {"results": []},
    )

    response = client.get(
        f"/api/v1/hairstyles/outfits/{outfit.id}/recommendations",
        headers=headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["simple"]["name"] == "Rabo de cavalo baixo alinhado"
    assert body["elaborate"]["name"] == "Coque estruturado com acabamento elegante"
    assert body["simple"]["tutorials"] == []


def test_recommendation_endpoint_hides_outfit_owned_by_another_profile(
    client,
    db_session,
    monkeypatch,
):
    owner, _ = create_owner(client, db_session, "hair-owner@example.com")
    _, other_headers = create_owner(client, db_session, "hair-other@example.com")
    outfit = create_outfit(db_session, owner.id)

    search_called = False

    def unexpected_search(db, **kwargs):
        nonlocal search_called
        search_called = True
        return {"results": []}

    monkeypatch.setattr(hairstyle_tutorial_service, "search_tutorials", unexpected_search)

    response = client.get(
        f"/api/v1/hairstyles/outfits/{outfit.id}/recommendations",
        headers=other_headers,
    )

    assert response.status_code == 404
    assert search_called is False


def test_recommendation_endpoint_translates_tutorial_provider_errors(
    client,
    db_session,
    monkeypatch,
):
    profile, headers = create_owner(client, db_session, "hair-provider-error@example.com")
    outfit = create_outfit(db_session, profile.id)

    def failed_search(db, **kwargs):
        raise hairstyle_tutorial_service.HairstyleTutorialSearchError("provider unavailable")

    monkeypatch.setattr(hairstyle_tutorial_service, "search_tutorials", failed_search)

    response = client.get(
        f"/api/v1/hairstyles/outfits/{outfit.id}/recommendations",
        headers=headers,
    )

    assert response.status_code == 502


def test_recommendation_service_rejects_outfit_from_another_profile(
    client,
    db_session,
):
    owner, _ = create_owner(client, db_session, "hair-service-owner@example.com")
    other_profile, _ = create_owner(client, db_session, "hair-service-other@example.com")
    outfit = create_outfit(db_session, owner.id)

    with pytest.raises(hairstyle_recommendation_service.HairstyleOutfitNotFoundError):
        hairstyle_recommendation_service.get_hairstyle_recommendation(
            db_session,
            profile=other_profile,
            outfit_id=outfit.id,
        )
