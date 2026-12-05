from hashlib import sha256
from urllib.parse import parse_qs, urlparse
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.garment import Garment
from app.models.outfit import Outfit, OutfitItem
from app.models.profile import Profile
from app.repositories import makeup_repository
from app.schemas.makeup import (
    MakeupLevelRead,
    MakeupProduct,
    MakeupStep,
    MakeupTutorialRead,
)
from app.services import makeup_tutorial_service


class MakeupOutfitNotFoundError(Exception):
    """O look não existe ou não pertence ao perfil autenticado."""


def _get_makeup_preferences(profile: Profile) -> dict:
    """Lê somente as preferências de maquiagem declaradas pela usuária."""

    preferences = profile.preferences or {}
    makeup_preferences = preferences.get("makeup_preferences", {})

    return makeup_preferences if isinstance(makeup_preferences, dict) else {}


def _get_owned_makeup(
    db: Session,
    profile_id: UUID,
) -> list[Garment]:
    """Busca somente produtos de maquiagem disponíveis no closet."""

    statement = (
        select(Garment)
        .where(
            Garment.profile_id == profile_id,
            Garment.category.in_(["makeup", "maquiagem", "cosmetics"]),
            Garment.status == "available",
        )
        .order_by(Garment.name.asc())
    )

    return list(db.scalars(statement).all())


def _has_product(
    products: list[Garment],
    terms: tuple[str, ...],
) -> Garment | None:
    """Localiza um produto por nome ou subcategoria."""

    for product in products:
        searchable = " ".join(
            [
                product.name or "",
                product.subcategory or "",
            ]
        ).casefold()

        if any(term in searchable for term in terms):
            return product

    return None


def _product(
    *,
    products: list[Garment],
    name: str,
    category: str,
    terms: tuple[str, ...],
    alternative: str,
) -> MakeupProduct:
    """Monta um item da lista, indicando se a usuária já o possui."""

    owned_product = _has_product(products, terms)

    return MakeupProduct(
        name=(owned_product.name if owned_product else name),
        category=category,
        owned=owned_product is not None,
        alternative=(None if owned_product else alternative),
    )


def _get_outfit_colors(outfit: Outfit) -> list[str]:
    """Extrai cores cadastradas nas peças do look."""

    colors: list[str] = []

    for item in outfit.items:
        garment = item.garment

        if garment.primary_color:
            colors.append(garment.primary_color)

        if garment.colors:
            colors.extend(garment.colors)

    # Remove repetições sem alterar a ordem.
    return list(dict.fromkeys(colors))[:8]


def _get_color_suggestions(
    preferences: dict,
    outfit_colors: list[str],
) -> list[str]:
    """
    Sugere famílias cromáticas de maquiagem.

    A paleta pessoal não é inferida aqui. Preferências declaradas
    têm prioridade; as cores do look são contexto visual secundário.
    """

    preferred = preferences.get("preferred_colors", [])

    if isinstance(preferred, list):
        clean_preferred = [
            str(color).strip()[:40]
            for color in preferred
            if isinstance(color, str) and color.strip()
        ]

        if clean_preferred:
            return clean_preferred[:5]

    if outfit_colors:
        return [
            "tons neutros",
            "marrom suave",
            "rosa queimado",
            "cor de destaque em harmonia com o look",
        ]

    return [
        "tons neutros",
        "marrom suave",
        "rosa queimado",
    ]


def _get_style_context(
    outfit: Outfit,
    preferences: dict,
) -> str:
    """
    Obtém o estilo a partir das peças, das preferências e do contexto.

    O modelo atual não possui style_tags. Por isso, só aproveitamos
    occasion_tags quando contêm um estilo reconhecido.
    """

    known_styles = {
        "casual",
        "classico",
        "clássico",
        "romantico",
        "romântico",
        "preppy",
        "esportivo",
        "sporty",
        "streetwear",
        "elegante",
    }

    for item in getattr(outfit, "items", []):
        for tag in item.garment.occasion_tags or []:
            normalized = tag.casefold().strip()

            if normalized in known_styles:
                return normalized

    preferred_style = preferences.get("preferred_style")

    if isinstance(preferred_style, str) and preferred_style.strip():
        return preferred_style.strip()[:60]

    occasion = (outfit.occasion or "").casefold()

    if any(
        term in occasion
        for term in (
            "casamento",
            "gala",
            "formatura",
            "festa",
            "formal",
        )
    ):
        return "elegante"

    if outfit.formality is not None and outfit.formality >= 3:
        return "elegante"

    return "natural e versátil"


def _build_simple_level(
    *,
    products: list[Garment],
    colors: list[str],
    style: str,
    query: str,
    language: str,
    duration: str,
    difficulty: str,
    step_by_step: bool,
    db: Session,
) -> MakeupLevelRead:
    """Monta a versão simples, adequada para execução autônoma."""

    required_products = [
        _product(
            products=products,
            name="Hidratante facial",
            category="preparação",
            terms=("hidratante", "moisturizer"),
            alternative="Use o hidratante que já faz parte da sua rotina.",
        ),
        _product(
            products=products,
            name="Protetor solar",
            category="preparação",
            terms=("protetor solar", "sunscreen", "fps"),
            alternative="Use o protetor solar que você já utiliza.",
        ),
        _product(
            products=products,
            name="Corretivo ou base leve",
            category="pele",
            terms=("corretivo", "concealer", "base", "foundation"),
            alternative="Se preferir, dispense a cobertura e mantenha a pele natural.",
        ),
        _product(
            products=products,
            name="Blush",
            category="bochechas",
            terms=("blush",),
            alternative="Use um produto cremoso próprio para bochechas, se já tiver.",
        ),
        _product(
            products=products,
            name="Máscara de cílios",
            category="olhos",
            terms=(
                "máscara de cílios",
                "mascara de cilios",
                "rímel",
                "rimel",
                "mascara",
            ),
            alternative="Pode dispensar esta etapa para um resultado mais leve.",
        ),
        _product(
            products=products,
            name="Batom ou lip tint",
            category="lábios",
            terms=("batom", "lip tint", "gloss"),
            alternative="Use um hidratante labial ou a cor que já possui.",
        ),
    ]

    steps = [
        MakeupStep(
            order=1,
            instruction=(
                "Prepare a pele limpa e seca com os produtos de hidratação "
                "e proteção que você já utiliza."
            ),
        ),
        MakeupStep(
            order=2,
            instruction=(
                "Aplique uma camada fina de base ou corretivo apenas onde "
                "desejar. A cobertura é opcional."
            ),
        ),
        MakeupStep(
            order=3,
            instruction=(
                "Aplique pouco blush e espalhe gradualmente para controlar a intensidade."
            ),
        ),
        MakeupStep(
            order=4,
            instruction=(
                "Aplique máscara de cílios, se desejar, evitando compartilhar o aplicador."
            ),
        ),
        MakeupStep(
            order=5,
            instruction=("Finalize com batom, lip tint ou hidratante labial."),
        ),
    ]

    search = makeup_tutorial_service.search_tutorials(
        db,
        query=query,
        language=language,
        duration=duration,
        difficulty=difficulty,
        step_by_step=step_by_step,
        max_results=5,
    )

    tutorials = [MakeupTutorialRead.model_validate(item) for item in search["results"]]

    return MakeupLevelRead(
        level="simple",
        name="Faça você mesma — simples",
        summary=(
            f"Uma proposta {style}, com poucos produtos e etapas "
            "que podem ser feitas sem ferramentas profissionais."
        ),
        estimated_minutes=10,
        difficulty="beginner",
        products=required_products,
        steps=steps,
        color_suggestions=colors,
        tutorial_query=search["query"],
        youtube_search_url=search["search_url"],
        tutorials=tutorials,
    )


def _build_elaborate_level(
    *,
    products: list[Garment],
    colors: list[str],
    style: str,
    query: str,
    language: str,
    duration: str,
    difficulty: str,
    step_by_step: bool,
    db: Session,
) -> MakeupLevelRead:
    """Monta uma opção mais elaborada, sem exigir que a usuária a execute."""

    required_products = [
        _product(
            products=products,
            name="Primer",
            category="preparação",
            terms=("primer",),
            alternative="Pode ser dispensado se você não tiver.",
        ),
        _product(
            products=products,
            name="Base",
            category="pele",
            terms=("base", "foundation"),
            alternative="Uma cobertura leve ou corretivo pontual também funciona.",
        ),
        _product(
            products=products,
            name="Corretivo",
            category="pele",
            terms=("corretivo", "concealer"),
            alternative="Use somente a base nas áreas em que desejar cobertura.",
        ),
        _product(
            products=products,
            name="Produto de contorno",
            category="pele",
            terms=("contorno", "contour", "bronzer"),
            alternative="Pode ser substituído por uma maquiagem sem contorno.",
        ),
        _product(
            products=products,
            name="Blush",
            category="bochechas",
            terms=("blush",),
            alternative="Use uma cor suave que já tenha no closet.",
        ),
        _product(
            products=products,
            name="Iluminador",
            category="bochechas",
            terms=("iluminador", "highlighter"),
            alternative="Pode ser omitido para um acabamento mais discreto.",
        ),
        _product(
            products=products,
            name="Paleta de sombras",
            category="olhos",
            terms=("sombra", "eyeshadow", "paleta"),
            alternative="Use uma única sombra ou dispense a etapa.",
        ),
        _product(
            products=products,
            name="Delineador",
            category="olhos",
            terms=("delineador", "eyeliner"),
            alternative="Um lápis de olhos pode ser uma alternativa, se você tiver.",
        ),
        _product(
            products=products,
            name="Batom",
            category="lábios",
            terms=("batom", "lipstick"),
            alternative="Finalize com lip tint ou gloss.",
        ),
    ]

    steps = [
        MakeupStep(
            order=1,
            instruction=(
                "Prepare a pele com os produtos habituais. Respeite o tempo "
                "de absorção indicado pelos fabricantes."
            ),
        ),
        MakeupStep(
            order=2,
            instruction=(
                "Aplique primer, se fizer parte da sua rotina, e distribua a base em camadas finas."
            ),
        ),
        MakeupStep(
            order=3,
            instruction=(
                "Use corretivo pontualmente e esfume as bordas para evitar marcas de transição."
            ),
        ),
        MakeupStep(
            order=4,
            instruction=(
                "Se desejar, adicione contorno, blush e iluminador de forma "
                "gradual, respeitando o acabamento que prefere."
            ),
        ),
        MakeupStep(
            order=5,
            instruction=(
                "Construa a sombra em camadas, começando pelos tons mais "
                "suaves e adicionando profundidade aos poucos."
            ),
        ),
        MakeupStep(
            order=6,
            instruction=(
                "Faça o delineado com calma. Se a técnica for nova, pratique "
                "antes sem pressa ou peça ajuda."
            ),
        ),
        MakeupStep(
            order=7,
            instruction=(
                "Finalize os olhos e os lábios, equilibrando a intensidade "
                "entre as duas áreas conforme seu gosto."
            ),
        ),
    ]

    search = makeup_tutorial_service.search_tutorials(
        db,
        query=query,
        language=language,
        duration=duration,
        difficulty=difficulty,
        step_by_step=step_by_step,
        max_results=5,
    )

    tutorials = [MakeupTutorialRead.model_validate(item) for item in search["results"]]

    return MakeupLevelRead(
        level="elaborate",
        name="Versão elaborada — pode precisar de ajuda",
        summary=(
            f"Uma proposta {style}, com construção de pele e olhos em "
            "mais etapas. Algumas técnicas podem exigir prática ou ajuda."
        ),
        estimated_minutes=35,
        difficulty="advanced",
        products=required_products,
        steps=steps,
        color_suggestions=colors,
        tutorial_query=search["query"],
        youtube_search_url=search["search_url"],
        tutorials=tutorials,
    )


def _saved_tutorial_to_read(tutorial) -> MakeupTutorialRead:
    """
    Converte um link salvo em tutorial.

    Quando possível, extrai o ID público do vídeo. Isso permite
    reconhecer o mesmo vídeo quando ele também aparece na busca.
    """

    parsed = urlparse(tutorial.url)
    path_parts = [part for part in parsed.path.split("/") if part]

    video_key = ""

    if tutorial.platform == "youtube":
        if parsed.hostname in {"youtu.be", "www.youtu.be"}:
            video_key = path_parts[0] if path_parts else ""

        else:
            video_key = parse_qs(parsed.query).get("v", [""])[0]

    elif tutorial.platform == "instagram":
        for marker in ("reel", "reels", "p", "tv"):
            if marker in path_parts:
                position = path_parts.index(marker)

                if position + 1 < len(path_parts):
                    video_key = path_parts[position + 1]

                break

    elif tutorial.platform == "tiktok":
        if "video" in path_parts:
            position = path_parts.index("video")

            if position + 1 < len(path_parts):
                video_key = path_parts[position + 1]

    # Fallback para links cujo identificador não foi reconhecido.
    if not video_key:
        video_key = sha256(tutorial.url.encode("utf-8")).hexdigest()

    return MakeupTutorialRead(
        id=tutorial.id,
        platform=tutorial.platform,
        video_key=video_key,
        title=tutorial.title,
        creator=tutorial.creator,
        url=tutorial.url,
        thumbnail_url=None,
        duration_seconds=tutorial.duration_seconds,
        published_at=None,
        language=tutorial.language,
        difficulty=tutorial.difficulty,
        step_by_step_requested=bool(tutorial.step_by_step),
        source="user_saved",
    )


def _matches_duration(
    duration_seconds: int | None,
    duration_filter: str,
) -> bool:
    """Aplica os mesmos grupos de duração aos links salvos."""

    if duration_filter == "any":
        return True

    # Sem duração cadastrada, não inventamos uma correspondência.
    if duration_seconds is None:
        return False

    if duration_filter == "short":
        return duration_seconds < 240

    if duration_filter == "medium":
        return 240 <= duration_seconds <= 1200

    if duration_filter == "long":
        return duration_seconds > 1200

    return False


def _attach_saved_tutorials(
    db: Session,
    *,
    profile_id: UUID,
    levels: list[MakeupLevelRead],
    language: str,
    duration: str,
    difficulty: str,
    step_by_step: bool,
) -> None:
    """Integra links salvos às recomendações e aplica os feedbacks."""

    saved = []
    skip = 0
    page_size = 100

    # Recupera os links salvos do perfil, respeitando a paginação.
    while True:
        items, total = makeup_repository.list_saved_tutorials(
            db,
            profile_id=profile_id,
            skip=skip,
            limit=page_size,
        )

        saved.extend(items)

        if len(items) < page_size or len(saved) >= total:
            break

        skip += page_size

    # Mantém somente links do Instagram e TikTok que correspondem
    # aos filtros selecionados na recomendação.
    saved = [
        item
        for item in saved
        if item.platform in {"instagram", "tiktok"}
        and item.language == language
        and _matches_duration(item.duration_seconds, duration)
        and (difficulty == "any" or item.difficulty == difficulty)
        and (not step_by_step or item.step_by_step is True)
    ]

    saved_tutorials = [_saved_tutorial_to_read(item) for item in saved]

    # Recupera o feedback dos tutoriais do YouTube e dos links salvos.
    feedback_by_platform = {}

    for platform in ("youtube", "instagram", "tiktok"):
        feedback_by_platform[platform] = makeup_repository.get_feedback_map(
            db,
            profile_id=profile_id,
            platform=platform,
            video_keys=[
                tutorial.video_key
                for level in levels
                for tutorial in level.tutorials
                if tutorial.platform == platform
            ]
            + [
                sha256(item.url.encode("utf-8")).hexdigest()
                for item in saved
                if item.platform == platform
            ],
        )

    for level in levels:
        filtered_tutorials = []

        # Filtra os tutoriais encontrados pelo YouTube.
        for tutorial in level.tutorials:
            feedback = feedback_by_platform.get(
                tutorial.platform,
                {},
            ).get(tutorial.video_key)

            if feedback in {"unavailable", "inappropriate"}:
                continue

            tutorial.feedback = feedback
            filtered_tutorials.append(tutorial)

        # Adiciona os links salvos que passaram pelos filtros.
        for tutorial in saved_tutorials:
            feedback = feedback_by_platform.get(
                tutorial.platform,
                {},
            ).get(tutorial.video_key)

            if feedback in {"unavailable", "inappropriate"}:
                continue

            # Cria uma cópia para que cada nível tenha seu próprio objeto.
            tutorial_copy = tutorial.model_copy(update={"feedback": feedback})

            filtered_tutorials.append(tutorial_copy)

        level.tutorials = filtered_tutorials


def get_makeup_recommendation(
    db: Session,
    *,
    profile: Profile,
    outfit_id: UUID,
    language: str = "pt",
    duration: str = "any",
    difficulty: str = "any",
    step_by_step: bool = True,
) -> dict:
    """
    Gera duas recomendações de maquiagem para um look.

    A consulta do look sempre exige o profile_id autenticado,
    evitando acesso a looks de outras pessoas.
    """

    statement = (
        select(Outfit)
        .where(
            Outfit.id == outfit_id,
            Outfit.profile_id == profile.id,
        )
        .options(selectinload(Outfit.items).selectinload(OutfitItem.garment))
    )

    outfit = db.scalar(statement)

    if outfit is None:
        raise MakeupOutfitNotFoundError("Look não encontrado.")

    preferences = _get_makeup_preferences(profile)
    owned_products = _get_owned_makeup(db, profile.id)

    outfit_colors = _get_outfit_colors(outfit)

    colors = _get_color_suggestions(
        preferences,
        outfit_colors,
    )

    style = _get_style_context(
        outfit,
        preferences,
    )

    occasion = (outfit.occasion or "dia a dia").strip()

    simple_query = f"maquiagem simples {occasion} estilo {style}"

    elaborate_query = f"maquiagem elaborada {occasion} estilo {style}"

    simple = _build_simple_level(
        products=owned_products,
        colors=colors,
        style=style,
        query=simple_query,
        language=language,
        duration=duration,
        difficulty="beginner" if difficulty == "any" else difficulty,
        step_by_step=step_by_step,
        db=db,
    )

    elaborate = _build_elaborate_level(
        products=owned_products,
        colors=colors,
        style=style,
        query=elaborate_query,
        language=language,
        duration=duration,
        difficulty="advanced" if difficulty == "any" else difficulty,
        step_by_step=step_by_step,
        db=db,
    )

    notes = [
        "As sugestões são referências de estilo, não regras obrigatórias.",
        "A paleta sugerida não determina quais cores você pode ou não usar.",
        "Os produtos cadastrados como disponíveis foram considerados nas alternativas.",
    ]

    if not outfit_colors:
        notes.append(
            "O look não possui cores cadastradas suficientes para "
            "personalizar a combinação cromática."
        )

    # Integra os links salvos e aplica os feedbacks da usuária
    # aos tutoriais do YouTube, Instagram e TikTok.
    _attach_saved_tutorials(
        db,
        profile_id=profile.id,
        levels=[simple, elaborate],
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
        "notes": notes,
        "disclaimer": (
            "As sugestões são referências gerais de maquiagem. "
            "Adapte os produtos e as técnicas às suas preferências. "
            "Confira as instruções dos fabricantes e interrompa o uso "
            "de qualquer produto que provoque irritação."
        ),
    }
