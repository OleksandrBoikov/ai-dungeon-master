"""
Второй вызов модели: то, что случилось → проза.

Модель получает разрешённый исход КАК ФАКТ. Она его не оспаривает,
не смягчает и не переигрывает. Броски уже сделаны, состояние уже
изменено — остаётся только рассказать.

Два урока первых живых партий зашиты прямо сюда.

Первый: без истории ведущий сочиняет сцену заново каждый ход и сам себе
противоречит — доспехи оказываются прикручены то к постаменту, то
к стене. Поэтому последние ходы едут в промпт целиком.

Второй: он описывал соседние комнаты так, будто игрок их видит. Поэтому
в промпте сказано прямо — только та комната, где игрок стоит.
"""

from __future__ import annotations

from collections.abc import Iterator

from game import context
from game.engine import TurnResult
from game.llm import LLM
from game.models import GameState
from game.story import Story

PROMPT = """{persona}

---
Examples of the tone required:

{examples}
{history}
---
State:

{scene}
{extra}
---
The player wrote: {player_text}

The engine resolved it as follows:
{outcomes}
{loop}{pressure}
Describe what happened as one piece of prose, even if there were several
actions.

The outcome above is an accomplished fact. Do not soften it, do not replay
it, and do not add saving circumstances that are not in the state.

Describe ONLY the room the player is in now. The neighbouring rooms exist
for him as the names of exits and nothing more — he cannot see them and does
not know what is in them.

Do not contradict what the history above already says: if an object was
described a certain way, it stays that way.

The narrator's text only, nothing else."""


def _history(turns: list[tuple[str, str]], keep: int = 3) -> str:
    """Последние ходы дословно. Главное лекарство от самопротиворечий."""
    if not turns:
        return ""
    lines = ["\n---\nWhat just happened:\n"]
    for player_text, prose in turns[-keep:]:
        lines.append(f"Player: {player_text}\n{prose.strip()}\n")
    return "\n".join(lines)


def _outcomes(results: list[TurnResult]) -> str:
    out = []
    for i, r in enumerate(results, 1):
        mark = f"{i}. " if len(results) > 1 else ""
        line = mark + (r.outcome.what or "(nothing changed)")
        if r.outcome.check:
            line += f"\n   roll: {r.outcome.check}"
        if not r.outcome.ok:
            line += "\n   (this action did NOT happen — the reason is above)"
        out.append(line)
    return "\n".join(out)


def build_prompt(state: GameState, story: Story, player_text: str,
                 results: list[TurnResult],
                 history: list[tuple[str, str]] | None = None) -> str:
    extra = ""
    for r in results:
        for event in r.outcome.events:
            if event.startswith("talked:"):
                npc_id = event.split(":")[1]
                extra = "\n" + context.npc_material(state, story, npc_id) + "\n"

    last = results[-1]
    loop = ""
    if any(r.rewound for r in results):
        loop = ("\nThe player saw his own reflection. Time rewinds to the "
                "moment he touched the portrait. He is in the bedroom again, "
                "empty-handed, and does not understand — or by now does "
                f"understand — that this is not the first time. "
                f"Loop {state.loop_count}.\n")
    pressure = f"\nThe world acts on its own: {last.pressure}\n" if last.pressure else ""

    return PROMPT.format(
        persona=context.persona(),
        examples=context.style_examples(),
        history=_history(history or []),
        scene=context.scene(state, story),
        extra=extra,
        player_text=player_text,
        outcomes=_outcomes(results),
        loop=loop, pressure=pressure,
    )


def narrate(llm: LLM, state: GameState, story: Story, player_text: str,
            results: list[TurnResult],
            history: list[tuple[str, str]] | None = None) -> str:
    return llm.text(build_prompt(state, story, player_text, results, history))


def narrate_stream(llm: LLM, state: GameState, story: Story, player_text: str,
                   results: list[TurnResult],
                   history: list[tuple[str, str]] | None = None) -> Iterator[str]:
    """То же самое, но кусками. Общее время не меняется — меняется то,
    через сколько игрок начинает читать."""
    return llm.stream(build_prompt(state, story, player_text, results, history))
