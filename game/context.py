"""
Что модель видит. Единственное место, где собирается промпт.

Главное правило: **чего здесь нет, того для модели не существует.**
Тайну Торетеля не охраняют инструкцией «не проговорись» — её просто
не кладут в контекст, пока не откроется нужный виток.
"""

from __future__ import annotations

import pathlib

from game.models import PROJECT_ROOT, GameState, Light
from game.story import Story

CONTENT = PROJECT_ROOT / "content"


def _read(name: str) -> str:
    path = CONTENT / name
    return path.read_text(encoding="utf-8") if path.exists() else ""


def persona() -> str:
    """Тон ведущего и законы мира. Одинаков на каждом ходу, кэшируется."""
    return _read("dm_persona.md")


def style_examples() -> str:
    """Few-shot. Переносит тон на порядок лучше, чем его описание."""
    return _read("style_examples.md")


def opening() -> str:
    """Стартовая сцена. Отдаётся игроку дословно."""
    text = _read("opening.md")
    return text.split("---", 1)[-1].strip() if "---" in text else text.strip()


def sensory_budget(wisdom: int) -> int:
    """Сколько зацепок уедет в описание комнаты.

    Задел под M4: падающая Мудрость обедняет не характеристику в углу
    экрана, а сам рассказ. Пока только количество деталей; враньё
    в одной из них появится вместе с retrieval.
    """
    if wisdom >= 10:
        return 3
    if wisdom >= 6:
        return 2
    return 1


def scene(state: GameState, story: Story) -> str:
    """Состояние, пересказанное для модели. Только то, что она вправе знать."""
    loc = state.locations[state.player.location]
    beat = story.active_beat(state)

    mirrors = [m for m in state.mirrors.values() if m.location == loc.id]
    items = [i for i in state.items.values()
             if i.location == loc.id and not i.hidden_under]
    npcs = [n for n in state.npcs.values() if n.location == loc.id]
    budget = sensory_budget(state.player.abilities["wis"])

    lines = [
        f"Room: {loc.name}. {loc.description.strip()}",
        f"Exits: {', '.join(state.locations[e].name for e in loc.exits if e in state.locations) or 'outside'}",
    ]
    if loc.sensory:
        lines.append("Details: " + "; ".join(loc.sensory[:budget]))
    if mirrors:
        lines.append("Reflecting here: " + ", ".join(
            f"{m.name} ({m.state.value}{', covered' if m.covered else ''})"
            for m in mirrors))
    if items:
        lines.append("Items: " + ", ".join(i.name for i in items))
    if npcs:
        lines.append("People: " + ", ".join(n.name for n in npcs))

    held = [state.items[i].name for i in state.held()]
    lines.append(f"In hands: {', '.join(held) or 'nothing'}")
    lines.append("Light: " + _light(state, loc.id))
    lines.append(f"Loop: {state.loop_count}. Wisdom: {state.player.abilities['wis']}.")
    if state.player.blindfolded:
        lines.append("The player has cloth over his head — he sees nothing.")
    if beat:
        lines.append(f"Scene: {beat.summary.strip()}")
    return "\n".join(lines)


def _light(state: GameState, location_id: str) -> str:
    """Три состояния, а не два. До касания картины дом в полутьме —
    именно поэтому первый виток можно спокойно разведать."""
    if location_id in state.dark_rooms:
        return "dark, the player put the candles out"
    if state.light is Light.BLAZING:
        return "every candle is burning"
    return "dim, the candles are not lit"


def brief(state: GameState) -> str:
    """Сцена для propose. Только имена, никакой прозы.

    Переводчику фразы в глагол не нужны ни законы мира, ни правила тона,
    ни примеры стиля — ему нужно знать, на что можно сослаться. Полная
    персона в этом вызове была чистым расточительством: восемь килобайт
    на каждом ходу ради задачи, которая решается двумя сотнями байт.
    """
    loc = state.locations[state.player.location]
    here = lambda xs: ", ".join(xs) or "—"

    lines = [
        f"Player in: {loc.name}",
        "Exits: " + here([state.locations[e].name for e in loc.exits
                          if e in state.locations] + (["outside"] if loc.is_exit else [])),
        "Mirrors here: " + here([m.name for m in state.mirrors.values()
                                 if m.location == loc.id]),
        "Items here: " + here([i.name for i in state.items.values()
                               if i.location == loc.id and not i.hidden_under]),
        "People here: " + here([n.name for n in state.npcs.values()
                                if n.location == loc.id]),
        "In hands: " + here([state.items[i].name for i in state.held()]),
    ]
    if state.player.blindfolded:
        lines.append("Cloth over the head — the player sees nothing.")
    return "\n".join(lines)


def npc_material(state: GameState, story: Story, npc_id: str) -> str:
    """Что персонаж может сказать НА ЭТОМ витке.

    Закрытое знание сюда не попадает вовсе. Это не фильтр поверх промпта,
    а отсутствие строк в нём — единственный надёжный способ.
    """
    npc = state.npcs.get(npc_id)
    if npc is None:
        return ""
    knows = list(npc.knows) + story.knowledge_for(state, npc_id)
    return "\n".join([
        f"{npc.name}: {npc.one_line.strip()}",
        f"Wants: {npc.wants}",
        "Knows and may say: " + "; ".join(knows),
        "Never: " + "; ".join(npc.will_never),
        f"Bearing: {(npc.behavior or '').strip()}",
        f"Tone: {(npc.tone_warning or '').strip()}",
    ])
