from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.services.contextual_outfit_generator import (
    MAX_BASE_COMBINATIONS,
    ContextualOutfitError,
    _build_base_combinations,
    _warmth_target,
    generate_recommendation,
)


def make_garment(
    category: str,
    *,
    color: str = "black",
    warmth: int = 2,
    favorite: bool = False,
    occasions: list[str] | None = None,
    seasons: list[str] | None = None,
    formality: int | None = 2,
):
    """Cria uma peça simples para testar o algoritmo sem banco de dados."""

    return SimpleNamespace(
        id=uuid4(),
        category=category,
        status="available",
        occasion_tags=occasions or [],
        season_tags=seasons or [],
        formality=formality,
        primary_color=color,
        colors=[],
        fit_preference="regular",
        warmth_level=warmth,
        is_favorite=favorite,
    )


def test_generates_a_complete_outfit():
    garments = [
        make_garment("tops"),
        make_garment("bottoms"),
        make_garment("shoes"),
    ]

    combination, signature, score, reasons = generate_recommendation(
        garments=garments,
        used_signatures=set(),
        preferences={},
        weather={"temperature": 25},
    )

    assert len(combination) == 3
    assert signature
    assert 0 <= score <= 100
    assert {role for _, role in combination} == {
        "top",
        "bottom",
        "shoes",
    }
    assert isinstance(reasons, list)


def test_respects_preferred_colors():
    preferred_outfit = [
        make_garment("tops", color="blue"),
        make_garment("bottoms", color="black"),
        make_garment("shoes", color="black"),
    ]

    ordinary_outfit = [
        make_garment("tops", color="green"),
        make_garment("bottoms", color="black"),
        make_garment("shoes", color="black"),
    ]

    preferred_result = generate_recommendation(
        garments=preferred_outfit,
        used_signatures=set(),
        preferences={"preferred_colors": ["blue"]},
        weather={"temperature": 25},
    )

    ordinary_result = generate_recommendation(
        garments=ordinary_outfit,
        used_signatures=set(),
        preferences={"preferred_colors": ["blue"]},
        weather={"temperature": 25},
    )

    assert preferred_result[2] > ordinary_result[2]


def test_respects_preferred_occasions():
    preferred_outfit = [
        make_garment("tops", occasions=["work"]),
        make_garment("bottoms"),
        make_garment("shoes"),
    ]

    ordinary_outfit = [
        make_garment("tops", occasions=["party"]),
        make_garment("bottoms"),
        make_garment("shoes"),
    ]

    preferred_result = generate_recommendation(
        garments=preferred_outfit,
        used_signatures=set(),
        preferences={"occasions": ["work"]},
        weather={"temperature": 25},
    )

    ordinary_result = generate_recommendation(
        garments=ordinary_outfit,
        used_signatures=set(),
        preferences={"occasions": ["work"]},
        weather={"temperature": 25},
    )

    assert preferred_result[2] > ordinary_result[2]
    assert "Considera suas ocasiões preferidas." in preferred_result[3]


def test_respects_preferred_seasons():
    preferred_outfit = [
        make_garment("tops", seasons=["summer"]),
        make_garment("bottoms"),
        make_garment("shoes"),
    ]

    ordinary_outfit = [
        make_garment("tops", seasons=["winter"]),
        make_garment("bottoms"),
        make_garment("shoes"),
    ]

    preferred_result = generate_recommendation(
        garments=preferred_outfit,
        used_signatures=set(),
        preferences={"seasons": ["summer"]},
        weather={"temperature": 25},
    )

    ordinary_result = generate_recommendation(
        garments=ordinary_outfit,
        used_signatures=set(),
        preferences={"seasons": ["summer"]},
        weather={"temperature": 25},
    )

    assert preferred_result[2] > ordinary_result[2]
    assert "Considera suas estações preferidas." in preferred_result[3]


def test_does_not_repeat_used_combination():
    garments = [
        make_garment("tops"),
        make_garment("bottoms"),
        make_garment("shoes"),
    ]

    first_result = generate_recommendation(
        garments=garments,
        used_signatures=set(),
        preferences={},
        weather={"temperature": 25},
    )

    with pytest.raises(ContextualOutfitError):
        generate_recommendation(
            garments=garments,
            used_signatures={first_result[1]},
            preferences={},
            weather={"temperature": 25},
        )


def test_requires_shoes():
    garments = [
        make_garment("tops"),
        make_garment("bottoms"),
    ]

    with pytest.raises(ContextualOutfitError):
        generate_recommendation(
            garments=garments,
            used_signatures=set(),
            preferences={},
            weather={"temperature": 25},
        )


def test_filters_by_occasion():
    top = make_garment("tops", occasions=["work"])
    bottom = make_garment("bottoms")
    shoe = make_garment("shoes")

    with pytest.raises(ContextualOutfitError):
        generate_recommendation(
            garments=[top, bottom, shoe],
            used_signatures=set(),
            preferences={},
            weather={"temperature": 25},
            occasion="party",
        )


def test_avoided_colors_reduce_score():
    garments = [
        make_garment("tops", color="red"),
        make_garment("bottoms", color="black"),
        make_garment("shoes", color="black"),
    ]

    ordinary = generate_recommendation(
        garments=garments,
        used_signatures=set(),
        preferences={},
        weather={"temperature": 25},
    )

    avoided = generate_recommendation(
        garments=garments,
        used_signatures=set(),
        preferences={"avoided_colors": ["red"]},
        weather={"temperature": 25},
    )

    assert avoided[2] < ordinary[2]


@pytest.mark.parametrize(
    ("temperature", "expected"),
    [
        (11.9, 5),
        (12, 4),
        (17.9, 4),
        (18, 3),
        (23.9, 3),
        (24, 2),
        (28.9, 2),
        (29, 1),
    ],
)
def test_warmth_target_thresholds(temperature, expected):
    assert _warmth_target(temperature) == expected


def test_context_filters_allow_missing_metadata_and_exclude_mismatches():
    garments = [
        make_garment("tops", occasions=["work"], seasons=["winter"]),
        make_garment("bottoms", occasions=[], seasons=[]),
        make_garment("shoes", occasions=["party"], seasons=["summer"]),
        make_garment("shoes", occasions=["work"], seasons=["winter"]),
    ]

    combination, *_ = generate_recommendation(
        garments=garments,
        used_signatures=set(),
        preferences={},
        weather={},
        occasion="work",
        season="winter",
    )

    assert {garment.category for garment, _ in combination} == {"tops", "bottoms", "shoes"}
    assert all(garment.occasion_tags != ["party"] for garment, _ in combination)


def test_context_filter_excludes_formality_difference_over_one_level():
    mismatched_top = make_garment("tops", formality=1)
    matching_top = make_garment("tops", formality=4)
    garments = [
        mismatched_top,
        matching_top,
        make_garment("bottoms", formality=4),
        make_garment("shoes", formality=4),
    ]

    combination, *_ = generate_recommendation(
        garments=garments,
        used_signatures=set(),
        preferences={},
        weather={},
        formality=4,
    )

    assert mismatched_top not in [garment for garment, _ in combination]


def test_generates_one_piece_outfit_and_selects_optional_categories():
    garments = [
        make_garment("one_piece"),
        make_garment("shoes"),
        make_garment("bags"),
        make_garment("accessories"),
        make_garment("jewelry"),
        make_garment("hair_accessories"),
    ]

    combination, *_ = generate_recommendation(
        garments=garments,
        used_signatures=set(),
        preferences={},
        weather={},
    )

    assert {role for _, role in combination} == {
        "one_piece",
        "shoes",
        "bag",
        "accessory",
        "jewelry",
        "hair_accessory",
    }


def test_base_combinations_respect_the_configured_cap():
    garments = (
        [make_garment("tops") for _ in range(18)]
        + [make_garment("bottoms") for _ in range(18)]
        + [make_garment("shoes") for _ in range(16)]
        + [make_garment("one_piece") for _ in range(3)]
    )

    combinations = _build_base_combinations(garments)

    assert len(combinations) == MAX_BASE_COMBINATIONS


def test_reasons_include_preferences_weather_and_favorite_status():
    garments = [
        make_garment(
            "tops",
            color=" blue ",
            warmth=5,
            favorite=True,
            occasions=["work"],
            seasons=["winter"],
            formality=4,
        ),
        make_garment("bottoms", formality=4),
        make_garment("shoes", formality=4),
    ]
    garments[0].colors = ["blue", " "]
    garments[0].fit_preference = "loose"

    result = generate_recommendation(
        garments=garments,
        used_signatures=set(),
        preferences={
            "preferred_colors": ["blue"],
            "avoided_colors": ["blue"],
            "occasions": ["work"],
            "seasons": ["winter"],
            "fit_preferences": ["loose"],
            "formality_levels": ["formal"],
        },
        weather={
            "temperature": 10,
            "precipitation_probability": 60,
        },
        occasion="work",
        season="winter",
        formality=4,
    )

    reasons = result[3]
    assert "Inclui uma das suas cores preferidas." in reasons
    assert "Inclui uma cor que você marcou como evitada." in reasons
    assert "Considera suas ocasiões preferidas." in reasons
    assert "Considera suas estações preferidas." in reasons
    assert "Considera sua preferência de caimento." in reasons
    assert "Está alinhada à formalidade que você prefere." in reasons
    assert "Inclui uma peça marcada como favorita." in reasons
    assert "Considera a temperatura mais baixa." in reasons
    assert "Há possibilidade de chuva. Considere levar um guarda-chuva." in reasons


def test_neutral_recommendation_uses_fallback_reason():
    garments = [
        make_garment("tops", color=" "),
        make_garment("bottoms", color=" "),
        make_garment("shoes", color=" "),
    ]

    result = generate_recommendation(
        garments=garments,
        used_signatures=set(),
        preferences={},
        weather={},
    )

    assert result[3] == ["Combinação compatível com as peças disponíveis."]


def test_recommendation_explains_high_temperature():
    garments = [
        make_garment("tops"),
        make_garment("bottoms"),
        make_garment("shoes"),
    ]

    result = generate_recommendation(
        garments=garments,
        used_signatures=set(),
        preferences={},
        weather={"temperature": 29},
    )

    assert "Considera a temperatura elevada." in result[3]


def test_shoes_without_complete_base_categories_cannot_form_outfit():
    garments = [make_garment("shoes")]

    with pytest.raises(ContextualOutfitError, match="peças suficientes"):
        generate_recommendation(
            garments=garments,
            used_signatures=set(),
            preferences={},
            weather={},
        )


def test_score_is_clamped_at_zero_and_one_hundred():
    categories = [
        "tops",
        "bottoms",
        "shoes",
        "bags",
        "accessories",
        "jewelry",
        "hair_accessories",
    ]
    garments = [
        make_garment(
            category,
            color="blue",
            warmth=5,
            favorite=True,
            occasions=["work"],
            seasons=["winter"],
            formality=2,
        )
        for category in categories
    ]
    for garment in garments:
        garment.fit_preference = "regular"

    high_score = generate_recommendation(
        garments=garments,
        used_signatures=set(),
        preferences={
            "preferred_colors": ["blue"],
            "occasions": ["work"],
            "seasons": ["winter"],
            "fit_preferences": ["regular"],
            "formality_levels": ["casual"],
        },
        weather={"temperature": 10},
    )
    assert high_score[2] == 100
    assert len(high_score[3]) == len(set(high_score[3]))

    low_score = generate_recommendation(
        garments=[make_garment(category, color="red") for category in categories],
        used_signatures=set(),
        preferences={"avoided_colors": ["red"]},
        weather={},
    )
    assert low_score[2] == 0
