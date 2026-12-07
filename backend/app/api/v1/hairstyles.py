from typing import Annotated
from urllib.parse import urlparse
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Response,
    status,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_profile
from app.models.hairstyle_tutorial import SavedHairstyleTutorial
from app.models.profile import Profile
from app.repositories import hairstyle_repository
from app.schemas.hairstyles import (
    HairstyleRecommendationRead,
    HairstyleTutorialFeedbackCreate,
    HairstyleTutorialFeedbackRead,
    HairstyleTutorialSearchRead,
    SavedHairstyleTutorialCreate,
    SavedHairstyleTutorialList,
    SavedHairstyleTutorialRead,
)
from app.services import (
    hairstyle_recommendation_service,
    hairstyle_tutorial_service,
)

router = APIRouter(
    prefix="/hairstyles",
    tags=["Hairstyles"],
)

DatabaseSession = Annotated[Session, Depends(get_db)]
AuthenticatedProfile = Annotated[
    Profile,
    Depends(get_current_profile),
]


def _validate_platform_url(
    platform: str,
    url: str,
) -> None:
    """Garante que a URL pertence à plataforma declarada."""

    parsed = urlparse(url)

    hostname = (parsed.hostname or "").lower()

    allowed_domains = {
        "youtube": {
            "youtube.com",
            "www.youtube.com",
            "m.youtube.com",
            "youtu.be",
            "www.youtu.be",
        },
        "instagram": {
            "instagram.com",
            "www.instagram.com",
        },
        "tiktok": {
            "tiktok.com",
            "www.tiktok.com",
            "m.tiktok.com",
        },
    }

    if (
        parsed.scheme != "https"
        or hostname not in allowed_domains.get(platform, set())
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A URL não corresponde à plataforma informada.",
        )


@router.get(
    "/outfits/{outfit_id}/recommendations",
    response_model=HairstyleRecommendationRead,
)
def get_recommendations(
    outfit_id: UUID,
    db: DatabaseSession,
    profile: AuthenticatedProfile,
    language: Annotated[
        str,
        Query(pattern="^(pt|en|es)$"),
    ] = "pt",
    duration: Annotated[
        str,
        Query(pattern="^(any|short|medium|long)$"),
    ] = "any",
    difficulty: Annotated[
        str,
        Query(pattern="^(any|beginner|intermediate|advanced)$"),
    ] = "any",
    step_by_step: bool = True,
) -> HairstyleRecommendationRead:
    """Gera sugestões de penteados para um look do perfil."""

    try:
        result = hairstyle_recommendation_service.get_hairstyle_recommendation(
            db,
            profile=profile,
            outfit_id=outfit_id,
            language=language,
            duration=duration,
            difficulty=difficulty,
            step_by_step=step_by_step,
        )

    except hairstyle_recommendation_service.HairstyleOutfitNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Look não encontrado.",
        ) from None

    except hairstyle_tutorial_service.HairstyleTutorialSearchError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Não foi possível pesquisar os tutoriais.",
        ) from None

    return HairstyleRecommendationRead.model_validate(result)


@router.get(
    "/tutorials/search",
    response_model=HairstyleTutorialSearchRead,
)
def search_tutorials(
    db: DatabaseSession,
    profile: AuthenticatedProfile,
    q: Annotated[str, Query(min_length=1, max_length=300)],
    language: Annotated[
        str,
        Query(pattern="^(pt|en|es)$"),
    ] = "pt",
    duration: Annotated[
        str,
        Query(pattern="^(any|short|medium|long)$"),
    ] = "any",
    difficulty: Annotated[
        str,
        Query(pattern="^(any|beginner|intermediate|advanced)$"),
    ] = "any",
    step_by_step: bool = True,
    max_results: Annotated[int, Query(ge=1, le=10)] = 10,
) -> HairstyleTutorialSearchRead:
    """Pesquisa vídeos relacionados a penteados."""

    try:
        result = hairstyle_tutorial_service.search_tutorials(
            db,
            query=q,
            language=language,
            duration=duration,
            difficulty=difficulty,
            step_by_step=step_by_step,
            max_results=max_results,
        )

    except hairstyle_tutorial_service.HairstyleTutorialSearchError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from None

    return HairstyleTutorialSearchRead.model_validate(result)


@router.post(
    "/tutorials/feedback",
    response_model=HairstyleTutorialFeedbackRead,
)
def register_feedback(
    payload: HairstyleTutorialFeedbackCreate,
    db: DatabaseSession,
    profile: AuthenticatedProfile,
) -> HairstyleTutorialFeedbackRead:
    """Registra o feedback de um tutorial."""

    url = str(payload.video_url)

    _validate_platform_url(
        payload.platform,
        url,
    )

    try:
        feedback = hairstyle_repository.save_feedback(
            db,
            profile_id=profile.id,
            platform=payload.platform,
            video_key=payload.video_key,
            video_url=url,
            title=payload.title,
            feedback=payload.feedback,
        )

        db.commit()
        db.refresh(feedback)

    except SQLAlchemyError:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Não foi possível registrar o feedback.",
        ) from None

    return feedback


@router.post(
    "/tutorials/saved",
    response_model=SavedHairstyleTutorialRead,
    status_code=status.HTTP_201_CREATED,
)
def save_tutorial(
    payload: SavedHairstyleTutorialCreate,
    db: DatabaseSession,
    profile: AuthenticatedProfile,
) -> SavedHairstyleTutorial:
    """Salva um tutorial no perfil autenticado."""

    url = str(payload.url)

    _validate_platform_url(
        payload.platform,
        url,
    )

    tutorial = SavedHairstyleTutorial(
        profile_id=profile.id,
        platform=payload.platform,
        url=url,
        title=payload.title,
        creator=payload.creator,
        language=payload.language,
        duration_seconds=payload.duration_seconds,
        difficulty=payload.difficulty,
        step_by_step=payload.step_by_step,
        notes=payload.notes,
    )

    try:
        hairstyle_repository.create_saved_tutorial(
            db,
            tutorial,
        )

        db.commit()
        db.refresh(tutorial)

    except IntegrityError:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Este tutorial já está salvo no seu perfil.",
        ) from None

    except SQLAlchemyError:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Não foi possível salvar o tutorial.",
        ) from None

    return tutorial


@router.get(
    "/tutorials/saved",
    response_model=SavedHairstyleTutorialList,
)
def list_saved_tutorials(
    db: DatabaseSession,
    profile: AuthenticatedProfile,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> SavedHairstyleTutorialList:
    """Lista os tutoriais salvos pelo perfil autenticado."""

    items, total = hairstyle_repository.list_saved_tutorials(
        db,
        profile_id=profile.id,
        skip=skip,
        limit=limit,
    )

    return SavedHairstyleTutorialList(
        items=items,
        total=total,
    )


@router.delete(
    "/tutorials/saved/{tutorial_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_saved_tutorial(
    tutorial_id: UUID,
    db: DatabaseSession,
    profile: AuthenticatedProfile,
) -> Response:
    """Exclui um tutorial pertencente ao perfil autenticado."""

    tutorial = hairstyle_repository.get_saved_tutorial(
        db,
        profile_id=profile.id,
        tutorial_id=tutorial_id,
    )

    if tutorial is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tutorial não encontrado.",
        )

    try:
        hairstyle_repository.delete_saved_tutorial(
            db,
            tutorial,
        )

        db.commit()

    except SQLAlchemyError:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Não foi possível excluir o tutorial.",
        ) from None

    return Response(status_code=status.HTTP_204_NO_CONTENT)
