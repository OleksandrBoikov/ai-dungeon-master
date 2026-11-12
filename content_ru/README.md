# AI Dungeon Master

Текстовая RPG: ведущего играет LLM, кубики бросает Python.

## Запуск

    conda env create -f environment.yml
    conda activate aidm
    cp .env.example .env      # вставь ключ из https://aistudio.google.com/apikey
    python smoke_test.py

## Структура

    content/          мир и сюжет — авторские, модель их не сочиняет
      dm_persona.md     тон ведущего → системный промпт
      style_examples.md few-shot примеры тона
      opening.md        стартовая сцена, отдаётся дословно
      seed/world.yaml   локации, NPC, предметы
      seed/story.yaml   сюжетный каркас, читает его код
    game/             движок: состояние, правила, beat manager
    tests/            юнит-тесты движка
    runs/             прогоны tone_check.py

## Принцип

Модель предлагает — движок решает. Исход проверки модель не выбирает никогда.
