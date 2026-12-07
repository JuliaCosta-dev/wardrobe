from datetime import datetime, timezone
from io import BytesIO
from uuid import UUID, uuid4

import numpy as np
import pytest
from PIL import Image
from sqlalchemy.exc import SQLAlchemyError

from app.deps import get_current_profile
from app.main import app
from app.models.color_analysis import ColorAnalysisResult
from app.models.profile import Profile
from app.models.user import User
from app.repositories import color_analysis_repository
from app.services import color_analysis_service
from app.services.color_analysis_service import (
    ColorAnalysisPersistenceError,
    InsufficientImageQualityError,
    InvalidImageError,
    _build_palette,
    _prepare_image,
    _rgb_to_lab,
    analyze_image,
)


def make_jpeg(
    color: tuple[int, int, int] = (180, 130, 100),
) -> bytes:
    """Gera uma fotografia sintética para testes."""

    image = Image.new("RGB", (400, 400), color)
    buffer = BytesIO()
    image.save(buffer, format="JPEG")

    return buffer.getvalue()


def make_landmarks() -> list[tuple[float, float]]:
    """
    Cria pontos faciais artificiais.

    As coordenadas são normalizadas entre 0 e 1,
    como no retorno do MediaPipe.
    """

    landmarks = [(0.5, 0.5)] * 478

    left_cheek = {
        50: (0.35, 0.55),
        101: (0.37, 0.54),
        118: (0.39, 0.55),
        117: (0.44, 0.55),
        123: (0.47, 0.58),
        147: (0.47, 0.63),
        213: (0.45, 0.68),
        192: (0.42, 0.70),
        214: (0.39, 0.69),
        210: (0.36, 0.66),
        211: (0.34, 0.61),
        32: (0.34, 0.57),
    }

    right_cheek = {
        280: (0.65, 0.55),
        330: (0.63, 0.54),
        347: (0.61, 0.55),
        346: (0.56, 0.55),
        352: (0.53, 0.58),
        376: (0.53, 0.63),
        433: (0.55, 0.68),
        416: (0.58, 0.70),
        434: (0.61, 0.69),
        430: (0.64, 0.66),
        431: (0.66, 0.61),
        262: (0.66, 0.57),
    }

    left_brow = {
        70: (0.35, 0.42),
        63: (0.38, 0.40),
        105: (0.42, 0.40),
        66: (0.45, 0.41),
        107: (0.47, 0.43),
    }

    right_brow = {
        300: (0.53, 0.43),
        293: (0.55, 0.41),
        334: (0.58, 0.40),
        296: (0.62, 0.40),
        336: (0.65, 0.42),
    }

    points = {
        **left_cheek,
        **right_cheek,
        **left_brow,
        **right_brow,
    }

    for index, coordinates in points.items():
        landmarks[index] = coordinates

    return landmarks


def test_prepare_image_accepts_valid_jpeg():
    image = _prepare_image(make_jpeg())

    assert image.mode == "RGB"
    assert image.size == (400, 400)


def test_prepare_image_rejects_empty_content():
    with pytest.raises(InvalidImageError):
        _prepare_image(b"")


def test_prepare_image_rejects_invalid_content():
    with pytest.raises(InvalidImageError):
        _prepare_image(b"not-an-image")


def test_prepare_image_rejects_oversized_input():
    image_bytes = b"x" * (color_analysis_service.MAX_IMAGE_BYTES + 1)

    with pytest.raises(InvalidImageError, match="8 MB"):
        _prepare_image(image_bytes)


@pytest.mark.parametrize(
    ("size", "image_format", "message"),
    [
        ((300, 300), "BMP", "Formato inválido"),
        ((255, 400), "JPEG", "pelo menos 256"),
        ((4000, 4000), "PNG", "resolução.*muito alta"),
    ],
)
def test_prepare_image_rejects_unsupported_or_excessive_dimensions(
    size,
    image_format,
    message,
):
    image = Image.new("RGB", size, (120, 100, 80))
    buffer = BytesIO()
    image.save(buffer, format=image_format)

    with pytest.raises(InvalidImageError, match=message):
        _prepare_image(buffer.getvalue())


def test_prepare_image_resizes_large_valid_photo():
    image = Image.new("RGB", (1800, 1800), (120, 100, 80))
    buffer = BytesIO()
    image.save(buffer, format="JPEG")

    prepared = _prepare_image(buffer.getvalue())

    assert prepared.size == (1600, 1600)


def test_region_pixels_rejects_invalid_or_too_small_regions():
    image = Image.new("RGB", (400, 400), (120, 100, 80))

    with pytest.raises(InsufficientImageQualityError, match="Região facial inválida"):
        color_analysis_service._region_pixels(image, [], [])

    with pytest.raises(InsufficientImageQualityError, match="pontos faciais insuficientes"):
        color_analysis_service._region_pixels(image, [(0.5, 0.5)], [1])

    with pytest.raises(InsufficientImageQualityError, match="amostras suficientes"):
        color_analysis_service._region_pixels(
            image,
            [(0.5, 0.5)] * 4,
            [0, 1, 2, 3],
        )


def test_rgb_to_lab_returns_three_channels():
    samples = np.array(
        [
            [255, 0, 0],
            [0, 255, 0],
            [0, 0, 255],
        ],
        dtype=np.uint8,
    )

    result = _rgb_to_lab(samples)

    assert result.shape == (3, 3)
    assert np.isfinite(result).all()


@pytest.mark.parametrize(
    ("skin_lab", "expected"),
    [
        ([50, 0, 5], "warm"),
        ([50, 0, -5], "cool"),
        ([50, 0, 4.9], "neutral"),
    ],
)
def test_undertone_estimate_respects_lab_boundaries(skin_lab, expected):
    assert color_analysis_service._estimate_undertone(np.array(skin_lab)) == expected


@pytest.mark.parametrize(
    ("sample_count", "difference", "expected"),
    [
        (29, 0, "undetermined"),
        (30, 24.9, "low"),
        (30, 25, "medium"),
        (30, 44.9, "medium"),
        (30, 45, "high"),
    ],
)
def test_contrast_estimate_respects_sample_and_lightness_boundaries(
    monkeypatch,
    sample_count,
    difference,
    expected,
):
    monkeypatch.setattr(
        color_analysis_service,
        "_median_lab",
        lambda samples: np.array([50 - difference, 0, 0]),
    )

    result = color_analysis_service._estimate_contrast(
        np.array([50, 0, 0]),
        np.zeros((sample_count, 3), dtype=np.uint8),
    )

    assert result == expected


@pytest.mark.parametrize(
    ("undertone", "expected"),
    [
        ("warm", "#E57B5A"),
        ("cool", "#783B59"),
        ("neutral", "#76516D"),
        ("undetermined", "#C76D4A"),
    ],
)
def test_palette_has_expected_accent(
    undertone: str,
    expected: str,
):
    palette = _build_palette(undertone)

    assert palette["accents"][0]["hex"] == expected


def test_palette_contains_only_valid_hex_colors():
    palette = _build_palette("neutral")

    for group in palette.values():
        for color in group:
            assert len(color["hex"]) == 7
            assert color["hex"].startswith("#")


def test_analyze_image_returns_a_bounded_estimate(monkeypatch):
    monkeypatch.setattr(
        "app.services.color_analysis_service.face_landmark_service.detect",
        lambda image: make_landmarks(),
    )

    result = analyze_image(make_jpeg())

    assert result.undertone_estimate in {
        "warm",
        "cool",
        "neutral",
        "undetermined",
    }

    assert result.contrast_estimate in {
        "low",
        "medium",
        "high",
        "undetermined",
    }

    assert 0 <= result.confidence <= 1

    assert set(result.palette) == {
        "neutrals",
        "highlights",
        "accents",
    }


def test_analyze_image_rejects_photo_without_face(monkeypatch):
    from app.services.face_landmark_service import FaceNotFoundError

    def no_face(image):
        raise FaceNotFoundError("Nenhum rosto encontrado.")

    monkeypatch.setattr(
        "app.services.color_analysis_service.face_landmark_service.detect",
        no_face,
    )

    with pytest.raises(FaceNotFoundError):
        analyze_image(make_jpeg())


def test_analyze_image_continues_when_brow_regions_are_unavailable(monkeypatch):
    landmarks = make_landmarks()
    for index in (70, 63, 105, 66, 107, 300, 293, 334, 296, 336):
        landmarks[index] = (0.5, 0.5)

    monkeypatch.setattr(
        "app.services.color_analysis_service.face_landmark_service.detect",
        lambda image: landmarks,
    )

    result = analyze_image(make_jpeg())

    assert result.undertone_estimate in {"warm", "cool", "neutral"}
    assert result.contrast_estimate == "undetermined"


def test_create_analysis_requires_consent(client):
    profile = Profile(
        id=uuid4(),
        user_id=uuid4(),
        display_name="Perfil de teste",
        timezone="America/Sao_Paulo",
        preferences={},
    )

    app.dependency_overrides[get_current_profile] = lambda: profile

    try:
        response = client.post(
            "/api/v1/color-analysis",
            files={
                "image": (
                    "portrait.jpg",
                    make_jpeg(),
                    "image/jpeg",
                )
            },
            data={"consent": "false"},
        )

        assert response.status_code == 400
        assert "consentimento" in response.json()["detail"].lower()

    finally:
        app.dependency_overrides.pop(
            get_current_profile,
            None,
        )


def test_color_analysis_route_returns_persisted_result(
    client,
    monkeypatch,
):
    profile = Profile(
        id=uuid4(),
        user_id=uuid4(),
        display_name="Perfil de teste",
        timezone="America/Sao_Paulo",
        preferences={},
    )

    app.dependency_overrides[get_current_profile] = lambda: profile

    def fake_create_analysis(
        db,
        *,
        profile_id,
        image_bytes,
        consented_at,
    ):
        assert profile_id == profile.id
        assert image_bytes
        assert consented_at is not None

        return ColorAnalysisResult(
            id=uuid4(),
            profile_id=profile.id,
            palette=_build_palette("neutral"),
            undertone_estimate="neutral",
            contrast_estimate="medium",
            confidence=0.45,
            model_version="test-model-v1",
            consented_at=consented_at,
            created_at=datetime.now(timezone.utc),
        )

    monkeypatch.setattr(
        color_analysis_service,
        "create_analysis",
        fake_create_analysis,
    )

    try:
        response = client.post(
            "/api/v1/color-analysis",
            files={
                "image": (
                    "portrait.jpg",
                    make_jpeg(),
                    "image/jpeg",
                )
            },
            data={"consent": "true"},
        )

        assert response.status_code == 201

        body = response.json()

        assert body["undertone_estimate"] == "neutral"
        assert body["contrast_estimate"] == "medium"
        assert body["is_estimate"] is True
        assert body["palette"]["neutrals"]
        assert body["limitations"]

    finally:
        app.dependency_overrides.pop(
            get_current_profile,
            None,
        )


def test_analysis_history_is_not_accessible_without_authentication(client):
    response = client.get("/api/v1/color-analysis")

    assert response.status_code == 401


def register_color_user(client, email: str) -> tuple[dict[str, str], str]:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "display_name": "Color Analysis User",
        },
    )
    assert response.status_code == 201
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}

    profile = client.get("/api/v1/profile/me", headers=headers)
    assert profile.status_code == 200
    return headers, UUID(profile.json()["id"])


def test_color_analysis_history_endpoints_enforce_profile_isolation(
    client,
    db_session,
):
    owner_headers, owner_profile_id = register_color_user(
        client,
        f"color-owner-{uuid4()}@example.com",
    )
    other_headers, other_profile_id = register_color_user(
        client,
        f"color-other-{uuid4()}@example.com",
    )
    created_at = datetime.now(timezone.utc)

    owner_result = ColorAnalysisResult(
        profile_id=owner_profile_id,
        palette=_build_palette("neutral"),
        undertone_estimate="neutral",
        contrast_estimate="medium",
        confidence=0.45,
        model_version="test-model-v1",
        consented_at=created_at,
    )
    other_result = ColorAnalysisResult(
        profile_id=other_profile_id,
        palette=_build_palette("warm"),
        undertone_estimate="warm",
        contrast_estimate="low",
        confidence=0.5,
        model_version="test-model-v1",
        consented_at=created_at,
    )
    color_analysis_repository.create(db_session, owner_result)
    color_analysis_repository.create(db_session, other_result)
    db_session.commit()
    db_session.refresh(owner_result)
    db_session.refresh(other_result)

    latest = client.get("/api/v1/color-analysis/latest", headers=owner_headers)
    assert latest.status_code == 200
    assert latest.json()["id"] == str(owner_result.id)

    history = client.get(
        "/api/v1/color-analysis",
        headers=owner_headers,
        params={"skip": 0, "limit": 1},
    )
    assert history.status_code == 200
    assert history.json()["total"] == 1
    assert history.json()["items"][0]["id"] == str(owner_result.id)

    foreign_delete = client.delete(
        f"/api/v1/color-analysis/{other_result.id}",
        headers=owner_headers,
    )
    assert foreign_delete.status_code == 404

    deleted = client.delete(
        f"/api/v1/color-analysis/{owner_result.id}",
        headers=owner_headers,
    )
    assert deleted.status_code == 204

    latest_after_delete = client.get(
        "/api/v1/color-analysis/latest",
        headers=owner_headers,
    )
    assert latest_after_delete.status_code == 404


def test_color_analysis_route_maps_processing_failures(client, monkeypatch):
    headers, _ = register_color_user(
        client,
        f"color-error-{uuid4()}@example.com",
    )

    response = client.post(
        "/api/v1/color-analysis",
        headers=headers,
        files={"image": ("portrait.jpg", b"invalid-image", "image/jpeg")},
        data={"consent": "true"},
    )
    assert response.status_code == 422

    def unavailable(*args, **kwargs):
        raise color_analysis_service.ColorAnalysisPersistenceError("synthetic persistence error")

    monkeypatch.setattr(color_analysis_service, "create_analysis", unavailable)
    response = client.post(
        "/api/v1/color-analysis",
        headers=headers,
        files={"image": ("portrait.jpg", make_jpeg(), "image/jpeg")},
        data={"consent": "true"},
    )
    assert response.status_code == 500


def create_database_profile(db_session) -> Profile:
    user = User(
        email=f"{uuid4()}@example.com",
        password_hash="synthetic-test-hash",
    )
    db_session.add(user)
    db_session.flush()
    profile = Profile(
        user_id=user.id,
        display_name="Persisted Analysis Profile",
        preferences={},
    )
    db_session.add(profile)
    db_session.flush()
    return profile


def test_color_analysis_service_persists_lists_and_deletes_result(
    db_session,
    monkeypatch,
):
    profile = create_database_profile(db_session)
    image_analysis = color_analysis_service.ImageAnalysis(
        palette=_build_palette("neutral"),
        undertone_estimate="neutral",
        contrast_estimate="medium",
        confidence=0.5,
    )
    monkeypatch.setattr(
        color_analysis_service,
        "analyze_image",
        lambda image_bytes: image_analysis,
    )
    consented_at = datetime.now(timezone.utc)

    created = color_analysis_service.create_analysis(
        db_session,
        profile_id=profile.id,
        image_bytes=make_jpeg(),
        consented_at=consented_at,
    )
    assert created.profile_id == profile.id
    assert color_analysis_service.get_latest(db_session, profile_id=profile.id).id == created.id
    history, total = color_analysis_service.list_history(
        db_session,
        profile_id=profile.id,
        skip=0,
        limit=10,
    )
    assert total == 1
    assert [item.id for item in history] == [created.id]

    assert (
        color_analysis_service.delete_analysis(
            db_session,
            profile_id=profile.id,
            analysis_id=uuid4(),
        )
        is False
    )
    assert (
        color_analysis_service.delete_analysis(
            db_session,
            profile_id=profile.id,
            analysis_id=created.id,
        )
        is True
    )


def test_color_analysis_service_translates_creation_and_delete_failures(
    db_session,
    monkeypatch,
):
    profile = create_database_profile(db_session)
    image_analysis = color_analysis_service.ImageAnalysis(
        palette=_build_palette("neutral"),
        undertone_estimate="neutral",
        contrast_estimate="medium",
        confidence=0.5,
    )
    monkeypatch.setattr(
        color_analysis_service,
        "analyze_image",
        lambda image_bytes: image_analysis,
    )

    def fail_create(*args, **kwargs):
        raise SQLAlchemyError("synthetic create failure")

    monkeypatch.setattr(color_analysis_repository, "create", fail_create)

    with pytest.raises(ColorAnalysisPersistenceError, match="salvar"):
        color_analysis_service.create_analysis(
            db_session,
            profile_id=profile.id,
            image_bytes=make_jpeg(),
            consented_at=datetime.now(timezone.utc),
        )

    monkeypatch.undo()
    profile = create_database_profile(db_session)
    existing = ColorAnalysisResult(
        profile_id=profile.id,
        palette=_build_palette("neutral"),
        undertone_estimate="neutral",
        contrast_estimate="medium",
        confidence=0.5,
        model_version="test-model",
        consented_at=datetime.now(timezone.utc),
    )
    color_analysis_repository.create(db_session, existing)
    db_session.commit()

    def fail_delete(*args, **kwargs):
        raise SQLAlchemyError("synthetic delete failure")

    monkeypatch.setattr(color_analysis_repository, "delete", fail_delete)

    with pytest.raises(ColorAnalysisPersistenceError, match="excluir"):
        color_analysis_service.delete_analysis(
            db_session,
            profile_id=profile.id,
            analysis_id=existing.id,
        )
