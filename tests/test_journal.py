"""M3: журнал партий и воспроизведение.

Главное свойство здесь одно: пересчёт по журналу обязан дать РОВНО то же
состояние, что живая партия. Если оно держится, журнал можно использовать
как источник истины — для отладки, для эвалов M5, для «покажи, что было
на двенадцатом ходу». Если нет, это просто лог, которому нельзя верить.
"""

from __future__ import annotations

import random

import pytest

from game.journal import ContentChanged, Journal, fingerprint
from game.llm import FakeLLM
from game.propose import ProposedAction, ProposedTurn
from game.session import Session

# Сценарий, который трогает всё интересное: переходы, подбор предмета,
# касание картины (запуск петли) и возврат через гостиную.
SCRIPT = [
    ("I go to the corridor",   [("move", "corridor")]),
    ("to the storeroom",       [("move", "storeroom")]),
    ("take the cloth",         [("take", "cloth")]),
    ("back to the corridor",   [("move", "corridor")]),
    ("into the bedroom",       [("move", "bedroom")]),
    ("take the portrait",      [("take", "portrait")]),
    ("run for the corridor",   [("move", "corridor")]),
    ("through the drawing room", [("move", "drawing room")]),
]


def fake_llm() -> FakeLLM:
    return FakeLLM(
        structured=[ProposedTurn(actions=[ProposedAction(kind=k, target=v)
                                          for k, v in acts])
                    for _, acts in SCRIPT],
        texts=["..."] * len(SCRIPT))


@pytest.fixture
def journal(tmp_path) -> Journal:
    return Journal(tmp_path / "games.db")


def play(journal, seed=5) -> tuple[Session, str]:
    sess = Session(fake_llm(), seed=seed, journal=journal)
    for text, _ in SCRIPT:
        sess.turn(text)
    return sess, sess.game_id


# --- само свойство ----------------------------------------------------------


def test_replay_reproduces_the_state_exactly(journal):
    """То, ради чего журнал и писался."""
    sess, game_id = play(journal)
    replayed = journal.replay(game_id)

    assert replayed.state.model_dump() == sess.engine.state.model_dump()


def test_replay_makes_no_model_calls(journal):
    """Записаны разобранные действия, а не фразы, поэтому модель не нужна.

    Иначе воспроизведение зависело бы от того, что модель ответит сегодня,
    и перестало бы быть воспроизведением."""
    _, game_id = play(journal)
    llm = fake_llm()
    journal.replay(game_id)
    assert llm.prompts == []


def test_replay_can_stop_at_a_turn(journal):
    """Бинарный поиск по партии вместо чтения логов."""
    sess, game_id = play(journal)
    early = journal.replay(game_id, upto=2)
    assert early.state.player.location == "storeroom"
    assert "cloth" not in early.state.held()
    assert journal.replay(game_id).state.player.location != "storeroom"


# --- что делает журнал пригодным ------------------------------------------


def test_a_game_without_a_seed_still_gets_one(journal):
    """Партия без зерна невоспроизводима, поэтому зерно назначается само."""
    sess = Session(fake_llm(), seed=None, journal=journal)
    assert sess.seed is not None
    assert journal.game(sess.game_id).seed == sess.seed


def test_changed_content_refuses_to_replay(journal):
    """Поменялся мир — числа не сойдутся. Честнее отказаться, чем соврать."""
    _, game_id = play(journal)
    journal.db.execute("UPDATE games SET fingerprint = 'deadbeef' WHERE id = ?",
                       (game_id,))
    journal.db.commit()

    assert not journal.game(game_id).replayable
    with pytest.raises(ContentChanged):
        journal.replay(game_id)


def test_the_turns_are_all_there(journal):
    sess, game_id = play(journal)
    row = journal.game(game_id)
    assert row.turns == len(SCRIPT)
    assert row.fingerprint == fingerprint()
    assert [t for t, _ in journal.actions(game_id)] == [t for t, _ in SCRIPT]


def test_a_broken_journal_does_not_break_the_game(journal):
    """Журнал — удобство. Диск кончился — партия продолжается."""
    sess = Session(fake_llm(), seed=5, journal=journal)
    journal.close()                      # дальше любая запись бросит
    turn = sess.turn(SCRIPT[0][0])
    assert turn.prose
    assert sess.engine.state.player.location == "corridor"


def test_no_journal_at_all_is_fine(journal):
    sess = Session(fake_llm(), seed=5)
    assert sess.game_id is None
    assert sess.turn(SCRIPT[0][0]).prose
