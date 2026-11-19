"""
A1. Тесты на две корзины состояния.

Единственный класс багов в этой игре, который не видно глазами: что-то
тихо пережило откат или тихо сбросилось. Незапертая дверь, уцелевшая через
петлю, делает игру проходимой с первого раза — и ты об этом не узнаешь,
пока кто-нибудь не скажет, что неинтересно.

Первый тест ловит забывчивость: добавил поле, не подумал про откат — красный.
Остальные проверяют, что откат делает ровно то, что обещал.
"""

from __future__ import annotations

import pytest

from game.loop import restore, snapshot
from game.models import GameState, Mirror, MirrorState, load_world

# ---------------------------------------------------------------------------
# Классификация полей.
#
# Каждое поле модели попадает ровно в одну группу. Это не красота, а страж:
# тест сверяет списки с реальными полями, и новое поле без решения о том,
# что с ним делает откат, роняет сборку.
# ---------------------------------------------------------------------------

STATE_STATIC = {"zone_id", "zone_name", "locations"}
STATE_PERSISTS = {"loop_count"}
STATE_RESETS = {"light", "flags", "mirrors", "player", "dark_rooms",
                "items", "npcs"}

MIRROR_STATIC = {"id", "name", "location", "covers", "coverable", "base_risk", "notes"}
MIRROR_PERSISTS = {"state"}
MIRROR_RESETS = {"covered", "removed"}


def test_every_state_field_is_classified():
    assert set(GameState.model_fields) == STATE_STATIC | STATE_PERSISTS | STATE_RESETS


def test_every_mirror_field_is_classified():
    assert set(Mirror.model_fields) == MIRROR_STATIC | MIRROR_PERSISTS | MIRROR_RESETS


def test_groups_do_not_overlap():
    assert not (STATE_PERSISTS & STATE_RESETS)
    assert not (MIRROR_PERSISTS & MIRROR_RESETS)


# ---------------------------------------------------------------------------
# Поведение отката
# ---------------------------------------------------------------------------


@pytest.fixture
def world() -> GameState:
    return load_world()


def _wreck(state: GameState) -> None:
    """Сломать всё, что в принципе можно сломать за один виток."""
    state.mirrors["bedroom_tall_mirror"].state = MirrorState.SHATTERED
    state.mirrors["chandelier"].covered = True
    state.player.abilities["wis"] = 7
    state.player.location = "bedroom"
    state.items["painting"].held_by = "player"
    state.flags.add("took_painting")


def test_shards_survive_the_rewind(world):
    snap = snapshot(world)
    _wreck(world)
    after = restore(snap, world)
    assert after.mirrors["bedroom_tall_mirror"].state is MirrorState.SHATTERED


def test_lost_wisdom_does_not_come_back(world):
    snap = snapshot(world)
    _wreck(world)
    after = restore(snap, world)
    assert after.player.abilities["wis"] == 7


def test_covers_fall_off_again(world):
    snap = snapshot(world)
    _wreck(world)
    after = restore(snap, world)
    assert after.mirrors["chandelier"].covered is False


def test_player_and_inventory_reset(world):
    snap = snapshot(world)
    _wreck(world)
    after = restore(snap, world)
    assert after.player.location == "entrance_hall"
    # Руки не пустые: стартовое снаряжение было при игроке и в момент
    # касания, сбрасывается именно добытое после. Сверяемся со снимком,
    # а не со списком предметов: список — это контент, он меняется, и
    # добавление кинжалов в мир не должно ронять тест про петлю.
    assert "painting" not in after.held()
    assert set(after.held()) == set(snap.state.held())
    assert "took_painting" not in after.flags


def test_loop_counter_grows(world):
    """Ловушка порядка: инкремент после переноса, иначе счётчик приедет
    из снимка и навсегда останется нулём."""
    snap = snapshot(world)
    state = world
    for expected in (1, 2, 3):
        state = restore(snap, state)
        assert state.loop_count == expected


def test_snapshot_is_a_deep_copy(world):
    """Без deep=True снимок и живой мир делили бы одни объекты, и первый же
    ход испортил бы снимок — откат возвращал бы туда, откуда откатывались."""
    snap = snapshot(world)
    world.mirrors["chandelier"].state = MirrorState.SHATTERED
    world.items["painting"].held_by = "player"
    assert snap.state.mirrors["chandelier"].state is MirrorState.INTACT
    assert "painting" not in snap.state.held()
