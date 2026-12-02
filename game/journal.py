"""
M3. Журнал партий: SQLite, дописывание в конец, воспроизведение.

ЧТО ИМЕННО ЗАПИСЫВАЕТСЯ — здесь всё решение.

Соблазн очевидный: сохранять состояние мира после каждого хода. Так
делать не надо. Состояние большое, оно дублирует само себя из хода в ход,
и по нему нельзя ответить на вопрос «почему так вышло» — только «что
в итоге».

Пишем вместо этого ВХОДЫ. Движок детерминирован: одни и те же мир,
сюжет, зерно и последовательность действий дают один и тот же результат
всегда. Значит партия полностью описывается зерном и списком действий,
а состояние из них выводится. Журнал одной партии — пара килобайт.

Отсюда же следует, где проходит граница. Записываются действия ПОСЛЕ
propose, то есть уже разобранные, а не фразы игрока. Модель недетерминирована
и на той же фразе завтра ответит иначе; разобранное действие — нет.
Поэтому воспроизведение не делает ни одного вызова модели: оно не
переигрывает партию, а пересчитывает её.

Три следствия, которые стоит держать в голове:

* Зерно обязательно. Партия без зерна невоспроизводима в принципе,
  поэтому журнал его назначает сам, если игра не задала.
* Контент входит в отпечаток. Поменяешь world.yaml — старые журналы
  перестанут сходиться, и честнее отказаться, чем молча выдать другое.
* Проза хранится, но в воспроизведении не участвует. Она для чтения
  глазами и для будущих эвалов, а не часть истины.
"""

from __future__ import annotations

import hashlib
import json
import random
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from game.engine import Engine, run_actions
from game.models import DEFAULT_WORLD, PROJECT_ROOT
from game.propose import ProposedAction
from game.story import DEFAULT_STORY

DEFAULT_DB = PROJECT_ROOT / "games.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS games (
    id           TEXT PRIMARY KEY,
    started_at   TEXT    NOT NULL,
    seed         INTEGER NOT NULL,
    backstory    TEXT    NOT NULL DEFAULT '',
    fingerprint  TEXT    NOT NULL,
    ending       TEXT
);
CREATE TABLE IF NOT EXISTS turns (
    game_id      TEXT    NOT NULL REFERENCES games(id),
    n            INTEGER NOT NULL,
    player_text  TEXT    NOT NULL,
    actions      TEXT    NOT NULL,
    prose        TEXT    NOT NULL DEFAULT '',
    PRIMARY KEY (game_id, n)
);
"""


def fingerprint() -> str:
    """Отпечаток контента. Журнал без него — обещание, которое нельзя сдержать."""
    h = hashlib.sha256()
    for path in (DEFAULT_WORLD, DEFAULT_STORY):
        h.update(path.read_bytes())
    return h.hexdigest()[:16]


class ContentChanged(RuntimeError):
    """Мир изменился с момента записи — воспроизвести нельзя."""


@dataclass(frozen=True)
class GameRow:
    id: str
    started_at: str
    seed: int
    backstory: str
    fingerprint: str
    ending: str | None
    turns: int

    @property
    def replayable(self) -> bool:
        return self.fingerprint == fingerprint()


class Journal:
    """Одна база на сколько угодно партий. Пишется только в конец."""

    def __init__(self, path=DEFAULT_DB):
        self.path = path
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.commit()

    def close(self) -> None:
        self.db.close()

    # -- запись ---------------------------------------------------------------

    def start(self, seed: int | None = None, backstory: str = "") -> tuple[str, int]:
        """Завести партию. Возвращает её id и зерно — назначенное, если не дали.

        Зерно назначается здесь, а не в игре, именно потому, что без него
        запись бессмысленна: воспроизвести партию будет нечем.
        """
        if seed is None:
            seed = random.randrange(2**31)
        game_id = uuid.uuid4().hex[:12]
        self.db.execute(
            "INSERT INTO games (id, started_at, seed, backstory, fingerprint) "
            "VALUES (?, ?, ?, ?, ?)",
            (game_id, datetime.now(timezone.utc).isoformat(timespec="seconds"),
             seed, backstory, fingerprint()))
        self.db.commit()
        return game_id, seed

    def record(self, game_id: str, n: int, player_text: str,
               actions: list[ProposedAction], prose: str = "") -> None:
        """Записать ход. Вызывается после того, как движок всё посчитал."""
        self.db.execute(
            "INSERT OR REPLACE INTO turns (game_id, n, player_text, actions, prose) "
            "VALUES (?, ?, ?, ?, ?)",
            (game_id, n, player_text,
             json.dumps([a.model_dump() for a in actions]), prose))
        self.db.commit()

    def finish(self, game_id: str, ending: str) -> None:
        self.db.execute("UPDATE games SET ending = ? WHERE id = ?",
                        (ending, game_id))
        self.db.commit()

    # -- чтение ---------------------------------------------------------------

    def games(self) -> list[GameRow]:
        rows = self.db.execute(
            "SELECT g.*, (SELECT COUNT(*) FROM turns t WHERE t.game_id = g.id) "
            "AS turns FROM games g ORDER BY g.started_at DESC").fetchall()
        return [GameRow(**dict(r)) for r in rows]

    def game(self, game_id: str) -> GameRow:
        for row in self.games():
            if row.id == game_id:
                return row
        raise KeyError(f"нет партии {game_id!r}")

    def actions(self, game_id: str) -> list[tuple[str, list[ProposedAction]]]:
        rows = self.db.execute(
            "SELECT player_text, actions FROM turns WHERE game_id = ? ORDER BY n",
            (game_id,)).fetchall()
        return [(r["player_text"],
                 [ProposedAction.model_validate(a) for a in json.loads(r["actions"])])
                for r in rows]

    # -- воспроизведение ------------------------------------------------------

    def replay(self, game_id: str, *, upto: int | None = None) -> Engine:
        """Пересчитать партию из журнала. Ни одного вызова модели.

        upto — остановиться после N-го хода. Так ловится ход, на котором
        всё пошло не туда: бинарный поиск по партии вместо чтения логов.
        """
        row = self.game(game_id)
        if not row.replayable:
            raise ContentChanged(
                f"партия {game_id} записана на контенте {row.fingerprint}, "
                f"сейчас {fingerprint()}. Мир изменился — числа не сойдутся.")

        engine = Engine(rng=random.Random(row.seed))
        for n, (_, actions) in enumerate(self.actions(game_id), 1):
            run_actions(engine, actions)
            if upto is not None and n >= upto:
                break
        return engine
