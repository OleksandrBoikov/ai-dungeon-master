"""D1–D3: сцены, концовки, нажим, эскалация."""

from __future__ import annotations

import random

import pytest

from game.engine import Engine
from game.loop import degrade_mirrors, drain_wisdom
from game.models import MirrorState, load_world
from game.story import load_story


@pytest.fixture
def eng() -> Engine:
    return Engine(rng=random.Random(5))


# --- D1: сцены --------------------------------------------------------------


def test_first_beat_is_arrival(eng):
    assert eng.story.active_beat(eng.state).id == "b1_arrival"


def test_touching_the_painting_moves_the_story_on(eng):
    eng.state.player.location = "bedroom"
    eng.take("take", item="portrait")
    assert "touched_painting" in eng.state.flags
    assert eng.story.active_beat(eng.state).id == "b4_escape"


def test_unknown_condition_is_an_error_not_a_silent_false():
    """Опечатка в story.yaml обязана падать, а не тихо не выполняться."""
    from game.story import check_condition
    with pytest.raises(ValueError):
        check_condition(load_world(), {"flagg": "typo"})


# --- концовки ---------------------------------------------------------------


def test_leaving_with_the_painting_wins(eng):
    eng.state.items["painting"].held_by = "player"
    eng.state.player.location = "outside"
    assert eng.story.reached_ending(eng.state).id == "escaped"


def test_leaving_without_it_is_a_different_ending(eng):
    eng.state.player.location = "outside"
    assert eng.story.reached_ending(eng.state).id == "escaped_empty_handed"


def test_the_loops_run_out(eng):
    eng.state.loop_count = eng.story.tuning.death_at_loop
    assert eng.story.reached_ending(eng.state).id == "madness"


# --- D2: эскалация ----------------------------------------------------------


def test_the_mirrors_that_saw_you_are_the_ones_that_break():
    """Причинно приятно: ты сам дал ему больше глаз там, где ошибся."""
    w = load_world()
    degrade_mirrors(w, "drawing_room", next_loop=1, cap_loop=5)
    assert w.mirrors["chandelier"].state is MirrorState.CRACKED
    assert w.mirrors["bedroom_tall_mirror"].state is MirrorState.INTACT


def test_shards_stop_at_the_cap():
    w = load_world()
    for loop in range(1, 9):
        degrade_mirrors(w, "drawing_room", next_loop=loop, cap_loop=5)
    assert w.mirrors["chandelier"].state is MirrorState.SHATTERED

    w2 = load_world()
    degrade_mirrors(w2, "drawing_room", next_loop=6, cap_loop=5)
    assert w2.mirrors["chandelier"].state is MirrorState.INTACT


def test_wisdom_drains_only_after_its_loop():
    w = load_world()
    assert drain_wisdom(w, 2, drain_from=3, per_loop=2) == []
    assert w.player.abilities["wis"] == 12
    drain_wisdom(w, 3, drain_from=3, per_loop=2)
    assert w.player.abilities["wis"] == 10


def test_wisdom_reaches_zero_right_before_death():
    """Сверка арифметики демо-настройки: 12 по двойке с третьего витка."""
    w = load_world()
    story = load_story()
    t = story.tuning
    for loop in range(1, t.death_at_loop):
        drain_wisdom(w, loop, t.wisdom_drain_from_loop, t.drain_per_loop)
    assert w.player.abilities["wis"] == 0


# --- D3: нажим --------------------------------------------------------------


def test_pressure_fires_when_the_scene_stops_moving(eng):
    assert eng.story.pressure_for("b2_explore", 1) is None
    assert eng.story.pressure_for("b2_explore", 5) is not None


# --- знание по виткам -------------------------------------------------------


def test_the_sage_cannot_leak_what_he_does_not_have_yet(eng):
    """Единственный надёжный способ хранить тайну — не класть её в контекст."""
    early = eng.story.knowledge_for(eng.state, "sage")
    eng.state.loop_count = 3
    late = eng.story.knowledge_for(eng.state, "sage")
    assert len(late) > len(early)
