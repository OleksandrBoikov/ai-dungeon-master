"""
Первый из двух вызовов модели: фраза игрока → проверенное действие.

Модель здесь ничего не решает. Она ПЕРЕВОДИТ: берёт бесконечное
множество того, что игрок может написать, и отображает в конечное
множество того, что умеет движок. Исход действия она не выбирает,
числа не называет, состояние не трогает.

Почему схема плоская, а не дискриминированное объединение из models.py.
Союз правилен для движка: он не даёт перепутать поля между глаголами.
Но на проводе он превращается в oneOf, а структурированный вывод у
провайдеров его переваривает неровно. Поэтому наружу идёт плоская
модель с необязательными полями, а перевод в вызов движка — пять строк
ниже. Форма для провода и форма для кода — разные вещи, и это нормально.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from game import context
from game.llm import LLM
from game.models import GameState
from game.story import Story

KINDS = ("move", "look", "take", "cover", "uncover", "wear_on_head",
         "remove_from_head", "extinguish", "light", "cut", "unlock",
         "talk", "persuade", "meta", "freeform")

MANNER = ("running", "carrying_light", "flinging_doors", "creeping",
          "backwards")


class ProposedAction(BaseModel):
    """То, что модель вправе предложить. Обрати внимание: исхода тут нет."""

    kind: Literal[KINDS] = Field(
        description="which verb best describes what the player intends")
    target: str | None = Field(
        None, description="room, item, mirror or person — in the player's words")
    using: str | None = Field(
        None, description="what with: an item in the player's hands")
    about: str | None = Field(None, description="what the conversation is about")
    dc: int | None = Field(
        None, ge=5, le=25,
        description="difficulty for persuade: how hard this person is to move. "
                    "This is the difficulty, not the result")
    manner: list[str] = Field(
        default_factory=list,
        description=f"how the player is doing it, from this list: {', '.join(MANNER)}")
    intent: str | None = Field(
        None, description="for freeform: what the player wanted, in their words")

    def to_call(self) -> tuple[str, dict[str, Any]]:
        """Перевод в вызов движка. Вот и весь мост между проводом и кодом."""
        t, u = self.target or "", self.using or ""
        manner = tuple(m for m in self.manner if m in MANNER)
        match self.kind:
            case "move":
                return "move", {"to": t, "actions": manner}
            case "look":
                return "look", {"target": t}
            case "take":
                return "take", {"item": t}
            case "cover":
                return "cover", {"mirror": t, "using": u}
            case "uncover":
                return "uncover", {"mirror": t}
            case "wear_on_head":
                return "wear_on_head", {"using": u}
            case "remove_from_head":
                return "remove_from_head", {}
            case "extinguish":
                return "extinguish", {"target": t}
            case "light":
                return "light", {"target": t, "using": u}
            case "cut":
                return "cut", {"target": t, "using": u}
            case "unlock":
                return "unlock", {"target": t}
            case "talk":
                return "talk", {"npc": t, "about": self.about or ""}
            case "persuade":
                return "persuade", {"npc": t, "dc": self.dc or 14}
            case "meta":
                return "meta", {"question": self.intent or t}
            case _:
                return "freeform", {"intent": self.intent or t}


class ProposedTurn(BaseModel):
    """Один ход игрока = одно ИЛИ НЕСКОЛЬКО действий подряд.

    Люди пишут «иду в коридор и снимаю зеркала» — это два действия,
    и схема на одно их молча теряла: выполнялось что-то одно, а проза
    пыталась описать оба. Отсюда вся бессвязность в первых партиях.

    Больше трёх не берём: длинная цепочка почти всегда значит, что
    игрок строит план, а не делает ход, и половина сорвётся на первом же
    провале.
    """

    actions: list[ProposedAction] = Field(
        min_length=1, max_length=3,
        description="the actions in the order the player wrote them")


# Персоны тут нет намеренно. Этот вызов — перевод, а не сочинение:
# тон, законы мира и примеры стиля на выбор глагола не влияют никак,
# а стоят восьми килобайт на каждом ходу.
PROMPT = """You parse a player's sentence in a text game and translate it
into engine actions.

{scene}

The player wrote: {player_text}

Split the sentence into actions in the order they are written. "I go to the
corridor and look around" is two actions: move, then look. A single action
is a list of one.

You do NOT decide whether an action succeeded, and you name no numbers except
the difficulty of a persuasion. Refer only to what is listed above: invented
items and rooms do not exist.

If the player is asking about the game itself — where can I go, what am I
carrying, how much is left — that is kind=meta, not an action in the world.
If the intent fits no verb at all, use freeform."""


def propose(llm: LLM, state: GameState, story: Story,
            player_text: str, *, retries: int = 1) -> list[ProposedAction]:
    """Перевести фразу игрока в цепочку действий.

    Невалидный ответ — не катастрофа: один повтор, потом freeform.
    Петля повторов без потолка — верный способ сжечь квоту за минуту
    и подвесить интерфейс.
    """
    prompt = PROMPT.format(scene=context.brief(state), player_text=player_text)
    for _ in range(retries + 1):
        turn = llm.structured(prompt, ProposedTurn)
        if turn is not None and turn.actions:
            return turn.actions
    return [ProposedAction(kind="freeform", intent=player_text)]
