from __future__ import annotations

from hashlib import sha256
from urllib.parse import parse_qs, urlparse
from uuid import UUID

from sqlalchemy import select

from app.models.outfit import Outfit
from app.models.profile import Profile
from app.repositories import hairstyle_repository
from app.schemas.hairstyles import (
    HairstyleLevelRead,
    HairstyleTutorialRead,
)
from app.services import hairstyle_tutorial_service


class HairstyleOutfitNotFoundError(Exception):
    """O look não existe ou não pertence ao perfil autenticado."""


def _get_hair_preferences(profile: Profile) -> dict:
    """Lê somente as preferências capilares do perfil."""

    preferences = profile.preferences or {}
    hair_preferences = preferences.get("hair_preferences", {})

    return hair_preferences if isinstance(hair_preferences, dict) else {}


def _clean_list(value: object) -> list[str]:
    """Valida listas de preferências armazenadas no JSONB."""

    if not isinstance(value, list):
        return []

    return [item.strip() for item in value if isinstance(item, str) and item.strip()][:20]


def _get_style_context(
    preferences: dict,
    occasion: str,
    formality: int | None,
) -> str:
    """Determina o estilo de penteado a partir do contexto."""

    preferred_styles = _clean_list(preferences.get("preferred_styles"))

    if preferred_styles:
        return preferred_styles[0]

    normalized_occasion = occasion.casefold()

    if any(term in normalized_occasion for term in ("casamento", "formatura", "gala", "festa")):
        return "elegante"

    if formality is not None and formality >= 4:
        return "elegante"

    if any(term in normalized_occasion for term in ("trabalho", "reunião", "entrevista")):
        return "discreto e alinhado"

    return "versátil e natural"


def _get_hair_context(preferences: dict) -> str:
    """Monta uma descrição curta das características informadas."""

    parts = []

    length = preferences.get("length")
    texture = preferences.get("texture")
    density = preferences.get("density")

    if isinstance(length, str) and length.strip():
        parts.append(f"cabelo {length.strip()}")

    if isinstance(texture, str) and texture.strip():
        parts.append(f"textura {texture.strip()}")

    if isinstance(density, str) and density.strip():
        parts.append(f"volume {density.strip()}")

    return ", ".join(parts)


def _build_simple_level(
    *,
    style: str,
    hair_context: str,
    occasion: str,
    preferences: dict,
    language: str,
    duration: str,
    difficulty: str,
    step_by_step: bool,
    db,
) -> HairstyleLevelRead:
    """Cria uma opção simples e de execução individual."""

    heat_preference = preferences.get("heat_preference", "any")

    materials = [
        "Escova ou pente",
        "Elástico de cabelo",
        "Grampos, se necessário",
    ]

    tips = [
        "Faça o penteado com o cabelo desembaraçado.",
        "Ajuste a tensão para não causar desconforto.",
    ]

    if heat_preference == "avoid":
        materials.append("Creme ou finalizador de sua preferência")
        tips.append("A opção prioriza uma execução sem ferramentas de calor.")

    name = "Coque baixo despojado"

    if "romântico" in style.casefold():
        name = "Meio preso com mechas frontais"
    elif "discreto" in style.casefold():
        name = "Rabo de cavalo baixo alinhado"
    elif "natural" in style.casefold():
        name = "Penteado lateral com textura natural"

    if heat_preference == "avoid":
        name = "Penteado preso sem calor"

    steps = [
        "Desembarace os fios com cuidado.",
        "Separe as mechas conforme o formato desejado.",
        "Prenda o cabelo de maneira confortável.",
        "Ajuste os fios soltos e finalize como preferir.",
    ]

    query_parts = [
        name,
        style,
        occasion,
        hair_context,
    ]

    if heat_preference == "avoid":
        query_parts.append("sem calor")

    query = " ".join(part for part in query_parts if part)

    search = hairstyle_tutorial_service.search_tutorials(
        db,
        query=query,
        language=language,
        duration=duration,
        difficulty=difficulty,
        step_by_step=step_by_step,
    )

    tutorials = [HairstyleTutorialRead.model_validate(item) for item in search["results"]]

    return HairstyleLevelRead(
        level="simple",
        name=name,
        description=(
            "Uma opção prática para reproduzir em casa, com poucos materiais e etapas simples."
        ),
        difficulty="beginner",
        estimated_minutes=10,
        requires_help=False,
        materials=materials,
        steps=steps,
        tips=tips,
        search_query=query,
        tutorials=tutorials,
    )


def _build_elaborate_level(
    *,
    style: str,
    hair_context: str,
    occasion: str,
    preferences: dict,
    language: str,
    duration: str,
    difficulty: str,
    step_by_step: bool,
    db,
) -> HairstyleLevelRead:
    """Cria uma opção elaborada, que pode exigir ajuda."""

    heat_preference = preferences.get("heat_preference", "any")

    name = "Coque estruturado com acabamento elegante"

    if "romântico" in style.casefold():
        name = "Penteado semi-preso com tranças"
    elif "natural" in style.casefold():
        name = "Ondas definidas com acabamento elaborado"

    if heat_preference == "avoid":
        name = "Penteado elaborado com tranças e torções"

    materials = [
        "Pente fino",
        "Elásticos discretos",
        "Grampos",
        "Finalizador de sua preferência",
    ]

    if heat_preference != "avoid":
        materials.append("Ferramenta de modelagem, se desejado")

    steps = [
        "Prepare os fios e divida o cabelo em seções.",
        "Defina a estrutura principal do penteado.",
        "Trabalhe as mechas para criar volume e acabamento.",
        "Prenda as partes estruturais com grampos.",
        "Finalize os detalhes e confira a fixação.",
    ]

    tips = [
        "Separe os materiais antes de começar.",
        "Faça um teste antes do evento para ajustar o acabamento.",
        "Evite prender os fios com tensão excessiva.",
    ]

    query_parts = [
        name,
        style,
        occasion,
        hair_context,
        "tutorial detalhado",
    ]

    if heat_preference == "avoid":
        query_parts.append("sem calor")

    query = " ".join(part for part in query_parts if part)

    search = hairstyle_tutorial_service.search_tutorials(
        db,
        query=query,
        language=language,
        duration=duration,
        difficulty=difficulty,
        step_by_step=step_by_step,
    )

    tutorials = [HairstyleTutorialRead.model_validate(item) for item in search["results"]]

    return HairstyleLevelRead(
        level="elaborate",
        name=name,
        description=(
            "Uma alternativa com mais etapas e acabamento elaborado. "
            "Pode ser necessário pedir ajuda para executar algumas partes."
        ),
        difficulty="advanced",
        estimated_minutes=35,
        requires_help=True,
        materials=materials,
        steps=steps,
        tips=tips,
        search_query=query,
        tutorials=tutorials,
    )


def _video_key_from_url(platform: str, url: str) -> str:
    """Gera uma chave consistente para links salvos."""

    parsed = urlparse(url)

    if platform == "youtube":
        video_id = parse_qs(parsed.query).get("v", [None])[0]

        if not video_id and parsed.hostname in {
            "youtu.be",
            "www.youtu.be",
        }:
            video_id = parsed.path.strip("/").split("/")[0]

        if video_id:
            return video_id

    return sha256(url.encode("utf-8")).hexdigest()


def _saved_tutorial_to_read(
    tutorial,
) -> HairstyleTutorialRead:
    """Converte um link salvo para o formato de resposta."""

    video_key = _video_key_from_url(
        tutorial.platform,
        tutorial.url,
    )

    return HairstyleTutorialRead(
        video_key=video_key,
        platform=tutorial.platform,
        url=tutorial.url,
        title=tutorial.title or "Tutorial salvo",
        description=tutorial.notes,
        channel_title=tutorial.creator,
        duration_seconds=tutorial.duration_seconds,
        feedback=None,
    )


def _matches_duration(
    seconds: int | None,
    duration: str,
) -> bool:
    """Aplica o mesmo filtro de duração aos links salvos."""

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


def _attach_saved_tutorials(
    db,
    *,
    profile_id: UUID,
    levels: list[HairstyleLevelRead],
    language: str,
    duration: str,
    difficulty: str,
    step_by_step: bool,
) -> None:
    """Integra links salvos e feedbacks às recomendações."""

    saved, _ = hairstyle_repository.list_saved_tutorials(
        db,
        profile_id=profile_id,
        skip=0,
        limit=100,
    )

    saved = [
        item
        for item in saved
        if item.language == language
        and _matches_duration(item.duration_seconds, duration)
        and (difficulty == "any" or item.difficulty == difficulty)
        and (not step_by_step or item.step_by_step is True)
    ]

    saved_tutorials = [_saved_tutorial_to_read(item) for item in saved]

    feedback_by_platform = {}

    for platform in ("youtube", "instagram", "tiktok"):
        keys = [
            tutorial.video_key
            for level in levels
            for tutorial in level.tutorials
            if tutorial.platform == platform
        ]

        keys += [
            tutorial.video_key for tutorial in saved_tutorials if tutorial.platform == platform
        ]

        feedback_by_platform[platform] = hairstyle_repository.get_feedback_map(
            db,
            profile_id=profile_id,
            platform=platform,
            video_keys=list(set(keys)),
        )

    for level in levels:
        filtered = []

        for tutorial in level.tutorials:
            feedback = feedback_by_platform.get(
                tutorial.platform,
                {},
            ).get(tutorial.video_key)

            if feedback in {"unavailable", "inappropriate"}:
                continue

            filtered.append(tutorial.model_copy(update={"feedback": feedback}))

        for tutorial in saved_tutorials:
            feedback = feedback_by_platform.get(
                tutorial.platform,
                {},
            ).get(tutorial.video_key)

            if feedback in {"unavailable", "inappropriate"}:
                continue

            filtered.append(tutorial.model_copy(update={"feedback": feedback}))

        level.tutorials = filtered


def get_hairstyle_recommendation(
    db,
    *,
    profile: Profile,
    outfit_id: UUID,
    language: str = "pt",
    duration: str = "any",
    difficulty: str = "any",
    step_by_step: bool = True,
) -> dict:
    """Gera duas recomendações de penteados para um look."""

    outfit = db.scalar(
        select(Outfit).where(
            Outfit.id == outfit_id,
            Outfit.profile_id == profile.id,
        )
    )

    if outfit is None:
        raise HairstyleOutfitNotFoundError("Look não encontrado.")

    preferences = _get_hair_preferences(profile)

    occasion = (outfit.occasion or "dia a dia").strip()

    style = _get_style_context(
        preferences,
        occasion,
        outfit.formality,
    )

    hair_context = _get_hair_context(preferences)

    simple = _build_simple_level(
        style=style,
        hair_context=hair_context,
        occasion=occasion,
        preferences=preferences,
        language=language,
        duration=duration,
        difficulty="beginner" if difficulty == "any" else difficulty,
        step_by_step=step_by_step,
        db=db,
    )

    elaborate = _build_elaborate_level(
        style=style,
        hair_context=hair_context,
        occasion=occasion,
        preferences=preferences,
        language=language,
        duration=duration,
        difficulty="advanced" if difficulty == "any" else difficulty,
        step_by_step=step_by_step,
        db=db,
    )

    levels = [simple, elaborate]

    _attach_saved_tutorials(
        db,
        profile_id=profile.id,
        levels=levels,
        language=language,
        duration=duration,
        difficulty=difficulty,
        step_by_step=step_by_step,
    )

    return {
        "outfit_id": outfit.id,
        "occasion": outfit.occasion,
        "formality": outfit.formality,
        "simple": simple,
        "elaborate": elaborate,
        "notes": [
            "As sugestões são referências de estilo, não regras obrigatórias.",
            "As características do cabelo são consideradas somente quando informadas.",
            "Adapte o penteado ao seu conforto e às suas preferências.",
        ],
        "disclaimer": (
            "As sugestões são referências gerais de penteados. "
            "Adapte as técnicas ao seu tipo de cabelo e interrompa "
            "qualquer procedimento que provoque dor ou desconforto."
        ),
    }
