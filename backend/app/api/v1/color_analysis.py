from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_profile
from app.models.profile import Profile
from app.schemas.color_analysis import (
    ColorAnalysisList,
    ColorAnalysisRead,
)
from app.services import color_analysis_service
from app.services.color_analysis_service import (
    ColorAnalysisPersistenceError,
    InsufficientImageQualityError,
    InvalidImageError,
)
from app.services.face_landmark_service import (
    FaceModelUnavailableError,
    FaceNotFoundError,
)

router = APIRouter(
    prefix="/color-analysis",
    tags=["Color analysis"],
)


DatabaseSession = Annotated[Session, Depends(get_db)]
AuthenticatedProfile = Annotated[
    Profile,
    Depends(get_current_profile),
]


@router.post(
    "",
    response_model=ColorAnalysisRead,
    status_code=status.HTTP_201_CREATED,
)
def create_color_analysis(
    db: DatabaseSession,
    profile: AuthenticatedProfile,
    image: Annotated[
        UploadFile,
        File(description="Fotografia frontal para análise cromática."),
    ],
    consent: Annotated[
        bool,
        Form(description="Confirmação do consentimento para esta análise."),
    ],
) -> ColorAnalysisRead:
    """
    Analisa uma fotografia enviada voluntariamente.

    A imagem é lida em memória e não é armazenada no banco
    ou no sistema de arquivos.
    """

    if not consent:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="O consentimento é obrigatório para realizar a análise.",
        )

    try:
        image_bytes = image.file.read(8 * 1024 * 1024 + 1)

    finally:
        image.file.close()

    try:
        result = color_analysis_service.create_analysis(
            db,
            profile_id=profile.id,
            image_bytes=image_bytes,
            consented_at=datetime.now(timezone.utc),
        )

    except InvalidImageError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from None

    except InsufficientImageQualityError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from None

    except FaceNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from None

    except FaceModelUnavailableError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="O modelo local de análise facial não está disponível.",
        ) from None

    except ColorAnalysisPersistenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from None

    return ColorAnalysisRead(
        id=result.id,
        palette=result.palette,
        undertone_estimate=result.undertone_estimate,
        contrast_estimate=result.contrast_estimate,
        confidence=result.confidence,
        model_version=result.model_version,
        consented_at=result.consented_at,
        created_at=result.created_at,
        limitations=color_analysis_service.LIMITATIONS,
    )


@router.get(
    "/latest",
    response_model=ColorAnalysisRead,
)
def read_latest_color_analysis(
    db: DatabaseSession,
    profile: AuthenticatedProfile,
) -> ColorAnalysisRead:
    """Retorna a análise mais recente do perfil autenticado."""

    result = color_analysis_service.get_latest(
        db,
        profile_id=profile.id,
    )

    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nenhuma análise de cores foi encontrada.",
        )

    return ColorAnalysisRead(
        id=result.id,
        palette=result.palette,
        undertone_estimate=result.undertone_estimate,
        contrast_estimate=result.contrast_estimate,
        confidence=result.confidence,
        model_version=result.model_version,
        consented_at=result.consented_at,
        created_at=result.created_at,
        limitations=color_analysis_service.LIMITATIONS,
    )


@router.get(
    "",
    response_model=ColorAnalysisList,
)
def list_color_analysis_history(
    db: DatabaseSession,
    profile: AuthenticatedProfile,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> ColorAnalysisList:
    """Lista o histórico de análises do perfil autenticado."""

    items, total = color_analysis_service.list_history(
        db,
        profile_id=profile.id,
        skip=skip,
        limit=limit,
    )

    return ColorAnalysisList(
        items=[
            ColorAnalysisRead(
                id=item.id,
                palette=item.palette,
                undertone_estimate=item.undertone_estimate,
                contrast_estimate=item.contrast_estimate,
                confidence=item.confidence,
                model_version=item.model_version,
                consented_at=item.consented_at,
                created_at=item.created_at,
                limitations=color_analysis_service.LIMITATIONS,
            )
            for item in items
        ],
        total=total,
        skip=skip,
        limit=limit,
    )


@router.delete(
    "/{analysis_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_color_analysis(
    analysis_id: UUID,
    db: DatabaseSession,
    profile: AuthenticatedProfile,
) -> Response:
    """Permite excluir um resultado pertencente ao próprio perfil."""

    deleted = color_analysis_service.delete_analysis(
        db,
        profile_id=profile.id,
        analysis_id=analysis_id,
    )

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Análise não encontrada.",
        )

    return Response(status_code=status.HTTP_204_NO_CONTENT)
