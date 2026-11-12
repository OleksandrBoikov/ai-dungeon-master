"""
Правила особняка: броски и проверка на отражение.

Единственное место, где игра что-то РЕШАЕТ. Модель сюда не заглядывает
никогда: она предлагает действие, движок говорит, что из этого вышло.

Генератор случайных чисел всегда приходит аргументом, не берётся из
глобального random. Иначе тесты невоспроизводимы, а на M5 нельзя будет
проверить, что одно и то же состояние даёт один и тот же вердикт.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from game.models import GameState

# ---------------------------------------------------------------------------
# B1. Бросок проверки
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CheckResult:
    """Итог одной проверки. Заморожен: результат броска не переписывают."""

    roll: int           # что выпало на d20
    modifier: int       # модификатор навыка
    dc: int             # сложность
    label: str = ""     # что проверяли, для лога

    @property
    def total(self) -> int:
        return self.roll + self.modifier

    @property
    def success(self) -> bool:
        return self.total >= self.dc

    def __str__(self) -> str:
        verdict = "success" if self.success else "failure"
        name = f"{self.label}: " if self.label else ""
        return (f"{name}d20={self.roll} {self.modifier:+d} = {self.total} "
                f"vs {self.dc} → {verdict}")


def ability_check(modifier: int, dc: int, rng: random.Random,
                  label: str = "") -> CheckResult:
    """Бросок d20 плюс модификатор против сложности. Больше в игре бросков нет."""
    return CheckResult(roll=rng.randint(1, 20), modifier=modifier, dc=dc, label=label)


# ---------------------------------------------------------------------------
# B2. Проверка на отражение
# ---------------------------------------------------------------------------

# Сложность выводится из опасности комнаты, а та — из зеркал, которые её видят.
# Формула: DC = 10 + опасность / 2, зажато в границы схемы Check (5..25).
#
# Что это даёт на практике, при Восприятии +5:
#   прихожая, виток 1   опасность  2 → DC 11 → провал в 25% случаев
#   гостиная, виток 1   опасность  8 → DC 14 → провал в 40%
#   гостиная, виток 5   опасность 20 → DC 20 → провал в 70%
#
# Поздние витки проходятся не броском, а подготовкой: гасить свечи, накрывать,
# идти вслепую. Так и задумано — кубик наказывает за самонадеянность.

DC_BASE = 10
DC_MIN, DC_MAX = 5, 25

# Что игрок делает на этом ходу и во сколько это обходится.
# Плюс — опаснее, минус — безопаснее.
ACTION_RISK: dict[str, int] = {
    "running": 4,           # не смотришь по сторонам
    "carrying_light": 3,    # блики там, где их не было
    "flinging_doors": 2,    # дверь качнулась, что-то мелькнуло
    "creeping": -3,         # медленно и глядя под ноги
    "backwards": -2,
}


def reflection_dc(state: GameState, location_id: str,
                  actions: tuple[str, ...] = ()) -> int:
    """Сложность проверки на отражение в этой комнате прямо сейчас."""
    risk = state.reflection_risk(location_id)
    dc = DC_BASE + round(risk / 2)
    dc += sum(ACTION_RISK.get(a, 0) for a in actions)
    return max(DC_MIN, min(DC_MAX, dc))


def reflection_check(state: GameState, location_id: str, rng: random.Random,
                     *, blindfolded: bool = False,
                     actions: tuple[str, ...] = ()) -> CheckResult | None:
    """Увидел ли игрок своё отражение.

    Возвращает None, когда бросать не надо вовсе — а это не то же самое,
    что успешный бросок: None значит «опасности нет», а успех значит
    «опасность была, пронесло».

    Два случая без броска:
      * глаза закрыты или голова накрыта — отражений для тебя не существует;
      * в комнате нет ни одной работающей поверхности.
    """
    if blindfolded or state.player.blindfolded:
        return None
    if location_id in state.dark_rooms:
        # Нет света — нет бликов. Цена: по спирали идёшь на ощупь.
        return None
    if state.reflection_risk(location_id) <= 0:
        return None

    modifier = state.player.skill_mod("Perception")
    dc = reflection_dc(state, location_id, actions)
    return ability_check(modifier, dc, rng, label="Perception (reflection)")
