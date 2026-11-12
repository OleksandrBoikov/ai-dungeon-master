"""
Проверка окружения: работает ли связка Pydantic + структурированный вывод LLM.

Это миниатюра propose-шага из плана. Модель НЕ решает исход — она возвращает
объект Check с полем dc (сложность). Бросок делает Python.

    python smoke_test.py
"""

from typing import Literal

from google import genai
from pydantic import BaseModel, Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict
from rich.console import Console

import logging

for _n in ("google_genai.models", "google.genai.models"):
    logging.getLogger(_n).setLevel(logging.ERROR)

console = Console()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    gemini_api_key: str
    dm_model_propose: str = "gemini-2.5-flash"


class Check(BaseModel):
    """Что DM имеет право предложить. Обрати внимание: исхода тут нет."""

    ability: Literal["str", "dex", "con", "int", "wis", "cha"]
    skill: str = Field(description="например stealth, persuasion, athletics")
    dc: int = Field(ge=5, le=25, description="сложность, не результат")
    on_success: str = Field(description="что произойдёт при успехе, одно предложение")
    on_failure: str = Field(description="что произойдёт при провале, одно предложение")


SCENE = """\
Ты ведущий настольной игры. Игрок — плут 2 уровня, DEX +3, владеет Скрытностью.
Сцена: тускло освещённый коридор, стражник дремлет у запертой двери,
на поясе у него связка ключей.
Игрок говорит: "Прокрадываюсь мимо и снимаю ключи с пояса."

Определи проверку. Только проверку — исход не твоё дело.\
"""


def main() -> None:
    try:
        settings = Settings()
    except ValidationError:
        console.print("[bold red]Нет GEMINI_API_KEY[/]  →  ")
        raise SystemExit(1)

    client = genai.Client(api_key=settings.gemini_api_key)


    available = [
        m.name.removeprefix("models/")
        for m in client.models.list()
        if "generateContent" in (m.supported_actions or [])
    ]
    console.print(f"[dim]Доступно моделей: {len(available)}[/]")
    if settings.dm_model_propose not in available:
        console.print(f"[bold red]Модель {settings.dm_model_propose} недоступна.[/]")
        console.print(f"Доступные: {', '.join(sorted(available)[:12])} …")
        console.print("Поправь DM_MODEL_PROPOSE в .env")
        raise SystemExit(1)

    # 2. Propose: модель возвращает валидированный объект, а не текст
    response = client.models.generate_content(
        model=settings.dm_model_propose,
        contents=SCENE,
        config={"response_mime_type": "application/json", "response_schema": Check},
    )
    check: Check = response.parsed

    console.print()
    console.print("[bold]DM предложил проверку[/]")
    console.print(f"  {check.skill} ({check.ability.upper()}), DC {check.dc}")
    console.print(f"  [green]успех:[/] {check.on_success}")
    console.print(f"  [red]провал:[/] {check.on_failure}")

    # 3. Resolve: бросок делает Python. Модель этого числа не видела.
    import random

    roll = random.randint(1, 20)
    total = roll + 3  # DEX +3
    outcome = "успех" if total >= check.dc else "провал"

    console.print()
    console.print(f"[bold]Движок бросил[/]  d20={roll} +3 = {total}  vs DC {check.dc}  →  [bold]{outcome}[/]")
    console.print()
    console.print("[bold green]Окружение работает.[/] Это и есть граница детерминизма из плана.")


if __name__ == "__main__":
    main()
