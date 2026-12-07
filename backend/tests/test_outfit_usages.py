from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.outfit_usages import OutfitUsageCreate, OutfitUsageUpdate
from app.services import outfit_usage_service


def create_user(client, email: str) -> dict[str, str]:
    """Cria um usuário autenticado."""

    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "display_name": "Usage User",
        },
    )

    assert response.status_code == 201

    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def create_garment(
    client,
    headers: dict[str, str],
    name: str,
    category: str,
) -> dict:
    """Cadastra uma peça para os testes."""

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

    return response.json()


def create_outfit(client, headers: dict[str, str]) -> dict:
    """Monta o closet mínimo e gera um look."""

    create_garment(client, headers, "Camiseta", "tops")
    create_garment(client, headers, "Calça", "bottoms")
    create_garment(client, headers, "Tênis", "shoes")

    response = client.post(
        "/api/v1/outfits/generate",
        headers=headers,
        json={},
    )

    assert response.status_code == 201

    return response.json()


def test_usage_requires_authentication(client):
    response = client.post(
        f"/api/v1/outfits/{uuid4()}/usages",
        json={},
    )

    assert response.status_code == 401


def test_create_usage(client):
    headers = create_user(client, "usage-create@example.com")
    outfit = create_outfit(client, headers)

    response = client.post(
        f"/api/v1/outfits/{outfit['id']}/usages",
        headers=headers,
        json={
            "notes": "Utilizado no trabalho.",
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["outfit_id"] == outfit["id"]
    assert data["notes"] == "Utilizado no trabalho."
    assert data["used_at"] is not None


def test_same_outfit_can_have_multiple_usages(client):
    headers = create_user(client, "usage-multiple@example.com")
    outfit = create_outfit(client, headers)

    first_date = datetime.now(UTC) - timedelta(days=5)
    second_date = datetime.now(UTC) - timedelta(days=2)

    first = client.post(
        f"/api/v1/outfits/{outfit['id']}/usages",
        headers=headers,
        json={"used_at": first_date.isoformat()},
    )

    second = client.post(
        f"/api/v1/outfits/{outfit['id']}/usages",
        headers=headers,
        json={"used_at": second_date.isoformat()},
    )

    assert first.status_code == 201
    assert second.status_code == 201

    assert first.json()["id"] != second.json()["id"]


def test_user_cannot_register_usage_for_another_users_outfit(client):
    first_headers = create_user(client, "usage-owner@example.com")
    second_headers = create_user(client, "usage-other@example.com")

    outfit = create_outfit(client, first_headers)

    response = client.post(
        f"/api/v1/outfits/{outfit['id']}/usages",
        headers=second_headers,
        json={},
    )

    assert response.status_code == 404


def test_list_usages(client):
    headers = create_user(client, "usage-list@example.com")
    outfit = create_outfit(client, headers)

    for _ in range(2):
        response = client.post(
            f"/api/v1/outfits/{outfit['id']}/usages",
            headers=headers,
            json={},
        )

        assert response.status_code == 201

    response = client.get(
        f"/api/v1/outfits/{outfit['id']}/usages",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["total"] == 2


def test_list_profile_usages(client):
    headers = create_user(client, "usage-profile-list@example.com")
    outfit = create_outfit(client, headers)

    client.post(
        f"/api/v1/outfits/{outfit['id']}/usages",
        headers=headers,
        json={},
    )

    response = client.get(
        "/api/v1/outfit-usages",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["total"] == 1


def test_update_usage(client):
    headers = create_user(client, "usage-update@example.com")
    outfit = create_outfit(client, headers)

    created = client.post(
        f"/api/v1/outfits/{outfit['id']}/usages",
        headers=headers,
        json={"notes": "Original"},
    )

    usage_id = created.json()["id"]

    response = client.patch(
        f"/api/v1/outfit-usages/{usage_id}",
        headers=headers,
        json={"notes": "Atualizado"},
    )

    assert response.status_code == 200
    assert response.json()["notes"] == "Atualizado"


def test_delete_usage(client):
    headers = create_user(client, "usage-delete@example.com")
    outfit = create_outfit(client, headers)

    created = client.post(
        f"/api/v1/outfits/{outfit['id']}/usages",
        headers=headers,
        json={},
    )

    usage_id = created.json()["id"]

    response = client.delete(
        f"/api/v1/outfit-usages/{usage_id}",
        headers=headers,
    )

    assert response.status_code == 204

    # Excluir a utilização não exclui o look.
    outfit_response = client.get(
        f"/api/v1/outfits/{outfit['id']}",
        headers=headers,
    )

    assert outfit_response.status_code == 200


def test_usage_rejects_unknown_fields(client):
    headers = create_user(client, "usage-extra@example.com")
    outfit = create_outfit(client, headers)

    response = client.post(
        f"/api/v1/outfits/{outfit['id']}/usages",
        headers=headers,
        json={
            "profile_id": str(uuid4()),
        },
    )

    assert response.status_code == 422


def test_usage_rejects_naive_datetime(client):
    headers = create_user(client, "usage-naive-date@example.com")
    outfit = create_outfit(client, headers)

    response = client.post(
        f"/api/v1/outfits/{outfit['id']}/usages",
        headers=headers,
        json={
            "used_at": "2026-11-27T10:00:00",
        },
    )

    assert response.status_code == 422


def test_usage_detail_and_mutations_enforce_profile_ownership(client):
    owner_headers = create_user(client, "usage-detail-owner@example.com")
    other_headers = create_user(client, "usage-detail-other@example.com")
    outfit = create_outfit(client, owner_headers)
    created = client.post(
        f"/api/v1/outfits/{outfit['id']}/usages",
        headers=owner_headers,
        json={"notes": "Synthetic usage"},
    )
    assert created.status_code == 201
    usage_id = created.json()["id"]

    owned = client.get(
        f"/api/v1/outfit-usages/{usage_id}",
        headers=owner_headers,
    )
    assert owned.status_code == 200

    foreign_read = client.get(
        f"/api/v1/outfit-usages/{usage_id}",
        headers=other_headers,
    )
    assert foreign_read.status_code == 404

    empty_update = client.patch(
        f"/api/v1/outfit-usages/{usage_id}",
        headers=owner_headers,
        json={},
    )
    assert empty_update.status_code == 422

    foreign_update = client.patch(
        f"/api/v1/outfit-usages/{usage_id}",
        headers=other_headers,
        json={"notes": "Not allowed"},
    )
    assert foreign_update.status_code == 404

    foreign_delete = client.delete(
        f"/api/v1/outfit-usages/{usage_id}",
        headers=other_headers,
    )
    assert foreign_delete.status_code == 404

    missing_id = str(uuid4())
    assert (
        client.get(f"/api/v1/outfit-usages/{missing_id}", headers=owner_headers).status_code == 404
    )
    assert (
        client.patch(
            f"/api/v1/outfit-usages/{missing_id}",
            headers=owner_headers,
            json={"notes": "Missing"},
        ).status_code
        == 404
    )
    assert (
        client.delete(f"/api/v1/outfit-usages/{missing_id}", headers=owner_headers).status_code
        == 404
    )


def test_profile_usage_date_filters_and_missing_outfit(client):
    headers = create_user(client, "usage-date-filters@example.com")
    outfit = create_outfit(client, headers)
    first_date = datetime(2026, 1, 10, tzinfo=UTC)
    second_date = datetime(2026, 1, 20, tzinfo=UTC)
    for used_at in (first_date, second_date):
        response = client.post(
            f"/api/v1/outfits/{outfit['id']}/usages",
            headers=headers,
            json={"used_at": used_at.isoformat()},
        )
        assert response.status_code == 201

    filtered = client.get(
        "/api/v1/outfit-usages",
        headers=headers,
        params={
            "start_date": "2026-01-15T00:00:00Z",
            "end_date": "2026-01-25T00:00:00Z",
            "outfit_id": outfit["id"],
        },
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["used_at"].startswith("2026-01-20")

    invalid_range = client.get(
        "/api/v1/outfit-usages",
        headers=headers,
        params={
            "start_date": "2026-01-25T00:00:00Z",
            "end_date": "2026-01-15T00:00:00Z",
        },
    )
    assert invalid_range.status_code == 422

    missing_outfit = client.get(
        f"/api/v1/outfits/{uuid4()}/usages",
        headers=headers,
    )
    assert missing_outfit.status_code == 404


def test_usage_service_rolls_back_when_repository_operations_fail(monkeypatch):
    profile_id = uuid4()
    outfit_id = uuid4()
    usage_id = uuid4()
    rollback_calls = []
    db = SimpleNamespace(
        scalar=lambda statement: SimpleNamespace(id=outfit_id),
        rollback=lambda: rollback_calls.append(True),
    )

    def fail(*args, **kwargs):
        raise RuntimeError("synthetic repository failure")

    monkeypatch.setattr(outfit_usage_service.repository, "create", fail)
    with pytest.raises(RuntimeError, match="synthetic repository failure"):
        outfit_usage_service.create_usage(
            db,
            profile_id=profile_id,
            outfit_id=outfit_id,
            data=OutfitUsageCreate(),
        )

    monkeypatch.setattr(outfit_usage_service.repository, "list_by_outfit", fail)
    with pytest.raises(RuntimeError, match="synthetic repository failure"):
        outfit_usage_service.list_outfit_usages(
            db,
            profile_id=profile_id,
            outfit_id=outfit_id,
            skip=0,
            limit=20,
        )

    monkeypatch.setattr(outfit_usage_service.repository, "list_by_profile", fail)
    with pytest.raises(RuntimeError, match="synthetic repository failure"):
        outfit_usage_service.list_profile_usages(
            db,
            profile_id=profile_id,
            start_date=None,
            end_date=None,
            outfit_id=None,
            skip=0,
            limit=20,
        )

    monkeypatch.setattr(
        outfit_usage_service.repository,
        "get_by_id",
        lambda **kwargs: SimpleNamespace(id=usage_id),
    )
    monkeypatch.setattr(outfit_usage_service.repository, "update", fail)
    with pytest.raises(RuntimeError, match="synthetic repository failure"):
        outfit_usage_service.update_usage(
            db,
            profile_id=profile_id,
            usage_id=usage_id,
            data=OutfitUsageUpdate(notes="updated"),
        )

    monkeypatch.setattr(outfit_usage_service.repository, "delete", fail)
    with pytest.raises(RuntimeError, match="synthetic repository failure"):
        outfit_usage_service.delete_usage(
            db,
            profile_id=profile_id,
            usage_id=usage_id,
        )

    assert len(rollback_calls) == 5


def test_usage_update_accepts_null_and_normalizes_aware_datetime():
    assert OutfitUsageUpdate(used_at=None).used_at is None

    updated = OutfitUsageUpdate(
        used_at="2026-03-14T12:00:00+03:00",
    )
    assert updated.used_at.utcoffset() == timedelta(0)

    with pytest.raises(ValidationError, match="fuso horário"):
        OutfitUsageUpdate(used_at="2026-03-14T12:00:00")
