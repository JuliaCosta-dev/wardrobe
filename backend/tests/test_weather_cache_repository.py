from datetime import UTC, datetime, timedelta

import pytest

from app.repositories import weather_cache_repository


def test_weather_cache_lookup_and_upsert(db_session):
    latitude = -23.5505
    longitude = -46.6333
    expires_at = datetime.now(UTC) + timedelta(minutes=30)

    assert weather_cache_repository.get_by_coordinates(db_session, latitude, longitude) is None

    first = weather_cache_repository.save(
        db_session,
        latitude=latitude,
        longitude=longitude,
        payload={"temperature": 21},
        last_modified="first-version",
        expires_at=expires_at,
    )
    first_id = first.id

    assert first.payload == {"temperature": 21}
    assert first.last_modified == "first-version"
    assert (
        weather_cache_repository.get_by_coordinates(db_session, latitude, longitude).id == first_id
    )

    updated = weather_cache_repository.save(
        db_session,
        latitude=latitude,
        longitude=longitude,
        payload={"temperature": 25},
        last_modified="second-version",
        expires_at=expires_at + timedelta(minutes=10),
    )

    assert updated.id == first_id
    assert updated.payload == {"temperature": 25}
    assert updated.last_modified == "second-version"
    assert updated.expires_at == expires_at + timedelta(minutes=10)


def test_weather_cache_save_reports_missing_row_after_upsert(
    db_session,
    monkeypatch,
):
    monkeypatch.setattr(
        weather_cache_repository,
        "get_by_coordinates",
        lambda *args, **kwargs: None,
    )

    with pytest.raises(RuntimeError, match="recuperar o cache"):
        weather_cache_repository.save(
            db_session,
            latitude=-23.5505,
            longitude=-46.6333,
            payload={"temperature": 21},
            last_modified=None,
            expires_at=datetime.now(UTC) + timedelta(minutes=10),
        )
