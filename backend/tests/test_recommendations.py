from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.schemas.weather import WeatherRead
from app.services import (
    contextual_outfit_generator,
    recommendation_service,
    weather_service,
)


def create_user(client, email: str) -> dict[str, str]:
    """Cria um usuário e devolve o cabeçalho de autenticação."""

    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "display_name": "Recommendation User",
        },
    )

    assert response.status_code == 201

    token = response.json()["access_token"]

    return {"Authorization": f"Bearer {token}"}


def test_recommendation_requires_authentication(client):
    """Impede a geração de recomendações sem autenticação."""

    response = client.post(
        "/api/v1/recommendations/outfit",
        json={},
    )

    assert response.status_code == 401


def test_recommendation_rejects_garment_ids(client):
    """Rejeita campos não permitidos na solicitação de recomendação."""

    headers = create_user(
        client,
        "recommendation-validation@example.com",
    )

    response = client.post(
        "/api/v1/recommendations/outfit",
        headers=headers,
        json={
            "garment_ids": [
                "00000000-0000-0000-0000-000000000001",
            ],
        },
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    ("error_type", "message", "status_code"),
    [
        (weather_service.WeatherLocationRequiredError, "location missing", 422),
        (weather_service.WeatherUnavailableError, "weather unavailable", 503),
        (recommendation_service.RecommendationError, "recommendation conflict", 409),
        (contextual_outfit_generator.ContextualOutfitError, "closet incomplete", 409),
    ],
)
def test_recommendation_endpoint_maps_service_errors(
    client,
    monkeypatch,
    error_type,
    message,
    status_code,
):
    headers = create_user(client, f"recommendation-error-{uuid4()}@example.com")
    error = error_type(message)

    def fail_recommendation(**kwargs):
        raise error

    monkeypatch.setattr(recommendation_service, "recommend_outfit", fail_recommendation)
    response = client.post(
        "/api/v1/recommendations/outfit",
        headers=headers,
        json={},
    )

    assert response.status_code == status_code


def test_recommendation_endpoint_persists_and_returns_recommendation(
    client,
    monkeypatch,
):
    headers = create_user(client, f"recommendation-success-{uuid4()}@example.com")
    profile_update = client.patch(
        "/api/v1/profile/me",
        headers=headers,
        json={"latitude": -23.5505, "longitude": -46.6333},
    )
    assert profile_update.status_code == 200

    for name, category in (
        ("Synthetic top", "tops"),
        ("Synthetic bottom", "bottoms"),
        ("Synthetic shoes", "shoes"),
    ):
        response = client.post(
            "/api/v1/garments",
            headers=headers,
            json={
                "name": name,
                "category": category,
                "colors": [],
                "season_tags": [],
                "occasion_tags": [],
                "status": "available",
            },
        )
        assert response.status_code == 201

    weather = WeatherRead(
        temperature=23,
        forecast_time=datetime.now(UTC),
    )
    monkeypatch.setattr(weather_service, "get_weather", lambda **kwargs: weather)

    response = client.post(
        "/api/v1/recommendations/outfit",
        headers=headers,
        json={"occasion": "casual", "season": "summer", "formality": 2},
    )

    assert response.status_code == 201
    result = response.json()
    assert result["outfit"]["occasion"] == "casual"
    assert result["weather"]["temperature"] == 23
    assert result["score"] >= 0
    assert result["outfit"]["items"]
