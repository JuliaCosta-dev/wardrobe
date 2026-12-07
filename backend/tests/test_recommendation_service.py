from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.models.garment import Garment
from app.models.profile import Profile
from app.models.user import User
from app.schemas.recommendations import OutfitRecommendationRequest
from app.schemas.weather import WeatherRead
from app.services import recommendation_service


def create_profile(db_session, *, preferences=None) -> Profile:
    user = User(
        email=f"{uuid4()}@example.com",
        password_hash="synthetic-test-hash",
    )
    db_session.add(user)
    db_session.flush()

    profile = Profile(
        user_id=user.id,
        display_name="Recommendation Profile",
        preferences=preferences or {},
    )
    db_session.add(profile)
    db_session.flush()
    return profile


def add_required_garments(db_session, profile_id):
    garments = [
        Garment(
            profile_id=profile_id,
            name="Synthetic top",
            category="tops",
            primary_color="blue",
            warmth_level=2,
            status="available",
        ),
        Garment(
            profile_id=profile_id,
            name="Synthetic bottom",
            category="bottoms",
            primary_color="black",
            warmth_level=2,
            status="available",
        ),
        Garment(
            profile_id=profile_id,
            name="Synthetic shoes",
            category="shoes",
            primary_color="black",
            warmth_level=1,
            status="available",
        ),
    ]
    db_session.add_all(garments)
    db_session.flush()
    return garments


def sample_weather() -> WeatherRead:
    return WeatherRead(
        temperature=28,
        precipitation_probability=60,
        forecast_time=datetime.now(UTC),
    )


def test_recommend_outfit_persists_real_combination(db_session, monkeypatch):
    profile = create_profile(
        db_session,
        preferences={
            "recommendations_enabled": True,
            "preferred_colors": ["blue"],
            "preferred_styles": [],
        },
    )
    add_required_garments(db_session, profile.id)
    weather = sample_weather()
    monkeypatch.setattr(
        recommendation_service.weather_service, "get_weather", lambda **kwargs: weather
    )

    outfit, returned_weather = recommendation_service.recommend_outfit(
        db_session,
        profile,
        OutfitRecommendationRequest(
            occasion="casual",
            season="summer",
            formality=2,
        ),
    )

    assert returned_weather == weather
    assert outfit.profile_id == profile.id
    assert outfit.occasion == "casual"
    assert outfit.recommendation_score is not None
    assert outfit.weather_snapshot["temperature"] == 28
    assert {item.role for item in outfit.items} == {"top", "bottom", "shoes"}
    assert all(item.garment.profile_id == profile.id for item in outfit.items)


def test_recommend_outfit_respects_disabled_preference(db_session, monkeypatch):
    profile = create_profile(
        db_session,
        preferences={"recommendations_enabled": False},
    )
    monkeypatch.setattr(
        recommendation_service.weather_service, "get_weather", lambda **kwargs: sample_weather()
    )

    with pytest.raises(recommendation_service.RecommendationError, match="desativadas"):
        recommendation_service.recommend_outfit(
            db_session,
            profile,
            OutfitRecommendationRequest(),
        )


def test_recommend_outfit_reports_missing_profile(db_session, monkeypatch):
    profile = Profile(
        id=uuid4(),
        user_id=uuid4(),
        display_name="Missing profile",
        preferences={},
    )
    monkeypatch.setattr(
        recommendation_service.weather_service, "get_weather", lambda **kwargs: sample_weather()
    )

    with pytest.raises(recommendation_service.RecommendationError, match="Perfil não encontrado"):
        recommendation_service.recommend_outfit(
            db_session,
            profile,
            OutfitRecommendationRequest(),
        )


def test_recommend_outfit_translates_insufficient_closet(db_session, monkeypatch):
    profile = create_profile(db_session)
    db_session.add(
        Garment(
            profile_id=profile.id,
            name="Only top",
            category="tops",
            status="available",
        )
    )
    db_session.flush()
    monkeypatch.setattr(
        recommendation_service.weather_service, "get_weather", lambda **kwargs: sample_weather()
    )

    with pytest.raises(recommendation_service.RecommendationError, match="calçado"):
        recommendation_service.recommend_outfit(
            db_session,
            profile,
            OutfitRecommendationRequest(),
        )
