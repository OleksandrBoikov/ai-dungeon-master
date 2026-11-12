"""
Долг: единственное место, где модель что-то ПРИДУМЫВАЕТ для сюжета.

Игрок пишет предысторию своими словами, модель выводит из неё кредитора
и сумму, и они подставляются в стартовую сцену.

Жёсткое ограничение: придуманное не должно ни на что влиять дальше.
Форма зафиксирована автором — долг разорительный, эта работа его
закрывает, — а кто и почему остаётся краской. Иначе половина сюжета
начнёт зависеть от того, что модель выдумала на нулевом ходу, и это
станет невозможно ни протестировать, ни воспроизвести.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from game.llm import LLM

# The default lands inside "a man from {organisation} — the kind that does
# not forgive a debt", so it stays short and does not repeat what follows.
DEFAULTS = {"amount": "two hundred", "organisation": "a counting house"}


class Debt(BaseModel):
    amount: str = Field(
        description="the number written out in words: \"two hundred\", "
                    "\"four hundred\"")
    organisation: str = Field(
        description="who he owes, with its article — it follows \"a man "
                    "from\": \"a counting house\", \"the harbour crews\"")


PROMPT = """The player invented a backstory for himself:

{backstory}

From it, work out who he owes and how much. The debt is ruinous — large
enough that paying it in money is impossible. The creditor should follow from
the backstory: a former sailor owes the harbour, a former servant owes the
house he served.

No mysticism, and nothing about the manor, the portrait or the mirrors: this
is an ordinary earthly debt and that is all anyone knows about it."""


def generate(llm: LLM, backstory: str) -> dict[str, str]:
    """Вернуть подстановки для опенинга. При любой осечке — умолчания.

    Партия не должна падать из-за того, что модель не ответила на
    декоративный вызов.
    """
    if not backstory.strip():
        return dict(DEFAULTS)
    debt = llm.structured(PROMPT.format(backstory=backstory.strip()), Debt)
    if debt is None:
        return dict(DEFAULTS)
    return {"amount": debt.amount.strip(),
            "organisation": debt.organisation.strip()}


def fill(template: str, values: dict[str, str]) -> str:
    """Подставить, не ломаясь на незнакомых фигурных скобках."""
    def swap(match: re.Match[str]) -> str:
        return values.get(match.group(1), match.group(0))
    return re.sub(r"\{(\w+)\}", swap, template)
