from types import SimpleNamespace

import numpy as np
import pytest

from app.services import face_landmark_service as face_module
from app.services.face_landmark_service import (
    FaceLandmarkService,
    FaceModelUnavailableError,
    FaceNotFoundError,
)


@pytest.mark.parametrize(
    ("image", "message"),
    [
        (np.zeros((20, 20), dtype=np.uint8), "formato RGB"),
        (np.zeros((20, 20, 4), dtype=np.uint8), "formato RGB"),
        (np.zeros((20, 20, 3), dtype=np.float32), "uint8"),
    ],
)
def test_detect_rejects_invalid_image_shape_or_dtype(image, message):
    with pytest.raises(ValueError, match=message):
        FaceLandmarkService().detect(image)


def test_detect_reports_missing_local_model(monkeypatch):
    monkeypatch.setattr(
        face_module,
        "MODEL_PATH",
        face_module.Path("missing-face-model.task"),
    )

    with pytest.raises(FaceModelUnavailableError, match="não encontrado"):
        FaceLandmarkService().detect(np.zeros((20, 20, 3), dtype=np.uint8))


def test_detect_converts_landmarks_and_reuses_initialized_model(monkeypatch):
    created_options = []
    received_images = []

    class FakeLandmarker:
        def detect(self, image):
            received_images.append(image)
            return SimpleNamespace(
                face_landmarks=[
                    [
                        SimpleNamespace(x=0.25, y=0.75),
                        SimpleNamespace(x=0.5, y=0.5),
                    ]
                ]
            )

    landmarker = FakeLandmarker()
    monkeypatch.setattr(
        face_module,
        "MODEL_PATH",
        SimpleNamespace(is_file=lambda: True),
    )
    monkeypatch.setattr(
        face_module.vision,
        "FaceLandmarker",
        SimpleNamespace(
            create_from_options=lambda options: created_options.append(options) or landmarker,
        ),
    )

    service = FaceLandmarkService()
    image = np.zeros((20, 20, 3), dtype=np.uint8)[:, ::2, :]

    assert service.detect(image) == [(0.25, 0.75), (0.5, 0.5)]
    assert service.detect(image) == [(0.25, 0.75), (0.5, 0.5)]
    assert len(created_options) == 1
    assert len(received_images) == 2


def test_detect_reports_when_no_face_is_found(monkeypatch):
    class EmptyLandmarker:
        @staticmethod
        def detect(image):
            return SimpleNamespace(face_landmarks=[])

    service = FaceLandmarkService()
    monkeypatch.setattr(service, "_get_landmarker", lambda: EmptyLandmarker())

    with pytest.raises(FaceNotFoundError, match="localizar um rosto"):
        service.detect(np.zeros((20, 20, 3), dtype=np.uint8))
