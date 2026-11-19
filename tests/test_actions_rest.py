"""C2: остальные девять глаголов плюс четырнадцатый."""

from __future__ import annotations

import random

import pytest

from game.actions import (do_cut, do_extinguish, do_light, do_persuade,
                          do_remove_from_head, do_talk, do_uncover, do_unlock,
                          do_wear_on_head)
from game.models import GameState, MirrorState, Prop, load_world
from game.rules import reflection_check


@pytest.fixture
def world() -> GameState:
    return load_world()


def give(world, item_id):
    world.items[item_id].location = None
    world.items[item_id].held_by = "player"


# --- открыть зеркало --------------------------------------------------------


def test_uncovering_is_itself_dangerous(world):
    """Ты смотришь на то, что открываешь. Поэтому бросок тут же."""
    world.player.location = "bedroom"
    m = world.mirrors["bedroom_tall_mirror"]
    m.base_risk = 10
    out = do_uncover(world, "the full-length mirror", random.Random(3))
    assert out.ok and not m.covered
    assert out.check is not None


# --- голова -----------------------------------------------------------------


def test_cloth_on_the_head_stops_every_check(world):
    give(world, "cloth")
    assert do_wear_on_head(world, "cloth").ok
    assert world.player.blindfolded
    for m in world.mirrors.values():
        m.covered = False
        m.state = MirrorState.SHATTERED
    assert reflection_check(world, "drawing_room", random.Random(1)) is None


def test_rope_will_not_do(world):
    give(world, "rope")
    world.items["rope"].properties = {Prop.FLEXIBLE}
    out = do_wear_on_head(world, "rope")
    assert not out.ok and "see through" in out.what


def test_taking_it_off_looks_around_immediately(world):
    """Четырнадцатый глагол. Без него накрывшийся игрок слеп навсегда."""
    world.player.location = "drawing_room"
    give(world, "cloth")
    do_wear_on_head(world, "cloth")
    for m in world.mirrors.values():
        m.covered = False
        m.base_risk = 10
    out = do_remove_from_head(world, random.Random(3))
    assert out.ok and not world.player.blindfolded
    assert out.check is not None


# --- свет -------------------------------------------------------------------


def test_darkness_hides_the_reflections(world):
    world.player.location = "drawing_room"
    for m in world.mirrors.values():
        m.covered = False
    assert reflection_check(world, "drawing_room", random.Random(1)) is not None
    assert do_extinguish(world, "candles").ok
    assert reflection_check(world, "drawing_room", random.Random(1)) is None


def test_light_needs_an_actual_source(world):
    world.player.location = "drawing_room"
    do_extinguish(world, "candles")
    give(world, "rope")
    assert not do_light(world, "candles", "rope").ok
    give(world, "candles")
    assert do_light(world, "candles", "candles").ok
    assert "drawing_room" not in world.dark_rooms


# --- срезать ----------------------------------------------------------------


def test_the_player_starts_with_something_sharp(world):
    """Главное препятствие игры обязано быть проходимым тем, что дано.

    Люстру задумано срезать — и какое-то время это было невозможно:
    кинжалы существовали строкой в starting_equipment, а предмета
    со свойством SHARP в мире не было ни одного. Глагол cut не мог
    сработать никогда, а тест этого не ловил, потому что подставлял
    свойство руками.
    """
    sharp = [i for i in world.items.values()
             if Prop.SHARP in i.properties and i.held_by == "player"]
    assert sharp, "у игрока на старте нет ничего острого — cut недостижим"


def test_cutting_the_chandelier_down_helps_but_not_entirely(world):
    """Груда на полу всё ещё поблёскивает — просто смотрит в потолок."""
    world.player.location = "drawing_room"
    before = world.mirrors["chandelier"].active_risk

    out = do_cut(world, "chandelier", "daggers")
    after = world.mirrors["chandelier"].active_risk
    assert out.ok and 0 < after < before


def test_blunt_things_do_not_cut(world):
    world.player.location = "drawing_room"
    give(world, "rope")
    out = do_cut(world, "chandelier", "rope")
    assert not out.ok and "does not cut" in out.what


# --- замки ------------------------------------------------------------------


def test_unlock_without_tools_says_so(world):
    """Инструменты у плута с собой со старта — чтобы проверить ветку,
    их надо сначала отнять."""
    world.items["thieves_tools"].held_by = None
    out = do_unlock(world, "door", random.Random(1))
    assert not out.ok and "without tools" in out.what


def test_unlock_with_tools_finds_nothing_locked_in_the_slice(world):
    out = do_unlock(world, "door", random.Random(1))
    assert not out.ok and "nothing here to pick" in out.what


# --- разговор ---------------------------------------------------------------


def test_talk_hands_over_material_not_dialogue(world):
    """Движок выдаёт, что персонаж знает. Слова делает модель."""
    world.player.location = "library"
    out = do_talk(world, "Toretel", "what is going on here")
    assert out.ok
    assert "knows" in out.what and "never" in out.what


def test_cannot_talk_across_rooms(world):
    out = do_talk(world, "Toretel", "anything at all")
    assert not out.ok


def test_persuasion_moves_attitude_only_on_a_successful_roll(world):
    world.player.location = "library"
    sage = world.npcs["sage"]
    before = sage.attitude

    do_persuade(world, "Toretel", 25, random.Random(1))   # непроходимо
    assert sage.attitude == before

    do_persuade(world, "Toretel", 5, random.Random(1))    # почти гарантия
    assert sage.attitude > before
