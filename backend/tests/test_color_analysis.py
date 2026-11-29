
from datetime import datetime, timezone
from io import BytesIO
from uuid import uuid4

import numpy as np
import pytest
from PIL import Image

from app.deps import get_current_profile
from app.main import app
from app.models.color_analysis import ColorAnalysisResult
from app.models.profile import Profile
from app.services import color_analysis_service
from app.services.color_analysis_service import (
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
