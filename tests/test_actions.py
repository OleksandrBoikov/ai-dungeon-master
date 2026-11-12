"""C1: четыре глагола вертикального среза."""

from __future__ import annotations

import random

import pytest

from game.actions import do_cover, do_look, do_move, do_take
from game import strings as S
from game.models import GameState, MirrorState, Prop, load_world


@pytest.fixture
def world() -> GameState:
    return load_world()


def rng():
    return random.Random(11)


# --- пойти ------------------------------------------------------------------


def test_move_rejects_unknown_place(world):
    out = do_move(world, "the dungeon", rng())
    assert not out.ok and "goes by the name" in out.what


def test_move_rejects_unreachable_and_says_where_you_can_go(world):
    """Отказ обязан быть полезным: не «нельзя», а «отсюда ведут только туда-то»."""
    out = do_move(world, "bedroom", rng())
    assert not out.ok
    assert "corridor" in out.what.lower()
    assert world.player.location == "entrance_hall"


def test_move_changes_the_room(world):
    assert do_move(world, "corridor", rng()).ok
    assert world.player.location == "corridor"


def test_blindfolded_never_triggers_a_check(world):
    for m in world.mirrors.values():
        m.covered = False
        m.state = MirrorState.SHATTERED
    do_move(world, "corridor", rng())
    out = do_move(world, "drawing room", rng(), blindfolded=True)
    assert out.check is None and not out.rewind


def test_reflection_failure_asks_for_a_rewind_but_the_move_happened(world):
    """Провал отражения — не отказ в действии. Ты вошёл и увидел себя."""
    for m in world.mirrors.values():
        m.covered = False
        m.base_risk = 10
        m.state = MirrorState.SHATTERED
    do_move(world, "corridor", random.Random(3))
    out = do_move(world, "drawing room", random.Random(3))
    assert out.rewind and out.ok
    assert world.player.location == "drawing_room"


# --- осмотреть --------------------------------------------------------------


def test_look_around_lists_mirrors_and_items(world):
    out = do_look(world, "", rng())
    assert out.ok and "armour" in out.what.lower()


def test_hidden_thing_needs_a_check(world):
    """Письмо под подушкой — разница между взглядом и обыском."""
    world.player.location = "bedroom"
    bad = do_look(world, "letter", random.Random(20))   # низкий бросок
    good = do_look(world, "letter", random.Random(4))   # высокий
    assert bad.check is not None
    assert (bad.what == S.NOTHING_HIDDEN) != (good.what == bad.what)


def test_look_at_a_mirror_reports_its_state(world):
    world.player.location = "bedroom"
    world.mirrors["bedroom_tall_mirror"].state = MirrorState.CRACKED
    out = do_look(world, "the full-length mirror", rng())
    assert out.ok and "cracks" in out.what


def test_look_at_what_is_elsewhere_fails(world):
    out = do_look(world, "diary", rng())
    assert not out.ok


# --- взять ------------------------------------------------------------------


def test_take_moves_the_item_into_the_inventory(world):
    world.player.location = "storeroom"
    out = do_take(world, "cloth")
    assert out.ok
    assert "cloth" in world.held()
    assert world.items["cloth"].location is None


def test_cannot_take_from_another_room(world):
    out = do_take(world, "portrait")
    assert not out.ok


def test_cannot_take_what_is_attached(world):
    """Подпись на обороте холста не отделяется от холста."""
    world.player.location = "bedroom"
    out = do_take(world, "signature")
    assert not out.ok and "does not come away" in out.what


# --- накрыть ----------------------------------------------------------------


def test_cover_needs_the_right_properties_not_the_right_name(world):
    """Главная причина, по которой свойства важнее идентификаторов."""
    world.player.location = "bedroom"
    world.items["cloth"].location = None
    world.items["cloth"].held_by = "player"
    world.mirrors["bedroom_tall_mirror"].covered = False

    out = do_cover(world, "the full-length mirror", "cloth")
    assert out.ok and world.mirrors["bedroom_tall_mirror"].covered


def test_rope_is_flexible_but_not_opaque(world):
    world.player.location = "bedroom"
    world.items["rope"].held_by = "player"
    world.items["rope"].properties = {Prop.FLEXIBLE}
    world.mirrors["bedroom_tall_mirror"].covered = False

    out = do_cover(world, "the full-length mirror", "rope")
    assert not out.ok and "see through" in out.what


def test_the_chandelier_refuses_with_a_physical_reason(world):
    """Не «ты не можешь», а почему именно."""
    world.player.location = "drawing_room"
    world.items["cloth"].held_by = "player"

    out = do_cover(world, "chandelier", "cloth")
    assert not out.ok
    assert "too many surfaces" in out.what
