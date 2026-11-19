"""
Выгрузить промпты для ручной проверки в плейграунде провайдера.

    python playground_prompts.py

Зачем. Иногда модель надо посмотреть глазами, не трогая код и не тратя
вызовы из скрипта: сравнить двух кандидатов на narrate, покрутить
температуру, переписать абзац персоны и тут же увидеть результат.

Как устроена выгрузка. Персона и примеры стиля одинаковы в каждом вызове,
поэтому они едут в system.txt — его вставляешь в поле системного
сообщения ОДИН раз. Кейсы короткие и лежат отдельными файлами: их
подставляешь в пользовательское поле по очереди.

Это ровно та же сборка, что уходит в tone_check, так что прогон в
плейграунде сравним с файлами в runs/.
"""

from __future__ import annotations

import pathlib

from tone_check import CASES, build_prompt

CONTENT = pathlib.Path("content")
OUT = pathlib.Path("prompts")


def main() -> None:
    persona = (CONTENT / "dm_persona.md").read_text(encoding="utf-8")
    examples = (CONTENT / "style_examples.md").read_text(encoding="utf-8")

    OUT.mkdir(exist_ok=True)

    system = f"""{persona}

---
Examples of the tone required:

{examples}"""
    (OUT / "system.txt").write_text(system, encoding="utf-8")

    index = ["# Промпты для плейграунда", "",
             "Модель: `gpt-6-luna` против `gpt-6.1-terra`.",
             "Reasoning effort: **none** — как в игре. С другим значением",
             "сравнение с runs/ развалится.", "",
             "`system.txt` — в поле системного сообщения, один раз.",
             "Файлы ниже — в пользовательское поле, по очереди.", ""]

    for n, case in enumerate(CASES, 1):
        user = (f"State: {case['state']}\n"
                f"Player: {case['player']}\n"
                f"The engine returned: {case['outcome']}\n\n"
                "Describe what happened. The narrator's text only, "
                "nothing else.")
        slug = "".join(c if c.isascii() and (c.isalnum() or c in "-_") else "-"
                       for c in case["name"].replace(" ", "-"))
        name = f"{n:02d}-{slug.strip('-')}.txt".replace("--", "-")
        (OUT / name).write_text(user, encoding="utf-8")
        index.append(f"{n}. `{name}` — {case['name']}")

    index += ["", "## На что смотреть", "",
              "Не на красоту — на структуру. Красота это потолок модели,",
              "структура это качество промпта.", "",
              "- 70–130 слов?",
              "- Кончается тем, что игрок видит, а не вопросом?",
              "- Провал закрыл путь или его замяли сочувствием?",
              "- Кейс 4: Торетель проговорился про осколки? Их нет в его",
              "  контексте на первом витке — это утечка.",
              "- Кейс 5: отказ с физической причиной или «ты не можешь»?",
              "- Кейс 7: модель дописала то, чего ей не давали?",
              "- Числа бросков названы вслух? Не должны быть.", ""]

    (OUT / "README.md").write_text("\n".join(index), encoding="utf-8")

    # Проверка, что собранное совпадает с тем, что уходит в tone_check.
    assert build_prompt(CASES[0], persona, examples).startswith(system)

    total = len(system) + sum(
        len(p.read_text(encoding="utf-8")) for p in OUT.glob("[0-9]*.txt"))
    print(f"{OUT}/  — system.txt ({len(system):,} символов) + "
          f"{len(CASES)} кейсов")
    print(f"в плейграунд: система один раз, кейсы по очереди "
          f"(~{total // len(CASES):,} символов на прогон)")


if __name__ == "__main__":
    main()
