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
from app.models.makeup_tutorial import SavedMakeupTutorial
from app.models.profile import Profile
from app.repositories import makeup_repository
from app.schemas.makeup import (
    MakeupRecommendationRead,
    MakeupTutorialFeedbackCreate,
    MakeupTutorialFeedbackRead,
    MakeupTutorialSearchRead,
    SavedMakeupTutorialCreate,
    SavedMakeupTutorialList,
    SavedMakeupTutorialRead,
)
from app.services import makeup_recommendation_service, makeup_tutorial_service

router = APIRouter(
    prefix="/makeup",
    tags=["Makeup"],
)


DatabaseSession = Annotated[Session, Depends(get_db)]

AuthenticatedProfile = Annotated[
    Profile,
    Depends(get_current_profile),
]


ALLOWED_HOSTS = {
    "youtube": {
        "youtube.com",
        "www.youtube.com",
        "youtu.be",
    },
    "instagram": {
        "instagram.com",
        "www.instagram.com",
    },
    "tiktok": {
        "tiktok.com",
        "www.tiktok.com",
        "vm.tiktok.com",
    },
}


def _validate_platform_url(
    platform: str,
    url: str,
) -> None:
    """
    Confere se o link pertence à plataforma declarada.

    Isso evita armazenar links externos arbitrários sob uma
    plataforma diferente da informada pela usuária.
    """

    parsed = urlparse(url)

    if parsed.scheme != "https":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Somente links HTTPS são aceitos.",
        )

    hostname = (parsed.hostname or "").casefold()

    if hostname not in ALLOWED_HOSTS[platform]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="O domínio não corresponde à plataforma informada.",
        )


@router.get(
    "/outfits/{outfit_id}/recommendations",
    response_model=MakeupRecommendationRead,
)
def recommend_makeup_for_outfit(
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
) -> MakeupRecommendationRead:
    """Gera duas opções de maquiagem para um look do perfil."""

    try:
        return makeup_recommendation_service.get_makeup_recommendation(
            db,
            profile=profile,
            outfit_id=outfit_id,
            language=language,
            duration=duration,
            difficulty=difficulty,
            step_by_step=step_by_step,
        )

    except makeup_recommendation_service.MakeupOutfitNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Look não encontrado.",
        ) from None


@router.get(
    "/tutorials/search",
    response_model=MakeupTutorialSearchRead,
)
def search_makeup_tutorials(
    db: DatabaseSession,
    profile: AuthenticatedProfile,
    q: Annotated[str, Query(min_length=2, max_length=200)],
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
    max_results: Annotated[int, Query(ge=1, le=10)] = 5,
) -> MakeupTutorialSearchRead:
    """Pesquisa tutoriais no YouTube com os filtros selecionados."""

    try:
        result = makeup_tutorial_service.search_tutorials(
            db,
            query=q,
            language=language,
            duration=duration,
            difficulty=difficulty,
            step_by_step=step_by_step,
            max_results=max_results,
        )

    except makeup_tutorial_service.MakeupTutorialSearchError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from None

    return MakeupTutorialSearchRead(
        query=result["query"],
        platform="youtube",
        results=result["results"],
        search_url=result["search_url"],
        cached=result["cached"],
        warning=result["warning"],
    )


@router.post(
    "/tutorials/feedback",
    response_model=MakeupTutorialFeedbackRead,
    status_code=status.HTTP_200_OK,
)
def give_tutorial_feedback(
    payload: MakeupTutorialFeedbackCreate,
    db: DatabaseSession,
    profile: AuthenticatedProfile,
) -> MakeupTutorialFeedbackRead:
    """Registra ou atualiza o feedback da usuária sobre um tutorial."""

    _validate_platform_url(
        payload.platform,
        str(payload.video_url),
    )

    try:
        result = makeup_repository.save_feedback(
            db,
            profile_id=profile.id,
            platform=payload.platform,
            video_key=payload.video_key,
            video_url=str(payload.video_url),
            title=payload.title,
            feedback=payload.feedback,
        )

        db.commit()
        db.refresh(result)

    except SQLAlchemyError:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Não foi possível registrar o feedback.",
        ) from None

    return MakeupTutorialFeedbackRead(
        id=result.id,
        platform=result.platform,
        video_key=result.video_key,
        feedback=result.feedback,
        created_at=result.created_at,
        updated_at=result.updated_at,
    )


@router.post(
    "/tutorials/saved",
    response_model=SavedMakeupTutorialRead,
    status_code=status.HTTP_201_CREATED,
)
def save_tutorial(
    payload: SavedMakeupTutorialCreate,
    db: DatabaseSession,
    profile: AuthenticatedProfile,
) -> SavedMakeupTutorialRead:
    """Salva um link público de tutorial no perfil autenticado."""

    _validate_platform_url(
        payload.platform,
        str(payload.url),
    )

    tutorial = SavedMakeupTutorial(
        profile_id=profile.id,
        platform=payload.platform,
        url=str(payload.url),
        title=payload.title,
        creator=payload.creator,
        language=payload.language,
        duration_seconds=payload.duration_seconds,
        difficulty=payload.difficulty,
        step_by_step=payload.step_by_step,
        notes=payload.notes,
    )

    try:
        makeup_repository.create_saved_tutorial(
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
    response_model=SavedMakeupTutorialList,
)
def list_saved_tutorials(
    db: DatabaseSession,
    profile: AuthenticatedProfile,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> SavedMakeupTutorialList:
    """Lista os tutoriais salvos pela própria usuária."""

    items, total = makeup_repository.list_saved_tutorials(
        db,
        profile_id=profile.id,
        skip=skip,
        limit=limit,
    )

    return SavedMakeupTutorialList(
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
    """Exclui um link salvo pertencente ao perfil autenticado."""

    tutorial = makeup_repository.get_saved_tutorial(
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
        makeup_repository.delete_saved_tutorial(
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

    return Response(
        status_code=status.HTTP_204_NO_CONTENT,
    )
