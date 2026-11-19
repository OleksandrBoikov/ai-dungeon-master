"""
Срабатывает ли implicit caching. Два запроса, один ответ на вопрос.

    python cache_check.py

Зачем отдельный скрипт. Кэш — единственная оптимизация в проекте, которую
нельзя проверить, посмотрев на код: она либо происходит на стороне
провайдера, либо нет, и узнать это можно только по счётчикам в ответе.
Всё остальное про стоимость мы считаем сами, а здесь приходится спрашивать.

Как это работает у Gemini. Implicit caching включён по умолчанию и ловит
САМЫЙ ДЛИННЫЙ ОБЩИЙ ПРЕФИКС последовательных запросов — поэтому персона
и примеры стиля стоят в начале промпта, а сцена и исход в конце. Но есть
порог: если запрос короче минимума для модели, кэш не включается вовсе.

Первый запрос кэш заполняет, второй по нему попадает. Поэтому их два.
"""

from __future__ import annotations

import random

from game import context, narrate
from game.engine import Engine
from game.llm import Settings, cloud_llm
from game.models import load_world
from game.story import load_story

# Минимум входных токенов, ниже которого implicit caching не включается.
# Цифры Google меняет вместе с моделями — сверяйся с
# https://ai.google.dev/gemini-api/docs/caching
MINIMUM = {
    # OpenAI: один порог на всё семейство, и он вдвое ниже нашего промпта —
    # поэтому здесь кэш работает, а у Gemini не работал никогда.
    "gpt-6-luna": 1024,
    "gpt-6.1-terra": 1024,
    "gpt-6.2-sol": 1024,
    "gpt-6.2-astra": 1024,
    # Gemini
    "gemini-2.5-flash": 2048,
    "gemini-2.5-pro": 2048,
    "gemini-3.6-flash": 4096,
    "gemini-3.8-flash": 4096,
    "gemini-4-argon": 4096,
}


def main() -> None:
    settings = Settings()
    llm = cloud_llm(settings)
    model = settings.dm_model_narrate

    world, story = load_world(), load_story()
    eng = Engine(state=world, story=story, rng=random.Random(5))
    results = [eng.take("look", target="")]
    prompt = narrate.build_prompt(eng.state, story, "I look around", results, [])

    prefix = context.persona() + context.style_examples()
    print(f"model:  {model}")
    print(f"prompt: {len(prompt):,} chars · cacheable prefix "
          f"{len(prefix):,} chars ({100 * len(prefix) / len(prompt):.0f}%)\n")

    for attempt in (1, 2):
        llm.timing.calls.clear()
        llm.text(prompt)
        call = llm.timing.calls[-1]
        verdict = (f"{call.cached_tokens:,} cached ({call.cached_share:.0%})"
                   if call.cached_tokens else "no cache")
        print(f"  call {attempt}: {call.prompt_tokens:,} input tokens · {verdict}")

    call = llm.timing.calls[-1]
    floor = MINIMUM.get(model)
    print()

    if call.cached_tokens:
        print("Кэш работает. Держи персону и примеры в начале промпта —")
        print("любая перестановка выше по тексту обнуляет общий префикс.")
        return

    print("Кэша нет.")
    if floor and call.prompt_tokens and call.prompt_tokens < floor:
        print(f"Причина видна: {call.prompt_tokens:,} токенов на запрос, "
              f"а минимум для {model} — {floor:,}.")
        print()
        print("Не вздумай добивать промпт до порога: платить за лишнюю")
        print("тысячу токенов ради скидки на них же — чистый убыток.")
        print("Короткий промпт и так дешевле кэшированного длинного.")
    else:
        print("Порог пройден, но попадания нет. Проверь, что персона и")
        print("примеры идут первыми и между вызовами не меняются ни на байт.")


if __name__ == "__main__":
    main()
