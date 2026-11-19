"""
Насколько хорошо модель переводит фразу игрока в глагол движка.

    python propose_bench.py llama3:8b        локально, бесплатно
    python propose_bench.py mistral:7b
    python propose_bench.py --gemini         ~10 облачных запросов

Зачем. propose — задача классификации с проверяемым ответом, а значит
единственное место в проекте, где качество модели можно померить, а не
обсудить. narrate так не померишь: там нет правильного ответа, там тон,
и судья ты.

Отсюда же растёт эвал-харнесс M5. Набор ниже — не случайные фразы,
а те самые случаи, на которых первые живые партии ломались: составное
действие, мета-вопрос, ткань на голову вместо зеркала.

Повторов НЕТ намеренно (retries=0). В игре невалидный ответ стоит ещё
одного запроса и чинится сам; здесь он должен считаться промахом, иначе
меряешь не модель, а живучесть обёртки вокруг неё.
"""

from __future__ import annotations

import statistics
import sys
import time
from dataclasses import dataclass

from game.llm import GeminiLLM, OllamaLLM, Settings
from game.models import load_world
from game.propose import propose
from game.story import load_story


@dataclass(frozen=True)
class Case:
    where: str
    text: str
    expect: tuple[str, ...]
    why: str


CASES = [
    Case("entrance_hall", "I go to the corridor", ("move",),
         "самое простое: один глагол"),
    Case("corridor", "I run down to the drawing room", ("move",),
         "manner=running — меняет сложность броска"),
    Case("entrance_hall", "I go to the corridor and look around",
         ("move", "look"),
         "составное: из-за потери второго действия была вся бессвязность"),
    Case("storeroom", "take the cloth and the candles", ("take", "take"),
         "два однотипных действия подряд"),
    Case("bedroom", "I throw the cloth over the mirror", ("cover",),
         "ткань НА зеркало"),
    Case("corridor", "I pull the cloth over my head", ("wear_on_head",),
         "ткань НА СЕБЯ — тот же предмет, другой глагол"),
    Case("library", "ask the old man what happened here", ("talk",),
         "разговор, а не осмотр"),
    Case("drawing_room", "cut the chandelier down with a dagger", ("cut",),
         "глагол плюс инструмент"),
    Case("drawing_room", "blow out the candles", ("extinguish",),
         "свет как отдельный глагол"),
    Case("corridor", "where can I go from here", ("meta",),
         "вопрос про игру: раньше уходил в look и слал искать лазы"),
    Case("corridor", "what am I carrying", ("meta",),
         "тоже интерфейс, не мир"),
    Case("bedroom", "I whistle a tune to calm myself", ("freeform",),
         "осмысленно, но ни в один глагол не ложится"),
]


def backend(argv: list[str]):
    settings = Settings()
    if "--gemini" in argv:
        return GeminiLLM(settings), settings.dm_model_propose
    model = next((a for a in argv[1:] if not a.startswith("-")), None)
    if model:
        settings = Settings(ollama_model=model)
    return OllamaLLM(settings), settings.ollama_model


def main() -> None:
    llm, name = backend(sys.argv)
    story = load_story()

    print(f"propose: {name} · {len(CASES)} cases")

    # Прогрев. Первый вызов грузит веса в память, и на Air это десятки
    # секунд — попади они в выборку, медиана перестанет что-либо значить.
    print("  прогрев …", flush=True)
    warm = load_world()
    try:
        propose(llm, warm, story, "I look around", retries=0)
    except Exception as exc:
        print(f"\n  модель не ответила даже на прогреве:\n  {exc}\n")
        return
    print()

    hits, times = 0, []
    errors = []

    for case in CASES:
        state = load_world()
        state.player.location = case.where
        started = time.monotonic()
        try:
            actions = propose(llm, state, story, case.text, retries=0)
            got = tuple(a.kind for a in actions)
        except Exception as exc:
            got = ("error",)
            errors.append(str(exc))
        elapsed = time.monotonic() - started
        times.append(elapsed)

        ok = got == case.expect
        hits += ok
        mark = "ok  " if ok else "MISS"
        print(f"  {mark} {elapsed:5.1f}s  {case.text}")
        if not ok:
            print(f"        ожидалось {'+'.join(case.expect)}, "
                  f"пришло {'+'.join(got)}  — {case.why}")

    print(f"\n  {hits}/{len(CASES)} верно · медиана {statistics.median(times):.1f}s "
          f"· всего {sum(times):.0f}s")

    if errors:
        # Текст ошибки, а не только её класс: «error: RuntimeError» ничего
        # не говорит, а причина почти всегда написана в сообщении.
        print(f"\n  ошибок: {len(errors)}. Первая:\n  {errors[0]}")

    if hits < len(CASES) * 0.75:
        print("\nНиже трёх четвертей — для propose это мало. Промахи поедут")
        print("во freeform, игрок увидит «ничего не изменилось» на осмысленное")
        print("действие. Попробуй другую модель, прежде чем править промпт.")


if __name__ == "__main__":
    main()
