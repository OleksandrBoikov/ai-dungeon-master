"""
D1. Сюжетный каркас: какая сцена идёт, какая концовка наступила, когда
мир должен подтолкнуть игрока.

Читает story.yaml и ОТВЕЧАЕТ НА ВОПРОСЫ О СОСТОЯНИИ. Ни одного решения
здесь не принимает модель: сцена выбирается кодом по флагам, концовка —
кодом по условиям.
"""

from __future__ import annotations

import pathlib
from typing import Any

import yaml
from pydantic import BaseModel

from game.models import PROJECT_ROOT, GameState

DEFAULT_STORY = PROJECT_ROOT / "content" / "seed" / "story.yaml"


# ---------------------------------------------------------------------------
# Условия
#
# В yaml они записаны словарями вида {flag: at_manor} или
# {location: outside, lacks_item: painting}. Все ключи внутри одного словаря
# должны выполниться одновременно; список условий — это «хотя бы одно».
# ---------------------------------------------------------------------------


def check_condition(state: GameState, cond: dict[str, Any]) -> bool:
    for key, value in cond.items():
        match key:
            case "flag":
                if value not in state.flags:
                    return False
            case "any_flag":
                if not set(value) & state.flags:
                    return False
            case "location":
                if state.player.location != value:
                    return False
            case "has_item":
                if value not in state.held():
                    return False
            case "lacks_item":
                if value in state.held():
                    return False
            case "wisdom":
                if state.player.abilities["wis"] != value:
                    return False
            case "loop_at_least":
                if state.loop_count < value:
                    return False
            case "ending":
                # Концовки проверяет reached_ending, а не сцена. Сцена,
                # которая «заканчивается концовкой», на самом деле просто
                # идёт до самого конца игры — поэтому здесь всегда False.
                return False
            case _:
                # Неизвестный ключ — ошибка автора, а не «молча не выполнено».
                raise ValueError(f"unknown condition {key!r} in story.yaml")
    return True


def any_condition(state: GameState, conds: list[dict[str, Any]] | None) -> bool:
    return any(check_condition(state, c) for c in (conds or []))


# ---------------------------------------------------------------------------
# Модели сюжета
# ---------------------------------------------------------------------------


class Beat(BaseModel):
    model_config = {"extra": "ignore"}

    id: str
    summary: str = ""
    requires: list[dict[str, Any]] = []
    exit_any_of: list[dict[str, Any]] = []
    entrances: list[dict[str, Any]] = []
    blocked_until: list[str] = []
    optional: bool = False
    repeatable: bool = False
    authored_text: str | None = None
    on_enter: dict[str, Any] = {}


class Ending(BaseModel):
    model_config = {"extra": "ignore"}

    id: str
    when: dict[str, Any]
    summary: str = ""


class Pressure(BaseModel):
    model_config = {"extra": "ignore"}

    after_idle_turns: int
    when_beat: str
    event: str


class LoopTuning(BaseModel):
    wisdom_drain_from_loop: int
    drain_per_loop: int
    death_at_loop: int


class Story(BaseModel):
    model_config = {"extra": "ignore"}

    beats: list[Beat]
    endings: list[Ending]
    pressure: list[Pressure] = []
    gated_knowledge: list[dict[str, Any]] = []
    tuning: LoopTuning
    shard_cap_loop: int = 5

    # -- D1: какая сцена идёт -------------------------------------------------

    def active_beat(self, state: GameState) -> Beat | None:
        """Последняя сцена, чьи условия выполнены и которая ещё не закрыта.

        Несколько входов в одну сцену — это не ветвление, а разные условия,
        дающие один результат. Поэтому и считается так: идём по порядку
        и берём самую дальнюю из открывшихся.
        """
        current = None
        for beat in self.beats:
            if beat.blocked_until and not all(
                f"beat_done:{b}" in state.flags for b in beat.blocked_until
            ):
                continue
            if beat.requires and not all(
                check_condition(state, c) for c in beat.requires
            ):
                continue
            if beat.exit_any_of and any_condition(state, beat.exit_any_of):
                continue
            current = beat
        return current

    # -- концовки -------------------------------------------------------------

    def reached_ending(self, state: GameState) -> Ending | None:
        if state.loop_count >= self.tuning.death_at_loop:
            return next((e for e in self.endings if e.id == "madness"), None)
        for ending in self.endings:
            if check_condition(state, ending.when):
                return ending
        return None

    # -- D3: нажим ------------------------------------------------------------

    def pressure_for(self, beat_id: str, idle_turns: int) -> str | None:
        """Мир действует сам, когда игрок буксует. Не «туда нельзя»,
        а событие, которое возвращает интерес."""
        for rule in self.pressure:
            if rule.when_beat == beat_id and idle_turns >= rule.after_idle_turns:
                return rule.event
        return None

    # -- знание, открывающееся по виткам --------------------------------------

    def knowledge_for(self, state: GameState, source: str) -> list[str]:
        """Что этот персонаж МОЖЕТ сказать на этом витке.

        Остальное не фильтруется в промпте, а просто не попадает в него.
        Единственный надёжный способ хранить тайну — не рассказывать её.
        """
        out = []
        for item in self.gated_knowledge:
            if item.get("source") != source:
                continue
            at_loop = item.get("revealed_at_loop")
            by = item.get("revealed_by")
            if at_loop is not None and state.loop_count >= at_loop:
                out.append(item["fact"])
            elif by and f"persuaded:{source}" in state.flags:
                out.append(item["fact"])
        return out


def load_story(path: str | pathlib.Path = DEFAULT_STORY, *,
               demo: bool = True) -> Story:
    raw = yaml.safe_load(pathlib.Path(path).read_text(encoding="utf-8"))
    loop = raw["loop"]
    tuning = loop["demo_tuning"] if demo else loop["full_version"]
    return Story(
        beats=raw["beats"],
        endings=raw["endings"],
        pressure=raw.get("pressure", []),
        gated_knowledge=raw.get("gated_knowledge", []),
        tuning=LoopTuning.model_validate(tuning),
    )
