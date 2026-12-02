from __future__ import annotations

import hashlib
import os
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx
from sqlalchemy.orm import Session

from app.repositories import makeup_repository

YOUTUBE_SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
YOUTUBE_VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"

CACHE_TTL_HOURS = 12
REQUEST_TIMEOUT_SECONDS = 8
MAX_RESULTS = 10

YOUTUBE_API_KEY_ENV = "YOUTUBE_API_KEY"

DIFFICULTY_TERMS = {
    "any": "",
    "beginner": "iniciante fácil para iniciantes",
    "intermediate": "técnica intermediária",
    "advanced": "maquiagem profissional técnica avançada",
}

LANGUAGE_NAMES = {
    "pt": "português",
    "en": "english",
    "es": "español",
}


class MakeupTutorialSearchError(Exception):
    """Erro controlado na pesquisa de tutoriais."""


def _normalize_query(query: str) -> str:
    """Normaliza a consulta antes de calcular a chave de cache."""

    return " ".join(query.casefold().split())


def _build_cache_key(
    *,
    query: str,
    language: str,
    duration: str,
    difficulty: str,
    step_by_step: bool,
) -> str:
    """Gera uma chave estável para a combinação de consulta e filtros."""

    value = "|".join(
        [
            _normalize_query(query),
            language,
            duration,
            difficulty,
            str(step_by_step),
        ]
    )

    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _build_search_url(query: str) -> str:
    """Gera um link de pesquisa pública como fallback."""

    return "https://www.youtube.com/results?" + urlencode({"search_query": query})


def _duration_to_seconds(value: str | None) -> int | None:
    """Converte a duração ISO 8601 retornada pelo YouTube em segundos."""

    if not value:
        return None

    match = re.fullmatch(
        r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?",
        value,
    )

    if match is None:
        return None

    hours, minutes, seconds = (int(part or 0) for part in match.groups())

    total = hours * 3600 + minutes * 60 + seconds

    return total if total > 0 else None


def _build_query(
    *,
    query: str,
    difficulty: str,
    step_by_step: bool,
    language: str,
) -> str:
    """Acrescenta termos de pesquisa de acordo com os filtros."""

    parts = [query.strip()]

    difficulty_term = DIFFICULTY_TERMS[difficulty]

    if difficulty_term:
        parts.append(difficulty_term)

    if step_by_step:
        parts.append(
            "passo a passo tutorial"
            if language == "pt"
            else "step by step tutorial"
            if language == "en"
            else "tutorial paso a paso"
        )

    parts.append(LANGUAGE_NAMES[language])

    return " ".join(parts)


def _fetch_video_details(
    client: httpx.Client,
    *,
    api_key: str,
    video_ids: list[str],
) -> dict[str, dict]:
    """Busca duração dos vídeos sem invalidar a pesquisa principal."""

    if not video_ids:
        return {}

    try:
        response = client.get(
            YOUTUBE_VIDEOS_URL,
            params={
                "key": api_key,
                "part": "contentDetails",
                "id": ",".join(video_ids),
            },
        )
        response.raise_for_status()
    except httpx.HTTPError:
        return {}

    data = response.json()

    return {item["id"]: item for item in data.get("items", []) if item.get("id")}


def _search_youtube(
    *,
    query: str,
    language: str,
    duration: str,
    max_results: int,
) -> list[dict]:
    """
    Pesquisa vídeos públicos usando a YouTube Data API v3.

    Não baixa vídeos, não acessa conteúdo privado e não executa scraping.
    """

    api_key = os.getenv(YOUTUBE_API_KEY_ENV)

    if not api_key:
        return []

    params = {
        "key": api_key,
        "part": "snippet",
        "type": "video",
        "q": query,
        "maxResults": max_results,
        "relevanceLanguage": language,
        "safeSearch": "moderate",
    }

    # O YouTube oferece filtros oficiais por duração.
    if duration != "any":
        params["videoDuration"] = duration

    with httpx.Client(
        timeout=REQUEST_TIMEOUT_SECONDS,
        follow_redirects=False,
    ) as client:
        response = client.get(
            YOUTUBE_SEARCH_URL,
            params=params,
        )

        response.raise_for_status()

        data = response.json()

        search_items = data.get("items", [])

        video_ids = [
            item["id"]["videoId"] for item in search_items if item.get("id", {}).get("videoId")
        ]

        details = _fetch_video_details(
            client,
            api_key=api_key,
            video_ids=video_ids,
        )

    results = []

    for item in search_items:
        video_id = item.get("id", {}).get("videoId")

        if not video_id:
            continue

        snippet = item.get("snippet", {})
        detail = details.get(video_id, {})
        content_details = detail.get("contentDetails", {})

        thumbnail_data = snippet.get("thumbnails", {})
        thumbnail = (
            thumbnail_data.get("high")
            or thumbnail_data.get("medium")
            or thumbnail_data.get("default")
        )

        results.append(
            {
                "platform": "youtube",
                "video_key": video_id,
                "title": snippet.get("title", "Tutorial sem título"),
                "creator": snippet.get("channelTitle"),
                "url": f"https://www.youtube.com/watch?v={video_id}",
                "thumbnail_url": (thumbnail.get("url") if thumbnail else None),
                "duration_seconds": _duration_to_seconds(content_details.get("duration")),
                "published_at": snippet.get("publishedAt"),
                "language": language,
                "difficulty": "unknown",
                "step_by_step_requested": False,
                "source": "youtube_api",
            }
        )

    return results


def search_tutorials(
    db: Session,
    *,
    query: str,
    language: str = "pt",
    duration: str = "any",
    difficulty: str = "any",
    step_by_step: bool = True,
    max_results: int = 5,
) -> dict:
    """
    Pesquisa e cacheia tutoriais.

    Se a chave não estiver configurada ou o YouTube estiver
    indisponível, a aplicação continua funcionando e devolve
    um link de pesquisa pública.
    """

    safe_query = _normalize_query(query)

    if not safe_query or len(safe_query) > 300:
        raise MakeupTutorialSearchError("A pesquisa precisa ter entre 1 e 300 caracteres.")

    if language not in LANGUAGE_NAMES:
        raise MakeupTutorialSearchError("Idioma de pesquisa não suportado.")

    if duration not in {"any", "short", "medium", "long"}:
        raise MakeupTutorialSearchError("Filtro de duração inválido.")

    if difficulty not in DIFFICULTY_TERMS:
        raise MakeupTutorialSearchError("Filtro de dificuldade inválido.")

    max_results = max(1, min(max_results, MAX_RESULTS))

    final_query = _build_query(
        query=safe_query,
        difficulty=difficulty,
        step_by_step=step_by_step,
        language=language,
    )

    search_url = _build_search_url(final_query)

    now = datetime.now(UTC)

    query_hash = _build_cache_key(
        query=final_query,
        language=language,
        duration=duration,
        difficulty=difficulty,
        step_by_step=step_by_step,
    )

    cached = makeup_repository.get_valid_cache(
        db,
        query_hash=query_hash,
        now=now,
    )

    if cached is not None:
        return {
            "query": final_query,
            "platform": "youtube",
            "results": cached.results[:max_results],
            "search_url": search_url,
            "cached": True,
            "warning": None,
        }

    if not os.getenv(YOUTUBE_API_KEY_ENV):
        return {
            "query": final_query,
            "platform": "youtube",
            "results": [],
            "search_url": search_url,
            "cached": False,
            "warning": (
                "A pesquisa automática está desativada. "
                "Configure YOUTUBE_API_KEY para pesquisar vídeos "
                "pela API oficial. Você ainda pode abrir a pesquisa "
                "pública do YouTube pelo link fornecido."
            ),
        }

    try:
        results = _search_youtube(
            query=final_query,
            language=language,
            duration=duration,
            max_results=MAX_RESULTS,
        )

    except (httpx.HTTPError, ValueError, KeyError):
        return {
            "query": final_query,
            "platform": "youtube",
            "results": [],
            "search_url": search_url,
            "cached": False,
            "warning": (
                "Não foi possível consultar o YouTube neste momento. "
                "Use o link de pesquisa pública para continuar."
            ),
        }

    # A dificuldade e a característica passo a passo são filtros
    # de busca textual. Não são metadados verificados do vídeo.
    for result in results:
        result["step_by_step_requested"] = step_by_step

    try:
        makeup_repository.save_cache(
            db,
            query_hash=query_hash,
            query=final_query,
            language=language,
            duration_filter=duration,
            difficulty_filter=difficulty,
            step_by_step=step_by_step,
            results=results,
            expires_at=now + timedelta(hours=CACHE_TTL_HOURS),
        )

        db.commit()

    except Exception:
        db.rollback()

        # A falha do cache não deve impedir a exibição dos resultados.
        # O resultado da pesquisa continua válido para esta requisição.

    return {
        "query": final_query,
        "platform": "youtube",
        "results": results[:max_results],
        "search_url": search_url,
        "cached": False,
        "warning": None,
    }
