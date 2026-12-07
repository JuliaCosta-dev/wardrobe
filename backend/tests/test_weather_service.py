from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from app.integrations.weather.met_no_client import WeatherProviderResult
from app.repositories import weather_cache_repository
from app.services import weather_service
from app.services.weather_service import (
    WeatherLocationRequiredError,
    WeatherUnavailableError,
    _extract_weather,
    _parse_datetime,
    get_weather,
)


def forecast_payload(temperature: float = 21.5) -> dict:
    return {
        "properties": {
            "meta": {"updated_at": "2099-01-01T00:00:00Z"},
            "timeseries": [
                {
                    "time": "2099-01-01T03:00:00Z",
                    "data": {
                        "instant": {
                            "details": {
                                "air_temperature": temperature,
                                "wind_speed": 3.2,
                            }
                        },
                        "next_6_hours": {
                            "summary": {"symbol_code": "cloudy"},
                            "details": {
                                "probability_of_precipitation": 20,
                                "precipitation_amount": 0.4,
                            },
                        },
                    },
                }
            ],
        }
    }


def profile_with_location(latitude: float = -23.55052, longitude: float = -46.63331):
    return SimpleNamespace(
        id=uuid4(),
        latitude=latitude,
        longitude=longitude,
    )


def test_extracts_weather_from_met_no_payload():
    payload = {
        "properties": {
            "meta": {
                "updated_at": "2026-11-24T12:00:00Z",
            },
            "timeseries": [
                {
                    "time": "2099-11-24T15:00:00Z",
                    "data": {
                        "instant": {
                            "details": {
                                "air_temperature": 28.5,
                                "wind_speed": 4.2,
                            }
                        },
                        "next_1_hours": {
                            "summary": {
                                "symbol_code": "rain",
                            },
                            "details": {
                                "precipitation_amount": 2.5,
                                "probability_of_precipitation": 70,
                            },
                        },
                    },
                }
            ],
        }
    }

    result = _extract_weather(
        payload=payload,
        is_stale=False,
    )

    assert result.temperature == 28.5
    assert result.wind_speed == 4.2
    assert result.precipitation_amount == 2.5
    assert result.precipitation_probability == 70
    assert result.symbol_code == "rain"
    assert result.is_stale is False


def test_marks_cached_forecast_as_stale():
    payload = {
        "properties": {
            "meta": {},
            "timeseries": [
                {
                    "time": "2099-11-24T15:00:00Z",
                    "data": {
                        "instant": {
                            "details": {
                                "air_temperature": 22,
                            }
                        }
                    },
                }
            ],
        }
    }

    result = _extract_weather(
        payload=payload,
        is_stale=True,
    )

    assert result.is_stale is True
    assert result.temperature == 22


def test_rejects_empty_forecast():
    with pytest.raises(ValueError):
        _extract_weather(
            payload={"properties": {"meta": {}, "timeseries": []}},
            is_stale=False,
        )


def test_weather_parser_rejects_missing_timezone():
    with pytest.raises(ValueError, match="sem fuso"):
        _parse_datetime("2099-01-01T12:00:00")


def test_extract_weather_uses_fallback_period_and_last_available_forecast():
    result = _extract_weather(
        payload={
            "properties": {
                "meta": {},
                "timeseries": [
                    None,
                    {"time": "invalid"},
                    {
                        "time": "2000-01-01T12:00:00Z",
                        "data": {
                            "instant": {"details": {"air_temperature": 17}},
                            "next_12_hours": {
                                "summary": {"symbol_code": "clear"},
                                "details": {
                                    "probability_of_precipitation": "unknown",
                                    "precipitation_amount": None,
                                },
                            },
                        },
                    },
                ],
            }
        },
        is_stale=False,
    )

    assert result.temperature == 17
    assert result.wind_speed is None
    assert result.precipitation_probability is None
    assert result.precipitation_amount is None
    assert result.symbol_code == "clear"


def test_extract_weather_rejects_timeseries_without_interpretable_items():
    with pytest.raises(ValueError, match="interpretar"):
        _extract_weather(
            payload={
                "properties": {
                    "meta": {},
                    "timeseries": [None, {"time": "invalid"}],
                }
            },
            is_stale=False,
        )


def test_weather_requires_profile_coordinates(db_session):
    profile = profile_with_location(latitude=None, longitude=None)

    with pytest.raises(WeatherLocationRequiredError):
        get_weather(db_session, profile)


def test_weather_returns_valid_database_cache_without_external_request(db_session, monkeypatch):
    profile = profile_with_location()
    weather_cache_repository.save(
        db_session,
        latitude=round(profile.latitude, 4),
        longitude=round(profile.longitude, 4),
        payload=forecast_payload(),
        last_modified="synthetic-last-modified",
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
    )

    def unexpected_request(**kwargs):
        raise AssertionError(f"Unexpected provider request: {kwargs}")

    monkeypatch.setattr(weather_service.met_no_client, "fetch_forecast", unexpected_request)

    result = get_weather(db_session, profile)

    assert result.temperature == 21.5
    assert result.is_stale is False


def test_weather_fetches_and_persists_forecast_for_normalized_location(
    db_session,
    monkeypatch,
):
    profile = profile_with_location()
    calls = []

    def fetch_forecast(**kwargs):
        calls.append(kwargs)
        return WeatherProviderResult(
            status_code=200,
            payload=forecast_payload(24),
            last_modified="new-version",
            expires_at=None,
        )

    monkeypatch.setattr(weather_service.met_no_client, "fetch_forecast", fetch_forecast)

    result = get_weather(db_session, profile)
    cache = weather_cache_repository.get_by_coordinates(
        db_session,
        round(profile.latitude, 4),
        round(profile.longitude, 4),
    )

    assert result.temperature == 24
    assert result.is_stale is False
    assert calls == [{"latitude": -23.5505, "longitude": -46.6333, "last_modified": None}]
    assert cache is not None
    assert cache.payload == forecast_payload(24)
    assert cache.last_modified == "new-version"
    assert cache.expires_at >= datetime.now(UTC) + timedelta(
        minutes=weather_service.settings.weather_fallback_ttl_minutes - 1
    )


def test_weather_applies_minimum_expiration_when_provider_header_is_stale(
    db_session,
    monkeypatch,
):
    profile = profile_with_location()
    monkeypatch.setattr(
        weather_service.met_no_client,
        "fetch_forecast",
        lambda **kwargs: WeatherProviderResult(
            status_code=200,
            payload=forecast_payload(),
            last_modified=None,
            expires_at=datetime.now(UTC) - timedelta(minutes=5),
        ),
    )

    get_weather(db_session, profile)

    cache = weather_cache_repository.get_by_coordinates(
        db_session,
        round(profile.latitude, 4),
        round(profile.longitude, 4),
    )
    assert cache is not None
    assert cache.expires_at > datetime.now(UTC)


def test_weather_refreshes_cached_forecast_after_not_modified_response(
    db_session,
    monkeypatch,
):
    profile = profile_with_location()
    cache = weather_cache_repository.save(
        db_session,
        latitude=round(profile.latitude, 4),
        longitude=round(profile.longitude, 4),
        payload=forecast_payload(),
        last_modified="previous-version",
        expires_at=datetime.now(UTC) - timedelta(minutes=1),
    )
    old_fetched_at = cache.fetched_at
    calls = []

    def fetch_forecast(**kwargs):
        calls.append(kwargs)
        return WeatherProviderResult(
            status_code=304,
            payload=None,
            last_modified="refreshed-version",
            expires_at=datetime.now(UTC) + timedelta(minutes=30),
        )

    monkeypatch.setattr(weather_service.met_no_client, "fetch_forecast", fetch_forecast)

    result = get_weather(db_session, profile)

    assert result.temperature == 21.5
    assert result.is_stale is False
    assert calls[0]["last_modified"] == "previous-version"
    assert cache.last_modified == "refreshed-version"
    assert cache.fetched_at >= old_fetched_at


def test_weather_returns_stale_cache_when_provider_fails(db_session, monkeypatch):
    profile = profile_with_location()
    weather_cache_repository.save(
        db_session,
        latitude=round(profile.latitude, 4),
        longitude=round(profile.longitude, 4),
        payload=forecast_payload(18),
        last_modified=None,
        expires_at=datetime.now(UTC) - timedelta(minutes=1),
    )

    def fail_request(**kwargs):
        raise httpx.ReadTimeout("synthetic timeout")

    monkeypatch.setattr(weather_service.met_no_client, "fetch_forecast", fail_request)

    result = get_weather(db_session, profile)

    assert result.temperature == 18
    assert result.is_stale is True


def test_weather_rejects_invalid_stale_cache_after_provider_failure(
    db_session,
    monkeypatch,
):
    profile = profile_with_location()
    weather_cache_repository.save(
        db_session,
        latitude=round(profile.latitude, 4),
        longitude=round(profile.longitude, 4),
        payload={"properties": {"meta": {}, "timeseries": []}},
        last_modified=None,
        expires_at=datetime.now(UTC) - timedelta(minutes=1),
    )
    monkeypatch.setattr(
        weather_service.met_no_client,
        "fetch_forecast",
        lambda **kwargs: (_ for _ in ()).throw(httpx.ReadTimeout("synthetic timeout")),
    )

    with pytest.raises(WeatherUnavailableError, match="Não foi possível obter"):
        get_weather(db_session, profile)


@pytest.mark.parametrize(
    ("result", "message"),
    [
        (
            WeatherProviderResult(
                status_code=200,
                payload=None,
                last_modified=None,
                expires_at=None,
            ),
            "Não foi possível obter",
        ),
        (
            WeatherProviderResult(
                status_code=304,
                payload=None,
                last_modified=None,
                expires_at=None,
            ),
            "Não foi possível obter",
        ),
    ],
)
def test_weather_rejects_unusable_provider_responses_without_cache(
    db_session,
    monkeypatch,
    result,
    message,
):
    monkeypatch.setattr(
        weather_service.met_no_client,
        "fetch_forecast",
        lambda **kwargs: result,
    )

    with pytest.raises(WeatherUnavailableError, match=message):
        get_weather(db_session, profile_with_location())
