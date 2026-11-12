"""
Формы данных особняка Дореана. ТОЛЬКО формы — логики здесь нет.

Правило: если тянет написать if, который что-то решает про игру, — это M1.
Здесь живут структура, ограничения и ссылочная целостность.
"""

from __future__ import annotations

import pathlib
from enum import StrEnum
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, Field, model_validator
PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_WORLD = PROJECT_ROOT / "content" / "seed" / "world.yaml"

# ---------------------------------------------------------------------------
# Перечисления
# ---------------------------------------------------------------------------

class Prop(StrEnum):
    """Свойства предметов. Глаголы требуют свойств, а не конкретных предметов.

    Благодаря этому «надеть на голову» срабатывает со скатертью, занавеской
    и мешком из кладовки, хотя ни один из этих случаев не прописан.
    """
    OPAQUE = "opaque"
    FLEXIBLE = "flexible"
    LIGHT_SOURCE = "light_source"
    SHARP = "sharp"
    HEAVY = "heavy"


class MirrorState(StrEnum):
    INTACT = "intact"
    CRACKED = "cracked"
    SHATTERED = "shattered"


class Light(StrEnum):
    DIM = "dim"
    BLAZING = "blazing"


# Во сколько раз состояние зеркала меняет его опасность.
# Разбитое опаснее целого: осколков много, и каждый отражает.
RISK_MULTIPLIER: dict[MirrorState, float] = {
    MirrorState.INTACT: 1.0,
    MirrorState.CRACKED: 1.5,
    MirrorState.SHATTERED: 2.5,
}


# ---------------------------------------------------------------------------
# Сущности
# ---------------------------------------------------------------------------

class Item(BaseModel):
    # extra="forbid" — чтобы поле, добавленное в yaml и забытое здесь,
    # падало с ошибкой, а не пропадало молча. Один раз уже пропало.
    model_config = {"extra": "forbid"}

    id: str
    name: str
    properties: set[Prop] = set()
    location: str | None = None
    held_by: str | None = None
    attached_to: str | None = None      # подпись на обороте картины
    notes: str | None = None

    # Находимый лор
    findable: bool = False
    text: str | None = None
    hidden_under: str | None = None     # "the pillow"
    requires_check: str | None = None   # "Perception"


class Mirror(BaseModel):
    model_config = {"extra": "forbid"}

    """Зеркало со СЕКТОРОМ ОБЗОРА.

    Сергей вешал их, чтобы видеть каждый угол, — значит каждое смотрит
    в конкретные стороны. Опасность комнаты не задаётся вручную, а следует
    из того, сколько поверхностей её видят.
    """
    id: str
    name: str
    location: str
    covers: list[str] = Field(min_length=1)
    covered: bool = False
    coverable: bool = True
    base_risk: int = Field(ge=0, le=10)
    state: MirrorState = MirrorState.INTACT
    removed: bool = False      # срезана, снята со стены — лежит грудой
    notes: str | None = None

    @property
    def active_risk(self) -> float:
        """Вычисляется, а не хранится — иначе рассинхронизируется с состоянием.

        B3: накрытое разбитое зеркало НЕ безопасно. Осколки высыпаются
        из-под ткани, и накрывание гасит опасность лишь наполовину.
        Если решишь иначе — менять здесь, одна ветка.
        """
        if self.removed:
            # Груда на полу всё ещё поблёскивает, но смотрит в потолок.
            return self.base_risk * 0.3
        if self.covered and self.coverable:
            if self.state is MirrorState.SHATTERED:
                return self.base_risk * 0.5
            return 0.0
        return self.base_risk * RISK_MULTIPLIER[self.state]


class Location(BaseModel):
    model_config = {"extra": "forbid"}

    id: str
    name: str
    description: str
    exits: list[str] = []
    sensory: list[str] = []
    affordances: list[str] = []
    type: Literal["room", "passage"] = "room"
    is_exit: bool = False
    notes: str | None = None


class NPC(BaseModel):
    model_config = {"extra": "forbid"}

    id: str
    name: str
    location: str
    one_line: str
    wants: str
    attitude: int = 0
    remembers_loops: bool = False
    knows: list[str] = []
    secret: str | None = None
    secret_unlocked_by: str | None = None
    will_never: list[str] = []
    behavior: str | None = None
    tone_warning: str | None = None
    on_player_failure: str | None = None


# От какой характеристики считается навык. Нужно, чтобы падающая Мудрость
# тянула за собой Восприятие — иначе «смертельная спираль» остаётся словами
# в дизайн-документе, а в коде ничего не затягивается.
SKILL_ABILITY: dict[str, str] = {
    "Stealth": "dex",
    "Perception": "wis",
    "Sleight_of_Hand": "dex",
    "Acrobatics": "dex",
    "Persuasion": "cha",
    "Investigation": "int",
}


class Skill(BaseModel):
    model_config = {"extra": "ignore"}

    expertise: bool = False


class Player(BaseModel):
    cls: str = Field(alias="class")
    level: int = Field(ge=1)
    abilities: dict[str, int]
    hp: int = Field(ge=0)
    ac: int
    proficiency: int
    saves: list[str] = []
    speed_m: int = 9
    skills: dict[str, Skill] = {}
    features: list[str] = []
    starting_equipment: list[str] = []

    # Изменяемое во время игры
    location: str = "entrance_hall"
    blindfolded: bool = False   # голова накрыта: отражений для тебя нет

    # Инвентаря тут НЕТ намеренно. «Что в руках» хранится одним способом —
    # Item.held_by. Два списка, которые обязаны совпадать, всегда рано или
    # поздно расходятся; см. GameState.held().

    model_config = {"populate_by_name": True}

    def skill_mod(self, name: str) -> int:
        """Модификатор навыка. ВЫЧИСЛЯЕТСЯ из характеристик.

        Хранить его отдельно нельзя: Мудрость убывает с каждым витком,
        и сохранённое число мгновенно разойдётся с реальностью. Ровно
        поэтому Восприятие падает вместе с рассудком, и каждый провал
        делает следующий вероятнее.
        """
        skill = self.skills.get(name)
        ability = SKILL_ABILITY.get(name)
        if skill is None or ability is None:
            return 0
        ability_mod = (self.abilities[ability] - 10) // 2
        prof = self.proficiency * (2 if skill.expertise else 1)
        return ability_mod + prof

    @property
    def wisdom(self) -> int:
        """Мудрость живёт в abilities и убывает по виткам. Она же Восприятие,
        поэтому её потеря — это смертельная спираль, а не просто цифра."""
        return self.abilities["wis"]


# ---------------------------------------------------------------------------
# Состояние мира
# ---------------------------------------------------------------------------

class GameState(BaseModel):
    zone_id: str
    zone_name: str

    locations: dict[str, Location]
    mirrors: dict[str, Mirror]
    items: dict[str, Item]
    npcs: dict[str, NPC]
    player: Player

    loop_count: int = 0
    light: Light = Light.DIM
    flags: set[str] = set()
    dark_rooms: set[str] = set()   # комнаты, где свечи погашены

    @model_validator(mode="after")
    def references_must_resolve(self) -> GameState:
        """Ссылочная целостность. Всё связано идентификаторами, а не вложением,
        иначе получаются две копии одной сущности, и они расходятся.

        Отсюда же требование M0: несуществующий id должен падать здесь,
        а не всплывать через три хода в виде странного поведения."""
        known_locations = set(self.locations)

        for loc in self.locations.values():
            for ex in loc.exits:
                if ex not in known_locations and ex != "outside":
                    raise ValueError(f"{loc.id}: exit to unknown location {ex!r}")

        for m in self.mirrors.values():
            if m.location not in known_locations:
                raise ValueError(f"mirror {m.id}: unknown location {m.location!r}")
            for c in m.covers:
                if c not in known_locations:
                    raise ValueError(f"mirror {m.id}: covers unknown location {c!r}")

        for npc in self.npcs.values():
            if npc.location not in known_locations:
                raise ValueError(f"{npc.id}: unknown location {npc.location!r}")

        for it in self.items.values():
            if it.location and it.location not in known_locations:
                raise ValueError(f"item {it.id}: unknown location {it.location!r}")

        if self.player.location not in known_locations:
            raise ValueError(f"player in unknown location {self.player.location!r}")

        for it in self.items.values():
            if it.attached_to and it.attached_to not in self.items:
                raise ValueError(f"item {it.id}: attached to unknown item {it.attached_to!r}")

        return self

    def held(self) -> list[str]:
        """Что сейчас в руках. Считается, а не хранится."""
        return [i.id for i in self.items.values() if i.held_by == "player"]

    def reflection_risk(self, location_id: str) -> float:
        """Сумма опасности всех зеркал, которые видят эту комнату.

        Не хранится нигде — считается из состояния зеркал. Бросок против
        этого числа делает движок на M1; модель в этом не участвует."""
        return sum(m.active_risk for m in self.mirrors.values()
                   if location_id in m.covers)


# ---------------------------------------------------------------------------
# Действия
#
# Дискриминированное объединение: поле kind говорит Pydantic, какую модель
# применять. В JSON Schema оно превращается в oneOf с дискриминатором,
# и модель не может вернуть действие, которого нет в этом списке.
# ---------------------------------------------------------------------------

class Move(BaseModel):
    kind: Literal["move"]
    to: str


class Look(BaseModel):
    kind: Literal["look"]
    target: str


class Take(BaseModel):
    kind: Literal["take"]
    item: str


class Cover(BaseModel):
    kind: Literal["cover"]
    mirror: str
    using: str          # предмету нужны OPAQUE и FLEXIBLE — проверит движок


class Uncover(BaseModel):
    kind: Literal["uncover"]
    mirror: str


class WearOnHead(BaseModel):
    """Простыня на голову. Законное решение — до него надо додуматься.
    Цена своя: по спирали вслепую не пройти."""
    kind: Literal["wear_on_head"]
    using: str


class RemoveFromHead(BaseModel):
    """Снять с головы. Вертикальный срез показал, что без этого глагола
    игрок, накрывшийся простынёй, заперт в слепоте навсегда."""
    kind: Literal["remove_from_head"]


class Extinguish(BaseModel):
    kind: Literal["extinguish"]
    target: str


class LightUp(BaseModel):
    kind: Literal["light"]
    target: str
    using: str


class Cut(BaseModel):
    kind: Literal["cut"]
    target: str
    using: str          # нужен SHARP


class Unlock(BaseModel):
    kind: Literal["unlock"]
    target: str


class Talk(BaseModel):
    kind: Literal["talk"]
    npc: str
    about: str


class Persuade(BaseModel):
    kind: Literal["persuade"]
    npc: str
    dc: int = Field(ge=5, le=25)
    on_success: str
    on_failure: str


class Freeform(BaseModel):
    """Всё, что не легло ни во что. Движок опишет сцену и ничего не изменит."""
    kind: Literal["freeform"]
    intent: str


Action = Annotated[
    Move | Look | Take | Cover | Uncover | WearOnHead | RemoveFromHead
    | Extinguish | LightUp | Cut | Unlock | Talk | Persuade | Freeform,
    Field(discriminator="kind"),
]


# ---------------------------------------------------------------------------
# Загрузка
# ---------------------------------------------------------------------------

# Путь считается от расположения этого файла, а не от рабочей папки.
# Относительный путь в коде зависит от того, ОТКУДА запустили, и ломается
# при запуске из PyCharm, из тестов и из любой другой директории.
PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_WORLD = PROJECT_ROOT / "content" / "seed" / "world.yaml"


def load_world(path: str | pathlib.Path = DEFAULT_WORLD) -> GameState:
    raw = yaml.safe_load(pathlib.Path(path).read_text(encoding="utf-8"))

    by_id = lambda cls, rows: {r["id"]: cls.model_validate(r) for r in rows}

    return GameState(
        zone_id=raw["zone"]["id"],
        zone_name=raw["zone"]["name"],
        locations=by_id(Location, raw["locations"]),
        mirrors=by_id(Mirror, raw["mirrors"]),
        items=by_id(Item, raw["items"]),
        npcs=by_id(NPC, raw["npcs"]),
        player=Player.model_validate(raw["player"]),
        light=Light(raw["zone"]["light_before_touch"]),
    )


if __name__ == "__main__":
    state = load_world()
    print(f"{state.zone_name}: {len(state.locations)} locations, "
          f"{len(state.mirrors)} mirrors, player in {state.player.location}")
    print(f"Wisdom: {state.player.wisdom}")
    for loc_id in state.locations:
        print(f"  {loc_id:16} reflection risk {state.reflection_risk(loc_id):5.1f}")
