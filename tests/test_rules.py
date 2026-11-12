"""B1 и B2: броски и проверка на отражение."""

from __future__ import annotations

import random

import pytest

from game.models import GameState, MirrorState, load_world
from game.rules import ability_check, reflection_check, reflection_dc


@pytest.fixture
def world() -> GameState:
    return load_world()


def test_check_is_reproducible_with_a_seed():
    """Весь смысл того, что rng приходит аргументом."""
    a = ability_check(5, 15, random.Random(42))
    b = ability_check(5, 15, random.Random(42))
    assert (a.roll, a.success) == (b.roll, b.success)


def test_total_and_success():
    r = ability_check(3, 15, random.Random(1))
    assert r.total == r.roll + 3
    assert r.success == (r.total >= 15)


def test_same_state_same_seed_same_verdict(world):
    """Будущий эвал M5 в зародыше: проверка на отражение детерминирована."""
    first = reflection_check(world, "drawing_room", random.Random(7))
    second = reflection_check(world, "drawing_room", random.Random(7))
    assert first.roll == second.roll
    assert first.success == second.success


def test_no_check_when_blindfolded(world):
    """Накрыл голову — отражений для тебя не существует. Цена своя:
    по спирали вслепую не пройти."""
    assert reflection_check(world, "drawing_room", random.Random(1),
                            blindfolded=True) is None


def test_no_check_in_a_room_without_mirrors(world):
    """Кладовка — единственная безопасная комната в доме."""
    assert reflection_check(world, "storeroom", random.Random(1)) is None


def test_danger_grows_with_the_loops(world):
    """Осколки повышают сложность, и это главный двигатель напряжения."""
    easy = reflection_dc(world, "drawing_room")
    for mirror in world.mirrors.values():
        mirror.state = MirrorState.SHATTERED
    hard = reflection_dc(world, "drawing_room")
    assert hard > easy


def test_actions_move_the_difficulty(world):
    calm = reflection_dc(world, "corridor")
    assert reflection_dc(world, "corridor", ("running",)) > calm
    assert reflection_dc(world, "corridor", ("creeping",)) < calm


def test_covered_shards_are_still_dangerous(world):
    """B3: осколки высыпаются из-под ткани, накрывание гасит их наполовину."""
    m = world.mirrors["bedroom_tall_mirror"]
    m.state = MirrorState.SHATTERED
    m.covered = True
    assert m.active_risk > 0

    m.state = MirrorState.INTACT
    assert m.active_risk == 0


# --- смертельная спираль ----------------------------------------------------


def test_perception_is_computed_not_stored(world):
    """Мудрость 12 (+1), мастерство +2, экспертиза удваивает → +5."""
    assert world.player.skill_mod("Perception") == 5


def test_losing_wisdom_lowers_perception(world):
    """Вот ради чего модификатор не хранится. Без этого спираль —
    просто слова в дизайн-документе: цифра падает, а игре всё равно."""
    before = world.player.skill_mod("Perception")
    world.player.abilities["wis"] = 0
    after = world.player.skill_mod("Perception")
    assert after == before - 6          # +5 → −1
    assert after < 0


def test_the_spiral_tightens(world):
    """Каждая потеря рассудка делает следующий провал вероятнее."""
    from game.rules import reflection_dc
    for m in world.mirrors.values():
        m.covered = False
    dc = reflection_dc(world, "drawing_room")

    high = dc - world.player.skill_mod("Perception")
    world.player.abilities["wis"] = 4
    low = dc - world.player.skill_mod("Perception")
    assert low > high                   # нужен бросок выше при той же комнате
