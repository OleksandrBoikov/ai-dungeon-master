"""
E. Движок хода: всё остальное, связанное вместе.

Один ход = одно действие игрока. Движок разбирает его, применяет правила,
при провале отражения откатывает петлю, проверяет концовки и нажим —
и возвращает ВСЁ, что понадобится модели, чтобы описать случившееся.

Модель здесь не вызывается ни разу. На M2 она встанет с двух сторон:
перед — превратит фразу игрока в действие, после — превратит TurnResult
в прозу. Середина останется ровно такой, как сейчас.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from game import actions
from game.actions import Outcome
from game.loop import LoopSnapshot, degrade_mirrors, drain_wisdom, restore, snapshot
from game.models import GameState, Light, load_world
from game.story import Beat, Ending, Story, load_story


@dataclass
class TurnResult:
    outcome: Outcome
    beat: Beat | None = None
    ending: Ending | None = None
    pressure: str | None = None
    rewound: bool = False
    loop_events: tuple[str, ...] = field(default_factory=tuple)

    def __str__(self) -> str:
        bits = [self.outcome.what or "(scene unchanged)"]
        if self.outcome.check:
            bits.append(f"[{self.outcome.check}]")
        if self.rewound:
            bits.append("⟲ LOOP: " + ", ".join(self.loop_events or ("no change",)))
        if self.pressure:
            bits.append(f"pressure: {self.pressure}")
        if self.ending:
            bits.append(f"★ ENDING: {self.ending.id}")
        return "  ".join(bits)


def run_actions(engine: "Engine", actions) -> list[TurnResult]:
    """Выполнить цепочку действий подряд, остановившись на первом срыве.

    Живёт здесь, а не в Session, потому что вызывают её двое: живая партия
    и воспроизведение из журнала. Правило «докуда выполнять» обязано быть
    записано ровно один раз — разъехавшись, эти два места дадут разные
    состояния на одних и тех же входах, и журнал начнёт врать.

    Останавливаемся на первом же провале, откате или концовке: дальше
    по цепочке игрок планировал из мира, которого больше нет. «Иду
    в гостиную и срезаю люстру» после отката означает, что ты в спальне,
    а люстра цела.
    """
    results: list[TurnResult] = []
    for action in actions:
        kind, kw = action.to_call()
        result = engine.take(kind, **kw)
        results.append(result)
        if not result.outcome.ok or result.rewound or result.ending:
            break
    return results


class Engine:
    """Состояние партии плюс правила. Один экземпляр на одно прохождение."""

    def __init__(self, state: GameState | None = None,
                 story: Story | None = None,
                 rng: random.Random | None = None):
        self.state = state or load_world()
        self.story = story or load_story()
        self.rng = rng or random.Random()
        self.snap: LoopSnapshot | None = None
        self.idle_turns = 0
        self._last_beat: str | None = None

    # -- один ход -------------------------------------------------------------

    def take(self, kind: str, **kw) -> TurnResult:
        outcome = self._dispatch(kind, **kw)

        # Касание картины — особая точка: отсюда будут откатывать все витки.
        if outcome.ok and any(e == "took:painting" for e in outcome.events):
            self._start_loop()

        result = TurnResult(outcome=outcome)

        if outcome.rewind and self.snap is not None:
            result.rewound = True
            result.loop_events = tuple(self._rewind())

        result.beat = self.story.active_beat(self.state)
        result.ending = self.story.reached_ending(self.state)

        # Нажим: мир действует, когда сцена не двигается.
        beat_id = result.beat.id if result.beat else None
        self.idle_turns = self.idle_turns + 1 if beat_id == self._last_beat else 0
        self._last_beat = beat_id
        if beat_id and not result.ending:
            result.pressure = self.story.pressure_for(beat_id, self.idle_turns)

        return result

    # -- внутреннее -----------------------------------------------------------

    def _dispatch(self, kind: str, **kw) -> Outcome:
        s, r = self.state, self.rng
        match kind:
            case "move":
                return actions.do_move(s, kw["to"], r,
                                       actions=tuple(kw.get("actions", ())))
            case "look":
                return actions.do_look(s, kw.get("target", ""), r)
            case "take":
                return actions.do_take(s, kw["item"])
            case "cover":
                return actions.do_cover(s, kw["mirror"], kw["using"])
            case "uncover":
                return actions.do_uncover(s, kw["mirror"], r)
            case "wear_on_head":
                return actions.do_wear_on_head(s, kw["using"])
            case "remove_from_head":
                return actions.do_remove_from_head(s, r)
            case "extinguish":
                return actions.do_extinguish(s, kw.get("target", ""))
            case "light":
                return actions.do_light(s, kw.get("target", ""), kw["using"])
            case "cut":
                return actions.do_cut(s, kw["target"], kw["using"])
            case "unlock":
                return actions.do_unlock(s, kw["target"], r)
            case "talk":
                return actions.do_talk(s, kw["npc"], kw.get("about", ""))
            case "persuade":
                return actions.do_persuade(s, kw["npc"], kw.get("dc", 14), r)
            case "meta":
                return actions.do_meta(s, kw.get("question", ""))
            case "freeform":
                return actions.do_freeform(s, kw.get("intent", ""))
            case _:
                raise ValueError(f"unknown action {kind!r}")

    def _start_loop(self) -> None:
        """Картина взята. Разом загораются все свечи, и ткань сползает
        со всех зеркал — дом открывается целиком. Этот момент и становится
        точкой, к которой возвращают все последующие витки."""
        self.state.flags.update({"touched_painting", "loop_active"})
        self.state.light = Light.BLAZING
        self.state.dark_rooms.clear()
        for mirror in self.state.mirrors.values():
            mirror.covered = False
        self.snap = snapshot(self.state)

    def _rewind(self) -> list[str]:
        caught_in = self.state.player.location
        next_loop = self.state.loop_count + 1
        t = self.story.tuning

        events = degrade_mirrors(self.state, caught_in, next_loop,
                                 self.story.shard_cap_loop)
        events += drain_wisdom(self.state, next_loop,
                               t.wisdom_drain_from_loop, t.drain_per_loop)

        self.state = restore(self.snap, self.state)
        self.idle_turns = 0
        return events
