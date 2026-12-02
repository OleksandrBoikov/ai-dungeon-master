"""
Партия целиком: модель → движок → модель.

Единственное место, где все три части встречаются. Обрати внимание,
как мало тут кода: движок за M1 написан так, что подключение модели
оказалось склейкой, а не переделкой.
"""

from __future__ import annotations

import logging
import random
from collections.abc import Iterator
from dataclasses import dataclass, field

from game import context, debt
from game.engine import Engine, TurnResult, run_actions
from game.llm import LLM
from game.narrate import narrate, narrate_stream
from game.propose import ProposedAction, propose

HISTORY_KEEP = 3


@dataclass
class Turn:
    player_text: str
    actions: list[ProposedAction]
    results: list[TurnResult]
    prose: str
    timing: str = ""

    @property
    def last(self) -> TurnResult:
        return self.results[-1]

    @property
    def rewound(self) -> bool:
        return any(r.rewound for r in self.results)

    @property
    def ending(self):
        return next((r.ending for r in self.results if r.ending), None)

    @property
    def debug(self) -> str:
        """Что произошло на самом деле — для отладочной панели.

        Видеть одновременно прозу и механику бесценно: расхождение между
        ними — первое, что ломается, и единственный способ это заметить.
        """
        bits = []
        for action, result in zip(self.actions, self.results):
            kind, kw = action.to_call()
            args = ", ".join(f"{k}={v!r}" for k, v in kw.items() if v)
            mark = "" if result.outcome.ok else " ✗"
            bits.append(f"{kind}({args}){mark}")
            if result.outcome.check:
                bits.append(str(result.outcome.check))
        if self.rewound:
            bits.append("LOOP")
        if self.ending:
            bits.append(f"ENDING: {self.ending.id}")
        if self.timing:
            bits.append(self.timing)
        return " · ".join(bits)


class Session:
    def __init__(self, llm: LLM, seed: int | None = None,
                 backstory: str = "", journal=None):
        self.llm = llm
        self.journal = journal
        # Зерно назначает журнал, если партия его не задала: без зерна
        # запись невоспроизводима, а молча писать бесполезный журнал хуже,
        # чем не писать никакого.
        if journal is not None:
            self.game_id, seed = journal.start(seed, backstory)
        else:
            self.game_id = None
        self.seed = seed
        self.engine = Engine(rng=random.Random(seed))
        self.turns: list[Turn] = []
        self.debt = (debt.generate(llm, backstory) if backstory
                     else dict(debt.DEFAULTS))

    @property
    def opening(self) -> str:
        """Первая сцена отдаётся дословно — модель её не пишет.

        Единственное, что в ней от модели, — сумма и кредитор, выведенные
        из предыстории игрока. Остальное авторский текст, и он же работает
        самым сильным few-shot из всех.
        """
        return debt.fill(context.opening(), self.debt)

    @property
    def history(self) -> list[tuple[str, str]]:
        """Последние ходы дословно — лекарство от самопротиворечий ведущего."""
        return [(t.player_text, t.prose) for t in self.turns[-HISTORY_KEEP:]]

    # -- ход ------------------------------------------------------------------

    def _run(self, player_text: str) -> tuple[list[ProposedAction], list[TurnResult]]:
        """Разобрать фразу и выполнить получившуюся цепочку.

        Само правило «докуда выполнять» живёт в engine.run_actions: его
        делит с нами воспроизведение из журнала, и две копии разъехались бы.
        """
        eng = self.engine
        actions = propose(self.llm, eng.state, eng.story, player_text)
        results = run_actions(eng, actions)
        return actions[:len(results)], results

    def turn(self, player_text: str) -> Turn:
        self._reset_timing()
        actions, results = self._run(player_text)
        prose = narrate(self.llm, self.engine.state, self.engine.story,
                        player_text, results, self.history)
        turn = Turn(player_text, actions, results, prose, self._timing())
        self.turns.append(turn)
        self._write(turn)
        return turn

    def turn_streamed(self, player_text: str) -> Iterator[str | Turn]:
        """Ход, отдающий прозу кусками. Последним приходит сам Turn.

        Общее время то же, что у turn(). Разница в том, что игрок видит
        первое слово через полсекунды, а не через четыре, — и это
        единственная оптимизация, которую он реально почувствует.
        """
        self._reset_timing()
        actions, results = self._run(player_text)

        chunks: list[str] = []
        for piece in narrate_stream(self.llm, self.engine.state,
                                    self.engine.story, player_text,
                                    results, self.history):
            chunks.append(piece)
            yield piece

        turn = Turn(player_text, actions, results, "".join(chunks).strip(),
                    self._timing())
        self.turns.append(turn)
        self._write(turn)
        yield turn

    # -- служебное ------------------------------------------------------------

    def _write(self, turn: Turn) -> None:
        """Дописать ход в журнал. Партию ронять нельзя ни при каких бедах
        с диском: журнал — удобство, а не часть игры."""
        if self.journal is None:
            return
        try:
            self.journal.record(self.game_id, len(self.turns),
                                turn.player_text, turn.actions, turn.prose)
            if turn.ending:
                self.journal.finish(self.game_id, turn.ending.id)
        except Exception as exc:
            logging.getLogger("aidm").warning("журнал не пишется: %s", exc)

    def _reset_timing(self) -> None:
        timing = getattr(self.llm, "timing", None)
        if timing is not None:
            timing.calls.clear()

    def _timing(self) -> str:
        timing = getattr(self.llm, "timing", None)
        return str(timing) if timing and timing.calls else ""

    @property
    def over(self) -> bool:
        return bool(self.turns and self.turns[-1].ending)
