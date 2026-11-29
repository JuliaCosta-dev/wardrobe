from pathlib import Path
from threading import RLock

import mediapipe as mp
import numpy as np
from mediapipe.tasks import python
from mediapipe.tasks.python import vision

BACKEND_DIR = Path(__file__).resolve().parents[2]
MODEL_PATH = BACKEND_DIR / "assets" / "face_landmarker.task"


class FaceNotFoundError(Exception):
    """Nenhum rosto adequado foi encontrado na fotografia."""


class FaceModelUnavailableError(Exception):
    """O arquivo do modelo local não está disponível."""


class FaceLandmarkService:
    """
    Gerencia a detecção de pontos faciais com MediaPipe.

    Não realiza identificação ou reconhecimento facial.
    """

    def __init__(self) -> None:
        self._landmarker: vision.FaceLandmarker | None = None
        self._lock = RLock()

    def _get_landmarker(self) -> vision.FaceLandmarker:
        """Inicializa o modelo uma única vez por processo."""

        with self._lock:
            if self._landmarker is not None:
                return self._landmarker

            if not MODEL_PATH.is_file():
                raise FaceModelUnavailableError("Modelo de análise facial não encontrado.")

            options = vision.FaceLandmarkerOptions(
                base_options=python.BaseOptions(
                    model_asset_path=str(MODEL_PATH),
                ),
                running_mode=vision.RunningMode.IMAGE,
                num_faces=1,
                min_face_detection_confidence=0.6,
                min_face_presence_confidence=0.6,
                min_tracking_confidence=0.6,
            )

            self._landmarker = vision.FaceLandmarker.create_from_options(options)

            return self._landmarker

    def detect(
        self,
        image_rgb: np.ndarray,
    ) -> list[tuple[float, float]]:
        """Retorna coordenadas normalizadas dos pontos faciais."""

        if image_rgb.ndim != 3 or image_rgb.shape[2] != 3:
            raise ValueError("A imagem precisa estar no formato RGB.")

        if image_rgb.dtype != np.uint8:
            raise ValueError("A imagem precisa utilizar pixels uint8.")

        with self._lock:
            landmarker = self._get_landmarker()

            mp_image = mp.Image(
                image_format=mp.ImageFormat.SRGB,
                data=np.ascontiguousarray(image_rgb),
            )

            result = landmarker.detect(mp_image)

        if not result.face_landmarks:
            raise FaceNotFoundError(
                "Não foi possível localizar um rosto. Envie uma foto frontal, com o rosto visível."
            )

        return [(float(point.x), float(point.y)) for point in result.face_landmarks[0]]


face_landmark_service = FaceLandmarkService()
