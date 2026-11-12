"""
Правила временной петли: что переживает откат и как он делается.

Список переносимого лежит здесь же, рядом с кодом, который его применяет.
Держать их в разных файлах нельзя: они обязаны меняться синхронно, а это
ровно тот класс ошибок, который в этой игре не видно глазами.

Переформулировка, которая всё упрощает: откат — это НЕ «сбросить в начало»,
а «восстановить снимок момента касания и перенести поверх него то немногое,
что накопилось». Тогда флаг touched_painting остаётся включённым сам собой:
он уже есть в снимке.
"""

from __future__ import annotations

from pydantic import BaseModel

from game.models import GameState, MirrorState

# ---------------------------------------------------------------------------
# Что переживает откат.
#
# Единственный список, который обязан быть верным. Всё, чего здесь нет,
# возвращается к состоянию на момент касания картины.
#
# Память Торетеля отдельным пунктом не нужна: он помнит всё, а какие реплики
# ему доступны, решает номер витка. Понадобится хранить что-то сверх —
# добавлять и сюда, и в carry_over().
# ---------------------------------------------------------------------------

CARRIED_OVER: tuple[str, ...] = (
    "loop_count",                       # счётчик витков
    "mirrors[*].state",                 # трещины и осколки
    "player.abilities['wis']",          # потерянная Мудрость не возвращается
)


class LoopSnapshot(BaseModel):
    """Мир в момент касания картины.

    Отдельная модель, а не голый GameState, чтобы было видно намерение
    и чтобы позже можно было добавить метаданные (когда снят, на каком витке)
    не ломая сигнатуры.
    """

    state: GameState


def snapshot(state: GameState) -> LoopSnapshot:
    """Снять снимок. Вызывается один раз, в момент касания картины.

    Копия ГЛУБОКАЯ — обязательно. Без deep=True снимок и живое состояние
    делили бы одни и те же вложенные объекты, первый же ход испортил бы
    снимок, и откат возвращал бы ровно туда, откуда откатывались.
    """
    return LoopSnapshot(state=state.model_copy(deep=True))


def carry_over(src: GameState, dst: GameState) -> None:
    """Перенести из текущего состояния в восстановленное то, что переживает откат.

    Три пункта из CARRIED_OVER, по одному явному присваиванию. Меняет dst
    на месте, ничего не возвращает.

    Универсального обходчика путей здесь нет намеренно: пункты разной формы —
    скаляр, поле внутри словаря сущностей, ключ в словаре характеристик, —
    и три явные строки читаются и тестируются лучше любого обобщения.
    """
    # 1. счётчик витков
    dst.loop_count = src.loop_count

    # 2. трещины и осколки: один и тот же id — одно зеркало в двух версиях мира
    for mirror_id, mirror in dst.mirrors.items():
        if mirror_id in src.mirrors:
            mirror.state = src.mirrors[mirror_id].state

    # 3. Мудрость. Не отдельное поле, а ключ внутри словаря характеристик —
    #    поэтому квадратные скобки, а не точка.
    dst.player.abilities["wis"] = src.player.abilities["wis"]


def restore(snap: LoopSnapshot, current: GameState) -> GameState:
    """Откатить петлю: вернуться к моменту касания, сохранив накопленное.

    Порядок шагов важен: перенос раньше инкремента. Наоборот — счётчик
    приедет из снимка и никогда не вырастет, а игра будет вечно считать,
    что идёт первый виток.
    """
    fresh = snap.state.model_copy(deep=True)
    carry_over(current, fresh)
    fresh.loop_count += 1
    return fresh


# ---------------------------------------------------------------------------
# D2. Эскалация: чем оплачивается каждый откат
# ---------------------------------------------------------------------------


def degrade_mirrors(state: GameState, caught_in: str, next_loop: int,
                    cap_loop: int) -> list[str]:
    """Артефакт обязан что-то забирать за силу. Сергей мёртв, влиять
    осталось только на зеркала — и он платит теми, что тебя увидели.

    Причинно это приятно: ты сам дал ему больше глаз ровно там, где ошибся.
    После потолка новых осколков нет — дальше платит уже твой рассудок.
    """
    if next_loop > cap_loop:
        return []

    events = []
    for mirror in state.mirrors.values():
        if caught_in not in mirror.covers:
            continue
        if mirror.state is MirrorState.INTACT:
            mirror.state = MirrorState.CRACKED
            events.append(f"cracked:{mirror.id}")
        elif mirror.state is MirrorState.CRACKED:
            mirror.state = MirrorState.SHATTERED
            events.append(f"shattered:{mirror.id}")
    return events


def drain_wisdom(state: GameState, next_loop: int,
                 drain_from: int, per_loop: int) -> list[str]:
    """После потолка осколков петля начинает брать рассудок.

    Мудрость — это Восприятие, то есть заметить зеркало раньше, чем
    посмотришь. Поэтому каждая потеря делает следующий провал вероятнее:
    спираль затягивается сама.
    """
    if next_loop < drain_from:
        return []
    before = state.player.abilities["wis"]
    state.player.abilities["wis"] = max(0, before - per_loop)
    after = state.player.abilities["wis"]
    return [f"wisdom:{before}->{after}"] if after != before else []


if __name__ == "__main__":
    # Грубая проверка руками: сломать всё что можно, откатить, посмотреть.
    from game.models import MirrorState, load_world

    live = load_world()
    snap = snapshot(live)

    live.mirrors["bedroom_tall_mirror"].state = MirrorState.SHATTERED
    live.mirrors["chandelier"].covered = True
    live.player.abilities["wis"] = 7
    live.player.location = "bedroom"
    live.items["painting"].held_by = "player"
    live.flags.add("touched_painting")

    after = restore(snap, live)

    print("                     before    after     expected")
    rows = [
        ("bedroom mirror", live.mirrors["bedroom_tall_mirror"].state.value,
         after.mirrors["bedroom_tall_mirror"].state.value, "shattered (carried)"),
        ("chandelier covered", live.mirrors["chandelier"].covered,
         after.mirrors["chandelier"].covered, "False (reset)"),
        ("Wisdom", live.player.abilities["wis"],
         after.player.abilities["wis"], "7 (carried)"),
        ("room", live.player.location, after.player.location,
         "entrance_hall (reset)"),
        ("portrait in hands", "painting" in live.held(),
         "painting" in after.held(), "False (reset)"),
        ("loop", live.loop_count, after.loop_count, "1 (increment)"),
    ]
    for name, was, now, want in rows:
        print(f"  {name:20} {str(was):9} {str(now):9} {want}")
