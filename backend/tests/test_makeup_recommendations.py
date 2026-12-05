from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.services import makeup_recommendation_service


def test_recommendation_requires_an_outfit():
    """Um look inexistente não pode gerar uma recomendação."""

    profile = SimpleNamespace(
        id=uuid4(),
        preferences={},
    )

    db = SimpleNamespace(
        scalar=lambda statement: None,
    )

    with pytest.raises(makeup_recommendation_service.MakeupOutfitNotFoundError):
        makeup_recommendation_service.get_makeup_recommendation(
            db,
            profile=profile,
            outfit_id=uuid4(),
        )


def test_recommendation_generates_two_levels(monkeypatch):
    """O motor deve devolver uma opção simples e outra elaborada."""

    outfit_id = uuid4()

    outfit = SimpleNamespace(
        id=outfit_id,
        profile_id=uuid4(),
        occasion="jantar",
        formality=2,
        items=[],
    )

    profile = SimpleNamespace(
        id=outfit.profile_id,
        preferences={},
    )

    db = SimpleNamespace(
        scalar=lambda statement: outfit,
    )

    monkeypatch.setattr(
        makeup_recommendation_service,
        "_get_owned_makeup",
        lambda db, profile_id: [],
    )

    def fake_search(
        db,
        *,
        query,
        language,
        duration,
        difficulty,
        step_by_step,
        max_results,
    ):
        return {
            "query": query,
            "platform": "youtube",
            "results": [],
            "search_url": ("https://www.youtube.com/results?search_query=makeup"),
            "cached": False,
            "warning": None,
        }

    monkeypatch.setattr(
        makeup_recommendation_service.makeup_tutorial_service,
        "search_tutorials",
        fake_search,
    )

    monkeypatch.setattr(
        makeup_recommendation_service.makeup_repository,
        "get_feedback_map",
        lambda *args, **kwargs: {},
    )

    monkeypatch.setattr(
        makeup_recommendation_service.makeup_repository,
        "list_saved_tutorials",
        lambda *args, **kwargs: ([], 0),
    )

    result = makeup_recommendation_service.get_makeup_recommendation(
        db,
        profile=profile,
        outfit_id=outfit_id,
    )

    assert result["outfit_id"] == outfit_id

    assert result["simple"].level == "simple"
    assert result["simple"].difficulty == "beginner"

    assert result["elaborate"].level == "elaborate"
    assert result["elaborate"].difficulty == "advanced"

    assert result["simple"].steps
    assert result["elaborate"].steps

    assert result["simple"].products
    assert result["elaborate"].products


def test_recommendation_does_not_assume_personal_colors():
    """Sem preferências, a recomendação deve usar sugestões neutras."""

    preferences = {}

    colors = makeup_recommendation_service._get_color_suggestions(
        preferences,
        [],
    )

    assert colors
    assert "tons neutros" in colors


def test_declared_color_preferences_have_priority():
    """As cores declaradas pela usuária têm prioridade."""

    preferences = {
        "preferred_colors": [
            "vinho",
            "marrom",
        ]
    }

    colors = makeup_recommendation_service._get_color_suggestions(
        preferences,
        ["azul"],
    )

    assert colors == ["vinho", "marrom"]


def test_style_uses_declared_preference():
    """O estilo declarado deve ter prioridade sobre a ocasião."""

    outfit = SimpleNamespace(
        occasion="casamento",
        formality=4,
    )

    preferences = {
        "preferred_style": "romântico",
    }

    result = makeup_recommendation_service._get_style_context(
        outfit,
        preferences,
    )

    assert result == "romântico"


def test_style_falls_back_to_formality():
    """Sem estilo informado, a formalidade ajuda a escolher o contexto."""

    outfit = SimpleNamespace(
        occasion="evento",
        formality=4,
    )

    result = makeup_recommendation_service._get_style_context(
        outfit,
        {},
    )

    assert result == "elegante"


def test_style_falls_back_to_versatile():
    """Looks sem ocasião formal recebem uma sugestão versátil."""

    outfit = SimpleNamespace(
        occasion="dia a dia",
        formality=1,
    )

    result = makeup_recommendation_service._get_style_context(
        outfit,
        {},
    )

    assert result == "natural e versátil"
