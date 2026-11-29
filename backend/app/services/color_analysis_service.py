from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO

import numpy as np
from PIL import Image, ImageDraw, ImageOps, UnidentifiedImageError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.color_analysis import ColorAnalysisResult
from app.repositories import color_analysis_repository
from app.services.face_landmark_service import (
    face_landmark_service,
)

MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_IMAGE_PIXELS = 12_000_000
MAX_IMAGE_SIDE = 1600

MODEL_VERSION = "mediapipe-1.2.3-color-heuristic-v1"

LIMITATIONS = [
    "O resultado é uma estimativa, não uma análise profissional definitiva.",
    "Iluminação, filtros, maquiagem e balanço de branco podem alterar as cores.",
    "A fotografia não é armazenada após o processamento.",
    "A confiança indica consistência técnica da amostra, não probabilidade estatística de acerto.",
    "As cores sugeridas devem ser experimentadas em iluminação natural.",
]


class InvalidImageError(Exception):
    """A imagem enviada não atende aos requisitos de processamento."""


class InsufficientImageQualityError(Exception):
    """A fotografia não possui qualidade suficiente para a análise."""


class ColorAnalysisPersistenceError(Exception):
    """Falha ao persistir o resultado da análise."""


@dataclass(frozen=True)
class ImageAnalysis:
    """Resultado interno do processamento da fotografia."""

    palette: dict
    undertone_estimate: str
    contrast_estimate: str
    confidence: float


def _prepare_image(image_bytes: bytes) -> Image.Image:
    """
    Valida e normaliza a imagem.

    O conteúdo é lido em memória. Nenhum arquivo temporário
    é criado no disco.
    """

    if not image_bytes:
        raise InvalidImageError("A imagem enviada está vazia.")

    if len(image_bytes) > MAX_IMAGE_BYTES:
        raise InvalidImageError("A imagem ultrapassa o limite de 8 MB.")

    try:
        with Image.open(BytesIO(image_bytes)) as source:
            if source.format not in {"JPEG", "PNG", "WEBP"}:
                raise InvalidImageError("Formato inválido. Envie JPEG, PNG ou WEBP.")

            if getattr(source, "is_animated", False):
                raise InvalidImageError("Imagens animadas não são aceitas.")

            width, height = source.size

            if width < 256 or height < 256:
                raise InvalidImageError(
                    "A imagem precisa ter pelo menos 256 pixels em cada dimensão."
                )

            if width * height > MAX_IMAGE_PIXELS:
                raise InvalidImageError("A resolução da imagem é muito alta.")

            source.load()
            image = ImageOps.exif_transpose(source).convert("RGB")

    except InvalidImageError:
        raise
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        raise InvalidImageError("Não foi possível ler a imagem enviada.") from None

    # Reduz imagens muito grandes para limitar o processamento.
    image.thumbnail(
        (MAX_IMAGE_SIDE, MAX_IMAGE_SIDE),
        Image.Resampling.LANCZOS,
    )

    return image


def _region_pixels(
    image: Image.Image,
    landmarks: list[tuple[float, float]],
    landmark_indexes: list[int],
    *,
    min_pixels: int = 80,
) -> np.ndarray:
    """Extrai pixels de uma região delimitada por pontos faciais."""

    if not landmark_indexes:
        raise InsufficientImageQualityError("Região facial inválida.")

    if max(landmark_indexes) >= len(landmarks):
        raise InsufficientImageQualityError("O modelo retornou pontos faciais insuficientes.")

    width, height = image.size

    polygon = [
        (
            int(landmarks[index][0] * width),
            int(landmarks[index][1] * height),
        )
        for index in landmark_indexes
    ]

    mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(mask).polygon(polygon, fill=255)

    pixels = np.asarray(image, dtype=np.uint8)
    selected = np.asarray(mask, dtype=np.uint8) > 0
    samples = pixels[selected]

    if len(samples) < min_pixels:
        raise InsufficientImageQualityError(
            "Não foi possível extrair amostras suficientes da região facial."
        )

    return samples


def _rgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """
    Converte valores sRGB para CIELAB usando o branco D65.

    A conversão é feita matematicamente para evitar depender
    de bibliotecas adicionais de processamento de imagem.
    """

    values = np.asarray(rgb, dtype=np.float64) / 255.0

    linear = np.where(
        values <= 0.04045,
        values / 12.92,
        ((values + 0.055) / 1.055) ** 2.4,
    )

    matrix = np.array(
        [
            [0.4124564, 0.3575761, 0.1804375],
            [0.2126729, 0.7151522, 0.0721750],
            [0.0193339, 0.1191920, 0.9503041],
        ],
        dtype=np.float64,
    )

    xyz = linear @ matrix.T

    white = np.array(
        [0.95047, 1.00000, 1.08883],
        dtype=np.float64,
    )

    normalized = xyz / white

    delta = 6 / 29

    transformed = np.where(
        normalized > delta**3,
        np.cbrt(normalized),
        normalized / (3 * delta**2) + 4 / 29,
    )

    lightness = 116 * transformed[:, 1] - 16
    a_axis = 500 * (transformed[:, 0] - transformed[:, 1])
    b_axis = 200 * (transformed[:, 1] - transformed[:, 2])

    return np.column_stack((lightness, a_axis, b_axis))


def _median_lab(samples: np.ndarray) -> np.ndarray:
    """Calcula a mediana CIELAB de uma região."""

    return np.median(_rgb_to_lab(samples), axis=0)


def _estimate_undertone(
    skin_lab: np.ndarray,
) -> str:
    """
    Estima a direção cromática da pele.

    A diferença entre os eixos a* e b* é utilizada apenas
    como heurística. Ela não substitui avaliação profissional.
    """

    a_axis = float(skin_lab[1])
    b_axis = float(skin_lab[2])

    index = b_axis - a_axis

    if index >= 5:
        return "warm"

    if index <= -5:
        return "cool"

    return "neutral"


def _estimate_contrast(
    skin_lab: np.ndarray,
    brow_samples: np.ndarray,
) -> str:
    """
    Estima contraste pela diferença de luminosidade entre
    pele e sobrancelhas.

    Se não houver amostra confiável das sobrancelhas,
    a função não inventa uma classificação.
    """

    if len(brow_samples) < 30:
        return "undetermined"

    brow_lab = _median_lab(brow_samples)
    difference = abs(float(skin_lab[0] - brow_lab[0]))

    if difference < 25:
        return "low"

    if difference < 45:
        return "medium"

    return "high"


def _build_palette(undertone: str) -> dict:
    """Monta grupos de cores para o subtom estimado."""

    palettes = {
        "warm": {
            "neutrals": [
                {"name": "Marfim", "hex": "#F3E5C8"},
                {"name": "Camel", "hex": "#C19A6B"},
                {"name": "Marrom quente", "hex": "#795548"},
            ],
            "highlights": [
                {"name": "Terracota", "hex": "#C76D4A"},
                {"name": "Mostarda", "hex": "#D6A62E"},
                {"name": "Verde oliva", "hex": "#78833B"},
            ],
            "accents": [
                {"name": "Coral", "hex": "#E57B5A"},
                {"name": "Telha", "hex": "#A94F35"},
                {"name": "Verde musgo", "hex": "#536B42"},
            ],
        },
        "cool": {
            "neutrals": [
                {"name": "Branco suave", "hex": "#E9EDF2"},
                {"name": "Cinza azulado", "hex": "#8996A8"},
                {"name": "Marinho", "hex": "#263B59"},
            ],
            "highlights": [
                {"name": "Azul petróleo", "hex": "#2F7185"},
                {"name": "Lavanda", "hex": "#A99ACB"},
                {"name": "Rosa frio", "hex": "#C77D9A"},
            ],
            "accents": [
                {"name": "Vinho", "hex": "#783B59"},
                {"name": "Azul safira", "hex": "#315B9A"},
                {"name": "Framboesa", "hex": "#B64C75"},
            ],
        },
        "neutral": {
            "neutrals": [
                {"name": "Off-white", "hex": "#EAE3D8"},
                {"name": "Taupe", "hex": "#A49383"},
                {"name": "Cinza médio", "hex": "#858585"},
            ],
            "highlights": [
                {"name": "Verde sálvia", "hex": "#91A68A"},
                {"name": "Azul acinzentado", "hex": "#718DA5"},
                {"name": "Rosa queimado", "hex": "#BC858B"},
            ],
            "accents": [
                {"name": "Ameixa", "hex": "#76516D"},
                {"name": "Petróleo", "hex": "#376D70"},
                {"name": "Canela", "hex": "#B77955"},
            ],
        },
        "undetermined": {
            "neutrals": [
                {"name": "Off-white", "hex": "#EAE3D8"},
                {"name": "Cinza médio", "hex": "#858585"},
                {"name": "Marinho", "hex": "#263B59"},
            ],
            "highlights": [
                {"name": "Azul acinzentado", "hex": "#718DA5"},
                {"name": "Verde sálvia", "hex": "#91A68A"},
                {"name": "Rosa queimado", "hex": "#BC858B"},
            ],
            "accents": [
                {"name": "Terracota", "hex": "#C76D4A"},
                {"name": "Ameixa", "hex": "#76516D"},
                {"name": "Verde musgo", "hex": "#536B42"},
            ],
        },
    }

    return palettes[undertone]


def analyze_image(image_bytes: bytes) -> ImageAnalysis:
    """
    Executa a análise cromática sem persistir a fotografia.

    A imagem permanece apenas em memória durante esta função.
    """

    image = _prepare_image(image_bytes)
    image_rgb = np.asarray(image, dtype=np.uint8)

    landmarks = face_landmark_service.detect(image_rgb)

    # Regiões aproximadas das bochechas no modelo Face Landmarker.
    # Ambas são obrigatórias para estimar o subtom.
    # Se alguma não puder ser identificada, a análise será interrompida.
    left_cheek = _region_pixels(
        image,
        landmarks,
        [50, 101, 118, 117, 123, 147, 213, 192, 214, 210, 211, 32],
    )

    right_cheek = _region_pixels(
        image,
        landmarks,
        [280, 330, 347, 346, 352, 376, 433, 416, 434, 430, 431, 262],
    )

    # As sobrancelhas são utilizadas somente para estimar contraste.
    # Se não houver amostras suficientes, a análise continua sem
    # classificar o contraste.
    try:
        left_brow = _region_pixels(
            image,
            landmarks,
            [70, 63, 105, 66, 107],
            min_pixels=30,
        )

        right_brow = _region_pixels(
            image,
            landmarks,
            [300, 293, 334, 296, 336],
            min_pixels=30,
        )

        brow_samples = np.concatenate(
            [left_brow, right_brow],
            axis=0,
        )

    except InsufficientImageQualityError:
        # Formato esperado: quantidade de amostras x 3 canais RGB.
        # Um array vazio faz _estimate_contrast retornar undetermined.
        brow_samples = np.empty(
            (0, 3),
            dtype=np.uint8,
        )

    # Combina as amostras das duas bochechas para estimar o subtom.
    skin_samples = np.concatenate(
        [left_cheek, right_cheek],
        axis=0,
    )

    skin_lab = _median_lab(skin_samples)

    # Analisa separadamente as bochechas para verificar diferenças
    # causadas por iluminação desigual ou sombras.
    left_lab = _median_lab(left_cheek)
    right_lab = _median_lab(right_cheek)

    cheek_difference = float(np.linalg.norm(left_lab - right_lab))

    # O subtom continua sendo estimado mesmo quando as sobrancelhas
    # não puderem ser analisadas.
    undertone = _estimate_undertone(skin_lab)

    # Sem amostras suficientes, o contraste será undetermined.
    contrast = _estimate_contrast(
        skin_lab,
        brow_samples,
    )

    # A diferença entre as bochechas reduz a confiança quando
    # há iluminação desigual ou sombras fortes.
    consistency = max(
        0.0,
        1.0 - min(cheek_difference / 30.0, 1.0),
    )

    # O valor é limitado: uma selfie comum não permite
    # afirmar uma confiança alta sem calibração de cor.
    confidence = round(
        min(0.58, 0.35 + consistency * 0.20),
        2,
    )

    if cheek_difference > 22:
        confidence = min(confidence, 0.30)

    if undertone == "undetermined":
        confidence = min(confidence, 0.25)

    return ImageAnalysis(
        palette=_build_palette(undertone),
        undertone_estimate=undertone,
        contrast_estimate=contrast,
        confidence=confidence,
    )


def create_analysis(
    db: Session,
    *,
    profile_id,
    image_bytes: bytes,
    consented_at,
) -> ColorAnalysisResult:
    """
    Coordena o processamento e a persistência do resultado.

    A fotografia não é enviada ao repositório nem ao banco.
    """

    analysis = analyze_image(image_bytes)

    result = ColorAnalysisResult(
        profile_id=profile_id,
        palette=analysis.palette,
        undertone_estimate=analysis.undertone_estimate,
        contrast_estimate=analysis.contrast_estimate,
        confidence=analysis.confidence,
        model_version=MODEL_VERSION,
        consented_at=consented_at,
    )

    try:
        color_analysis_repository.create(db, result)
        db.commit()
        db.refresh(result)

    except SQLAlchemyError:
        db.rollback()
        raise ColorAnalysisPersistenceError(
            "Não foi possível salvar o resultado da análise."
        ) from None

    return result


def get_latest(
    db: Session,
    *,
    profile_id,
) -> ColorAnalysisResult | None:
    return color_analysis_repository.get_latest(
        db,
        profile_id,
    )


def list_history(
    db: Session,
    *,
    profile_id,
    skip: int,
    limit: int,
) -> tuple[list[ColorAnalysisResult], int]:
    return color_analysis_repository.list_by_profile(
        db,
        profile_id,
        skip=skip,
        limit=limit,
    )


def delete_analysis(
    db: Session,
    *,
    profile_id,
    analysis_id,
) -> bool:
    result = color_analysis_repository.get_by_id(
        db,
        profile_id=profile_id,
        analysis_id=analysis_id,
    )

    if result is None:
        return False

    try:
        color_analysis_repository.delete(db, result)
        db.commit()

    except SQLAlchemyError:
        db.rollback()
        raise ColorAnalysisPersistenceError("Não foi possível excluir a análise.") from None

    return True
