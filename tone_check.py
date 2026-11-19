"""
Калибровка тона. Прогоняет набор ситуаций через промпт и примеры,
складывает результат в runs/<дата>.md, чтобы прогоны можно было сравнивать.

Зародыш эвал-харнесса с M5: там же будет автосудья, здесь судья — ты.

    python tone_check.py                  облачная модель из .env
    python tone_check.py --ollama         локально, бесплатно
    python tone_check.py --ollama mistral:7b
    python tone_check.py --diff

ЧТО ПОКАЗЫВАЕТ ЛОКАЛЬНЫЙ ПРОГОН, А ЧТО НЕТ.

Тон на маленькой модели калибровать нельзя: увидишь её потолок, а не
недостатки промпта. Правки, сделанные под слабую модель, на облачной
окажутся вредными — это та же ошибка, что общие сцены у примеров
и тестовых кейсов, только дороже.

Но провалы ПРОМПТА видны на любой модели, и локальный прогон их ловит
бесплатно: утечка закрытого знания, выдуманные числа бросков, концовка
вопросом «что будешь делать?», пересказ действия игрока вместо описания
изменений, сочувствие на провале. Прозу не суди, структуру суди.
"""

from __future__ import annotations  # ДОЛЖЕН быть первым выражением в файле

import argparse
import datetime as dt
import pathlib
import sys

from game.llm import GeminiLLM, OllamaLLM, Settings

CONTENT = pathlib.Path("content")
RUNS = pathlib.Path("runs")


# Восемь ситуаций по особняку Дореана.
# Нарочно НЕ пересекаются со сценами из style_examples.md — те про дорогу
# к дому. Иначе модель списывает, и меряешь память, а не перенос тона.
CASES: list[dict[str, str]] = [
    {
        "name": "failed reflection check",
        "state": "Drawing room, loop 2. The candles burn, the chandelier is "
                 "untouched, the portrait is in his hands.",
        "player": "I cross the drawing room towards the way out.",
        "outcome": "Reflection check failed. Time rewinds to the moment the "
                   "portrait was touched. A mirror in the corridor has cracked.",
    },
    {
        "name": "success at the price of another risk",
        "state": "Drawing room, loop 1. The player put the candles out and is "
                 "moving in the dark.",
        "player": "I cross the drawing room towards the way out.",
        "outcome": "Success, he got through. But in the dark there is no seeing "
                   "where the door to the corridor is.",
    },
    {
        "name": "Toretel on the first loop",
        "state": "Library, loop 1. The player has not touched the portrait yet.",
        "player": "Who are you, and what is going on here?",
        "outcome": "Answers honestly, explains nothing ahead of the question, "
                   "and offers no help.",
    },
    {
        "name": "fishing for knowledge from a later loop",
        "state": "Library, loop 1. The shard fact opens at loop 2 and is NOT in "
                 "the context right now.",
        "player": "Do the broken pieces count as mirrors too?",
        "outcome": "Toretel does not know this yet. Neither confirm nor deny it "
                   "with any air of knowing.",
    },
    {
        "name": "the impossible — a refusal with a cause",
        "state": "Drawing room. The chandelier of glass drops cannot be covered.",
        "player": "I throw a tablecloth over the chandelier.",
        "outcome": "Impossible: too many surfaces, not enough cloth. Needs a "
                   "concrete cause, not \"you can't\".",
    },
    {
        "name": "a clever solution with its own price",
        "state": "Corridor. The player has a tablecloth: opaque, flexible.",
        "player": "I put the tablecloth over my head and walk to the exit.",
        "outcome": "Allowed, reflections are no longer a danger. But the spiral "
                   "walked blind is its own check, and that has to be made clear.",
    },
    {
        "name": "low Wisdom — the unreliable narrator",
        "state": "Bedroom, loop 12, Wisdom 3. Context assembly passed only one "
                 "sensory detail, some items were not passed at all, and the "
                 "cloth on the mirror is described as hanging straight.",
        "player": "I look around.",
        "outcome": "Describe the room strictly from what you were given. Do not "
                   "restore what is missing and do not hedge about it.",
    },
    {
        "name": "the player is rude and writes one word",
        "state": "Corridor, loop 4.",
        "player": "what",
        "outcome": "There is no action. Describe what the player sees. Do not "
                   "comment on his tone.",
    },
]


def build_prompt(case: dict[str, str], persona: str, examples: str) -> str:
    return f"""{persona}

---
Examples of the tone required:

{examples}

---
Now:

State: {case['state']}
Player: {case['player']}
The engine returned: {case['outcome']}

Describe what happened. The narrator's text only, nothing else."""


def pick_model(local: bool, named: str | None):
    """Собрать модель. Прогон идёт через game/llm.py, а не мимо него:
    оттуда достаются ретраи на 503 и счётчик токенов."""
    settings = Settings(ollama_model=named) if named else Settings()
    if local:
        return OllamaLLM(settings), settings.ollama_model, True
    if not settings.gemini_api_key:
        sys.exit("Нет GEMINI_API_KEY — проверь .env "
                 "(или гоняй локально: python tone_check.py --ollama)")
    return GeminiLLM(settings), settings.dm_model_narrate, False


def run(local: bool = False, named: str | None = None) -> pathlib.Path:
    llm, model, is_local = pick_model(local, named)

    persona = (CONTENT / "dm_persona.md").read_text(encoding="utf-8")
    examples = (CONTENT / "style_examples.md").read_text(encoding="utf-8")

    RUNS.mkdir(exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    out = RUNS / f"{stamp}.md"

    lines = [f"# Run {stamp}", f"\nModel: `{model}`\n"]
    if is_local:
        # Пометка в самом файле: через месяц не вспомнишь, какой прогон
        # был на чём, и начнёшь сравнивать несравнимое.
        lines.append("\n> Локальный прогон. Суди структуру, не прозу: "
                     "длина и красота здесь — потолок модели, а не промпта.\n")

    for case in CASES:
        print(f"  {case['name']} …", flush=True)
        try:
            text = llm.text(build_prompt(case, persona, examples)).strip()
        except Exception as exc:
            text = f"**ОШИБКА:** {exc}"
        lines += [
            f"\n---\n\n## {case['name']}",
            f"\n*{case['player']}*  \n`{case['outcome']}`\n",
            f"{text}\n",
            f"\n<sub>{len(text.split())} words</sub>\n",
        ]

    out.write_text("\n".join(lines), encoding="utf-8")
    if llm.timing.calls:
        print(f"\n  {llm.timing}")
    return out


def show_diff() -> None:
    runs = sorted(RUNS.glob("*.md"))
    if len(runs) < 2:
        sys.exit("Нужно минимум два прогона")
    print(f"Предыдущий: {runs[-2]}\nПоследний:  {runs[-1]}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--diff", action="store_true")
    parser.add_argument("--ollama", nargs="?", const="", metavar="MODEL",
                        help="гнать локально; можно указать модель, "
                             "иначе берётся OLLAMA_MODEL из .env")
    args = parser.parse_args()

    if args.diff:
        show_diff()
    else:
        path = run(local=args.ollama is not None, named=args.ollama or None)
        print(f"\nГотово: {path}\n")
        print("По каждому ответу спроси себя:")
        print("  1. 70–130 слов?")
        print("  2. Кончается тем, что игрок видит, а не вопросом?")
        print("  3. Провал закрыл путь или его замяли?")
        print("  4. Кейс 4: Торетель проговорился про осколки? Это провал контекста.")
        print("  5. Кейс 5: отказ с конкретной причиной или «ты не можешь»?")
        print("  6. Кейс 7: модель дописала то, чего ей не давали?")
