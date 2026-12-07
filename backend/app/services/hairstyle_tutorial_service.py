from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx
from sqlalchemy.orm import Session

from app.repositories import hairstyle_repository

YOUTUBE_SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
YOUTUBE_VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"

CACHE_TTL_HOURS = 12
REQUEST_TIMEOUT_SECONDS = 8
MAX_RESULTS = 10

YOUTUBE_API_KEY_ENV = "YOUTUBE_API_KEY"

DIFFICULTY_TERMS = {
    "any": "",
    "beginner": "fácil para iniciantes penteado simples",
    "intermediate": "técnica intermediária penteado",
    "advanced": "penteado elaborado profissional técnica avançada",
}

LANGUAGE_NAMES = {
    "pt": "português",
    "en": "english",
    "es": "español",
}


class HairstyleTutorialSearchError(Exception):
    """Erro controlado na pesquisa de tutoriais."""


def _normalize_query(query: str) -> str:
    """Normaliza a consulta para evitar caches duplicados."""

    return " ".join(query.casefold().split())


def _build_cache_key(
    *,
    query: str,
    language: str,
    duration: str,
    difficulty: str,
    step_by_step: bool,
) -> str:
    """Gera uma chave estável para a combinação dos filtros."""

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
    """Cria uma URL pública de pesquisa no YouTube."""

    return "https://www.youtube.com/results?" + urlencode({"search_query": query})


def _duration_to_seconds(value: str | None) -> int | None:
    """Converte a duração ISO 8601 do YouTube para segundos."""

    if not value:
        return None

    match = re.fullmatch(
        r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?",
        value,
    )

    if match is None:
        return None

    hours, minutes, seconds = (int(part or 0) for part in match.groups())

    return hours * 3600 + minutes * 60 + seconds


def _matches_duration(
    seconds: int | None,
    duration: str,
) -> bool:
    """Aplica os intervalos de duração utilizados pela aplicação."""

    if duration == "any":
        return True

    if seconds is None:
        return False

    if duration == "short":
        return seconds <= 240

    if duration == "medium":
        return 240 < seconds <= 1200

    if duration == "long":
        return seconds > 1200

    return False


def _build_query(
    *,
    query: str,
    difficulty: str,
    step_by_step: bool,
    language: str,
) -> str:
    """Monta a consulta com termos de dificuldade e idioma."""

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
    """Busca metadados adicionais dos vídeos."""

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

    try:
        data = response.json()
    except json.JSONDecodeError:
        return {}

    return {item["id"]: item for item in data.get("items", []) if item.get("id")}


def _search_youtube(
    *,
    query: str,
    language: str,
    duration: str,
    max_results: int,
) -> list[dict]:
    """Pesquisa vídeos públicos usando a YouTube Data API v3."""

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

    if duration != "any":
        params["videoDuration"] = duration

    with httpx.Client(
        timeout=REQUEST_TIMEOUT_SECONDS,
        follow_redirects=False,
    ) as client:
        try:
            response = client.get(
                YOUTUBE_SEARCH_URL,
                params=params,
            )
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise HairstyleTutorialSearchError("Não foi possível consultar o YouTube.") from error

        try:
            data = response.json()
        except json.JSONDecodeError as error:
            raise HairstyleTutorialSearchError(
                "O YouTube retornou uma resposta inválida."
            ) from error

        video_ids = [
            item["id"]["videoId"]
            for item in data.get("items", [])
            if item.get("id", {}).get("videoId")
        ]

        details = _fetch_video_details(
            client,
            api_key=api_key,
            video_ids=video_ids,
        )

    results = []

    for item in data.get("items", []):
        video_id = item.get("id", {}).get("videoId")

        if not video_id:
            continue

        snippet = item.get("snippet", {})
        detail = details.get(video_id, {})
        content_details = detail.get("contentDetails", {})

        duration_seconds = _duration_to_seconds(content_details.get("duration"))

        if not _matches_duration(duration_seconds, duration):
            continue

        thumbnails = snippet.get("thumbnails", {})
        thumbnail = (
            thumbnails.get("high") or thumbnails.get("medium") or thumbnails.get("default") or {}
        )

        results.append(
            {
                "video_key": video_id,
                "platform": "youtube",
                "url": f"https://www.youtube.com/watch?v={video_id}",
                "title": snippet.get("title", "Tutorial de penteado"),
                "description": snippet.get("description"),
                "thumbnail_url": thumbnail.get("url"),
                "channel_title": snippet.get("channelTitle"),
                "duration_seconds": duration_seconds,
                "published_at": snippet.get("publishedAt"),
                "feedback": None,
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
    max_results: int = MAX_RESULTS,
) -> dict:
    """Pesquisa tutoriais com cache e fallback público."""

    query = query.strip()

    if not query or len(query) > 300:
        raise HairstyleTutorialSearchError("A pesquisa deve possuir entre 1 e 300 caracteres.")

    if language not in LANGUAGE_NAMES:
        raise HairstyleTutorialSearchError("Idioma não permitido.")

    if duration not in {"any", "short", "medium", "long"}:
        raise HairstyleTutorialSearchError("Filtro de duração inválido.")

    if difficulty not in DIFFICULTY_TERMS:
        raise HairstyleTutorialSearchError("Filtro de dificuldade inválido.")

    if not 1 <= max_results <= MAX_RESULTS:
        raise HairstyleTutorialSearchError("A quantidade de resultados deve estar entre 1 e 10.")

    built_query = _build_query(
        query=query,
        language=language,
        difficulty=difficulty,
        step_by_step=step_by_step,
    )

    search_url = _build_search_url(built_query)

    query_hash = _build_cache_key(
        query=built_query,
        language=language,
        duration=duration,
        difficulty=difficulty,
        step_by_step=step_by_step,
    )

    now = datetime.now(UTC)

    cached = hairstyle_repository.get_valid_cache(
        db,
        query_hash=query_hash,
        now=now,
    )

    if cached is not None:
        return {
            "query": built_query,
            "search_url": search_url,
            "results": cached.results[:max_results],
            "cached": True,
            "warning": None,
        }

    if not os.getenv(YOUTUBE_API_KEY_ENV):
        return {
            "query": built_query,
            "search_url": search_url,
            "results": [],
            "cached": False,
            "warning": (
                "A pesquisa automática está indisponível. "
                "Utilize o link para pesquisar diretamente no YouTube."
            ),
        }

    results = _search_youtube(
        query=built_query,
        language=language,
        duration=duration,
        max_results=max_results,
    )

    hairstyle_repository.save_cache(
        db,
        query_hash=query_hash,
        query=built_query,
        language=language,
        duration_filter=duration,
        difficulty_filter=difficulty,
        step_by_step=step_by_step,
        results=results,
        expires_at=now + timedelta(hours=CACHE_TTL_HOURS),
    )

    db.commit()

    return {
        "query": built_query,
        "search_url": search_url,
        "results": results,
        "cached": False,
        "warning": None,
    }
