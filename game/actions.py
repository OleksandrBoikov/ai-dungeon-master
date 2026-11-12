"""
C1. Вертикальный срез: четыре глагола целиком.

move · look · take · cover

Целиком значит четыре шага на каждый: действие приходит объектом →
проверяются предусловия по состоянию → меняется состояние → возвращается
результат. Остальные девять глаголов пишутся по этой же форме.

Текста для игрока здесь больше нет — он весь в game/strings.py. Этот файл
отвечает на вопрос «что происходит с миром», strings.py — «какими словами
об этом сказать».
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from game import strings as S
from game.models import GameState, Item, Prop
from game.rules import CheckResult, reflection_check


@dataclass(frozen=True)
class Outcome:
    """Что движок отвечает на одно действие.

    `ok=False` — действие не состоялось, и `what` объясняет почему.
    `rewind=True` — состоялось, но игрок поймал своё отражение: петля
    откатывается. Это отдельный флаг, а не провал: действие-то вышло.
    """

    ok: bool
    what: str
    check: CheckResult | None = None
    rewind: bool = False
    events: tuple[str, ...] = field(default_factory=tuple)


# ---------------------------------------------------------------------------
# Поиск сущностей по тому, что сказала модель
#
# Модель называет вещи словами, а не идентификаторами. Движок сам сводит
# слово к сущности и отказывает, если не нашёл, — так модель физически
# не может сослаться на то, чего в мире нет.
# ---------------------------------------------------------------------------


_PUNCT = ".,!?;:«»\"'()-—"

# Служебные слова. В русской версии их не было вовсе, и список не требовался;
# английскому он необходим. Без него «the bedroom» совпадало бы с «the door»
# по слову «the», и игрок, идущий в спальню, выходил бы на улицу.
STOPWORDS = frozenset({
    "the", "a", "an", "and", "of", "on", "in", "at", "to", "my", "your",
    "it", "is", "that", "this", "with",
})


def _clean(word: str) -> str:
    return word.casefold().strip(_PUNCT)


def _singular(word: str) -> str:
    """Грубая нормализация числа. Полноценный стеммер тут не нужен."""
    if word.endswith("'s"):
        word = word[:-2]
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith(("ses", "xes", "zes", "ches", "shes")):
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _same_word(a: str, b: str) -> bool:
    """Одно ли это слово с точностью до числа.

    Английский не склоняется с конца — ему достаточно свести единственное
    и множественное: mirror/mirrors, candle/candles, thieves'/thieves.
    Поэтому сравнение основ переменной длины, которое было нужно русскому
    («ткань»/«ткани» против «ковёр»/«корова»), здесь свелось к двум строкам.

    Зато появилась своя беда, которой у русского нет, — артикли. Её лечит
    STOPWORDS выше.
    """
    return _singular(a) == _singular(b)


def _score(needle: str, *haystack: str) -> int:
    """Насколько хорошо строка описывает эту сущность. 0 — никак.

    Не «нашли первое подходящее», а именно счёт: «the tall mirror» даёт
    два попадания по «The Full-Length Mirror» и одно по «Mirrors on the
    Corridor Bends». Без подсчёта побеждало бы то, что раньше лежит
    в словаре, — и игрок накрывал бы не то зеркало.
    """
    n = needle.strip().casefold()
    stems = [w for w in (_clean(w) for w in n.split())
             if len(w) > 2 and w not in STOPWORDS]
    best = 0
    for h in haystack:
        if not h:
            continue
        if n == h.casefold():
            return 99
        words = [_clean(w) for w in h.split()]
        hits = sum(1 for st in stems if any(_same_word(st, w) for w in words))
        best = max(best, hits)
    return best


def _best(candidates, name: str, here: str, fields, where):
    """Выбрать лучшего кандидата: сначала по счёту, потом по «а оно тут?».

    Второй критерий важнее, чем кажется: в доме два зеркала со словом
    «mirror» в названии, и то, что в твоей комнате, почти всегда и есть
    то, про которое ты говоришь.
    """
    best, best_key = None, (0, 0)
    for c in candidates:
        score = _score(name, *fields(c))
        if score == 0:
            continue
        key = (score, 1 if where(c) == here else 0)
        if key > best_key:
            best, best_key = c, key
    return best


def find_item(state: GameState, name: str) -> Item | None:
    return _best(state.items.values(), name, state.player.location,
                 lambda i: (i.id, i.name),
                 lambda i: i.location if i.location else state.player.location
                 if i.held_by == "player" else None)


def find_mirror(state: GameState, name: str):
    return _best(state.mirrors.values(), name, state.player.location,
                 lambda m: (m.id, m.name), lambda m: m.location)


def find_location(state: GameState, name: str) -> str | None:
    if _score(name, *S.OUTSIDE_WORDS) > 0:
        return S.OUTSIDE
    loc = _best(state.locations.values(), name, state.player.location,
                lambda l: (l.id, l.name), lambda l: l.id)
    return loc.id if loc else None


def _held(state: GameState, item: Item) -> bool:
    return item.held_by == "player"


def _here(state: GameState, where: str | None) -> bool:
    return where == state.player.location


# ---------------------------------------------------------------------------
# Глаголы
# ---------------------------------------------------------------------------


def do_move(state: GameState, to: str, rng: random.Random,
            *, blindfolded: bool = False,
            actions: tuple[str, ...] = ()) -> Outcome:
    """Пойти в комнату. Главный триггер проверки на отражение."""
    target = find_location(state, to)
    if target is None:
        return Outcome(False, S.NO_SUCH_PLACE.format(name=to))

    here = state.locations[state.player.location]
    if target not in here.exits:
        where = [state.locations[e].name.lower() for e in here.exits
                 if e in state.locations]
        if here.is_exit:
            where.append(S.OUTSIDE)
        return Outcome(False, S.NO_DIRECT_ROUTE.format(exits=", ".join(where)))

    state.player.location = target
    if target == S.OUTSIDE:
        return Outcome(True, S.LEFT_MANOR, events=("left_manor",))

    # Отражение ловит уже в новой комнате: ты вошёл и увидел.
    room = state.locations[target].name.lower()
    check = reflection_check(state, target, rng,
                             blindfolded=blindfolded, actions=actions)
    if check is None:
        return Outcome(True, S.MOVED.format(room=room),
                       events=(f"moved:{target}",))
    if check.success:
        return Outcome(True, S.MOVED_CLEAN.format(room=room),
                       check=check, events=(f"moved:{target}",))
    return Outcome(True, S.SAW_SELF, check=check, rewind=True,
                   events=(f"moved:{target}", "saw_reflection"))


def do_look(state: GameState, target: str, rng: random.Random) -> Outcome:
    """Осмотреть комнату, предмет или зеркало.

    Спрятанное (письмо под подушкой) требует проверки — и в этом вся разница
    между беглым взглядом и обыском.
    """
    loc = state.locations[state.player.location]

    if not target.strip() or _score(target, loc.id, loc.name,
                                    *S.LOOK_AROUND_WORDS) > 0:
        visible = [i.name for i in state.items.values()
                   if i.location == loc.id and not i.hidden_under]
        mirrors = [m.name for m in state.mirrors.values() if m.location == loc.id]
        parts = [loc.description.strip()]
        if mirrors:
            parts.append(S.REFLECTS_HERE.format(things=", ".join(mirrors).lower()))
        if visible:
            parts.append(S.ITEMS_HERE.format(things=", ".join(visible).lower()))
        return Outcome(True, " ".join(parts), events=(f"looked:{loc.id}",))

    item = find_item(state, target)
    if item is not None:
        if item.location not in (loc.id, None) and not _held(state, item):
            return Outcome(False, S.NOT_HERE.format(name=item.name))
        if item.requires_check and not _held(state, item):
            mod = state.player.skill_mod(item.requires_check)
            from game.rules import ability_check
            check = ability_check(mod, 13, rng, label=item.requires_check)
            if not check.success:
                return Outcome(True, S.NOTHING_HIDDEN, check=check)
            return Outcome(True, (item.text or item.name).strip(), check=check,
                           events=(f"found:{item.id}",))
        return Outcome(True, (item.text or item.name).strip(),
                       events=(f"examined:{item.id}",))

    mirror = find_mirror(state, target)
    if mirror is not None:
        if mirror.location != loc.id:
            return Outcome(False, S.MIRROR_NOT_HERE.format(name=mirror.name))
        word = S.MIRROR_STATE_WORD[mirror.state.value]
        cover = S.COVERED_WORD if mirror.covered else S.UNCOVERED_WORD
        return Outcome(True, S.MIRROR_LOOK.format(name=mirror.name, state=word,
                                                  cover=cover),
                       events=(f"examined:{mirror.id}",))

    return Outcome(False, S.NO_SUCH_THING.format(name=target))


def do_take(state: GameState, name: str) -> Outcome:
    """Взять предмет."""
    item = find_item(state, name)
    if item is None:
        return Outcome(False, S.NO_SUCH_ITEM.format(name=name))
    if _held(state, item):
        return Outcome(False, S.ALREADY_HELD.format(name=item.name))
    if item.attached_to:
        return Outcome(False, S.ATTACHED.format(name=item.name))
    if not _here(state, item.location):
        return Outcome(False, S.NOT_HERE.format(name=item.name))

    item.location = None
    item.held_by = "player"
    return Outcome(True, S.TAKEN.format(name=item.name),
                   events=(f"took:{item.id}",))


def do_cover(state: GameState, mirror_name: str, using: str) -> Outcome:
    """Накрыть зеркало. Проверяются СВОЙСТВА предмета, а не его имя.

    Поэтому годится скатерть, занавеска, плащ или мешок из кладовки —
    всё непрозрачное и гибкое, включая то, чего автор не предусматривал.
    """
    mirror = find_mirror(state, mirror_name)
    if mirror is None:
        return Outcome(False, S.NO_SUCH_MIRROR.format(name=mirror_name))
    if mirror.location != state.player.location:
        return Outcome(False, S.MIRROR_OTHER_ROOM.format(name=mirror.name))
    if mirror.covered:
        return Outcome(False, S.ALREADY_COVERED.format(name=mirror.name))
    if not mirror.coverable:
        return Outcome(False, S.CANNOT_COVER.format(name=mirror.name))

    cloth = find_item(state, using)
    if cloth is None:
        return Outcome(False, S.DONT_HAVE.format(name=using))
    if not _held(state, cloth):
        return Outcome(False, S.NOT_IN_HAND.format(name=cloth.name))

    missing = {Prop.OPAQUE, Prop.FLEXIBLE} - cloth.properties
    if missing:
        why = S.WHY_SEE_THROUGH if Prop.OPAQUE in missing else S.WHY_WONT_DRAPE
        return Outcome(False, S.WONT_DO.format(name=cloth.name, why=why))

    mirror.covered = True
    return Outcome(True, S.COVERED_OK.format(name=mirror.name),
                   events=(f"covered:{mirror.id}",))


# ---------------------------------------------------------------------------
# C2. Остальные девять глаголов.
#
# Форма та же, что у четырёх из среза: найти цель → проверить предусловия →
# изменить состояние → вернуть результат с причиной.
# ---------------------------------------------------------------------------


def do_uncover(state: GameState, mirror_name: str, rng: random.Random) -> Outcome:
    """Снять ткань. Опасное действие: ты смотришь на то, что открываешь."""
    mirror = find_mirror(state, mirror_name)
    if mirror is None:
        return Outcome(False, S.NO_SUCH_MIRROR.format(name=mirror_name))
    if mirror.location != state.player.location:
        return Outcome(False, S.MIRROR_OTHER_ROOM.format(name=mirror.name))
    if not mirror.covered:
        return Outcome(False, S.ALREADY_UNCOVERED.format(name=mirror.name))

    mirror.covered = False
    check = reflection_check(state, state.player.location, rng)
    if check is not None and not check.success:
        return Outcome(True, S.UNCOVER_SAW_SELF, check=check, rewind=True,
                       events=(f"uncovered:{mirror.id}", "saw_reflection"))
    return Outcome(True, S.UNCOVERED_OK.format(name=mirror.name.lower()),
                   check=check, events=(f"uncovered:{mirror.id}",))


def do_wear_on_head(state: GameState, using: str) -> Outcome:
    """Накрыть голову. Законное решение — до него надо догадаться."""
    if state.player.blindfolded:
        return Outcome(False, S.ALREADY_BLIND)

    cloth = find_item(state, using)
    if cloth is None:
        return Outcome(False, S.DONT_HAVE.format(name=using))
    if not _held(state, cloth):
        return Outcome(False, S.NOT_IN_HAND.format(name=cloth.name))

    missing = {Prop.OPAQUE, Prop.FLEXIBLE} - cloth.properties
    if missing:
        why = S.WHY_SEE_THROUGH if Prop.OPAQUE in missing else S.WHY_WONT_STAY
        return Outcome(False, S.WONT_DO.format(name=cloth.name, why=why))

    state.player.blindfolded = True
    return Outcome(True, S.BLINDFOLDED_OK, events=("blindfolded",))


def do_remove_from_head(state: GameState, rng: random.Random) -> Outcome:
    """Снять с головы. Первый же взгляд — там, где ты стоишь."""
    if not state.player.blindfolded:
        return Outcome(False, S.NOTHING_ON_HEAD)

    state.player.blindfolded = False
    check = reflection_check(state, state.player.location, rng)
    if check is not None and not check.success:
        return Outcome(True, S.UNBLIND_SAW_SELF, check=check, rewind=True,
                       events=("saw_reflection",))
    return Outcome(True, S.UNBLINDFOLDED_OK, check=check,
                   events=("unblindfolded",))


def do_extinguish(state: GameState, target: str) -> Outcome:
    """Погасить свет в комнате. Меньше бликов — хуже видно дорогу."""
    here = state.player.location
    if here in state.dark_rooms:
        return Outcome(False, S.ALREADY_DARK)

    state.dark_rooms.add(here)
    return Outcome(True, S.EXTINGUISHED_OK, events=(f"dark:{here}",))


def do_light(state: GameState, target: str, using: str) -> Outcome:
    """Зажечь свет. Обратная сторона: загораются и отражения."""
    here = state.player.location
    if here not in state.dark_rooms:
        return Outcome(False, S.ALREADY_LIT)

    source = find_item(state, using)
    if source is None:
        return Outcome(False, S.DONT_HAVE.format(name=using))
    if not _held(state, source):
        return Outcome(False, S.NOT_IN_HAND.format(name=source.name))
    if Prop.LIGHT_SOURCE not in source.properties:
        return Outcome(False, S.WONT_BURN.format(name=source.name))

    state.dark_rooms.discard(here)
    return Outcome(True, S.LIT_OK, events=(f"lit:{here}",))


def do_cut(state: GameState, target: str, using: str) -> Outcome:
    """Срезать. Единственный способ справиться с люстрой."""
    blade = find_item(state, using)
    if blade is None:
        return Outcome(False, S.DONT_HAVE.format(name=using))
    if not _held(state, blade):
        return Outcome(False, S.NOT_IN_HAND.format(name=blade.name))
    if Prop.SHARP not in blade.properties:
        return Outcome(False, S.WONT_CUT.format(name=blade.name))

    mirror = find_mirror(state, target)
    if mirror is None or mirror.location != state.player.location:
        return Outcome(False, S.NOTHING_TO_CUT.format(name=target))
    if mirror.removed:
        return Outcome(False, S.ALREADY_CUT.format(name=mirror.name))

    mirror.removed = True
    return Outcome(True, S.CUT_OK.format(name=mirror.name),
                   events=(f"cut:{mirror.id}",))


def do_unlock(state: GameState, target: str, rng: random.Random) -> Outcome:
    """Вскрыть замок. В срезе запертого нет — задел на полную версию."""
    tools = find_item(state, S.THIEVES_TOOLS_QUERY)
    if tools is None or not _held(state, tools):
        return Outcome(False, S.NO_TOOLS)
    return Outcome(False, S.NOTHING_TO_UNLOCK.format(name=target))


def do_talk(state: GameState, npc_name: str, about: str) -> Outcome:
    """Заговорить. Движок НЕ сочиняет реплику — он выдаёт материал.

    Что персонаж знает, чего хочет, чего не сделает никогда. Слова из этого
    делает модель на M2, и только она. Так Торетель не сможет проговориться
    о том, чего нет в его knows.
    """
    npc = next((n for n in state.npcs.values()
                if _score(npc_name, n.id, n.name) > 0), None)
    if npc is None:
        return Outcome(False, S.NO_SUCH_PERSON.format(name=npc_name))
    if npc.location != state.player.location:
        return Outcome(False, S.NPC_OTHER_ROOM.format(name=npc.name))

    material = {
        S.TALK_WHO: npc.one_line,
        S.TALK_KNOWS: npc.knows,
        S.TALK_NEVER: npc.will_never,
        S.TALK_ATTITUDE: npc.attitude,
        S.TALK_LOOP: state.loop_count,
        S.TALK_ASKED: about,
    }
    return Outcome(True, str(material), events=(f"talked:{npc.id}:{about}",))


def do_persuade(state: GameState, npc_name: str, dc: int,
                rng: random.Random) -> Outcome:
    """Убедить. Единственное, что двигает отношение, — бросок, а не настроение."""
    npc = next((n for n in state.npcs.values()
                if _score(npc_name, n.id, n.name) > 0), None)
    if npc is None:
        return Outcome(False, S.NO_SUCH_PERSON.format(name=npc_name))
    if npc.location != state.player.location:
        return Outcome(False, S.NPC_OTHER_ROOM.format(name=npc.name))

    from game.rules import ability_check
    mod = state.player.skill_mod("Persuasion")
    check = ability_check(mod, dc, rng, label="Persuasion")
    if check.success:
        npc.attitude += 1
        state.flags.add(f"persuaded:{npc.id}")
        return Outcome(True, S.PERSUADE_OK.format(name=npc.name),
                       check=check, events=(f"persuaded:{npc.id}",))
    return Outcome(True, S.PERSUADE_FAIL.format(name=npc.name), check=check,
                   events=(f"persuade_failed:{npc.id}",))


def do_freeform(state: GameState, intent: str) -> Outcome:
    """Всё, что не легло ни во что.

    Мир не меняется. Раньше здесь возвращалась пустота, и модель
    сочиняла исход целиком — отсюда доспехи, прикрученные то к
    постаменту, то к стене. Теперь исход назван прямо: попытка была,
    мир остался прежним.
    """
    return Outcome(True, S.FREEFORM, events=(f"freeform:{intent}",))


def do_meta(state: GameState, question: str) -> Outcome:
    """Вопрос про игру, а не действие в мире.

    «Куда я могу пойти» — это про интерфейс. Раньше такое уходило
    в look, и ведущий отправлял игрока искать потайные лазы, которых
    в доме нет. Отвечаем фактами из состояния и ничего не выдумываем.
    """
    loc = state.locations[state.player.location]
    exits = [state.locations[e].name for e in loc.exits if e in state.locations]
    if loc.is_exit:
        exits.append(S.OUTSIDE)
    held = [state.items[i].name for i in state.held()] or [S.NOTHING]

    lines = [
        S.META_LOCATION.format(name=loc.name),
        S.META_EXITS.format(exits=", ".join(exits)),
        S.META_HELD.format(items=", ".join(held)),
        S.META_LOOP.format(loop=state.loop_count,
                           wisdom=state.player.abilities["wis"]),
    ]
    if state.player.blindfolded:
        lines.append(S.META_BLINDFOLDED)
    return Outcome(True, " ".join(lines), events=("meta",))
