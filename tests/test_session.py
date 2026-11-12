"""M2: оборот хода с моделью. Ни одного сетевого вызова — только FakeLLM."""

from __future__ import annotations

import pytest

from game.llm import FakeLLM
from game.propose import ProposedAction, ProposedTurn, propose
from game.session import Session
from game.story import load_story
from game.models import load_world


def test_proposed_action_maps_onto_engine_calls():
    """Мост между плоской схемой провода и движком."""
    a = ProposedAction(kind="cover", target="mirror", using="tablecloth")
    assert a.to_call() == ("cover", {"mirror": "mirror", "using": "tablecloth"})

    b = ProposedAction(kind="move", target="corridor", manner=["running"])
    assert b.to_call() == ("move", {"to": "corridor", "actions": ("running",)})


def test_invented_manner_is_dropped():
    """Модель придумала способ, которого нет в списке — он не доезжает."""
    a = ProposedAction(kind="move", target="corridor", manner=["by teleport"])
    assert a.to_call()[1]["actions"] == ()


def test_invalid_answer_falls_back_to_freeform():
    """Главная причина, по которой повторы ограничены: иначе петля
    запросов сожжёт квоту за минуту и подвесит интерфейс."""
    llm = FakeLLM(structured=[None, None])
    actions = propose(llm, load_world(), load_story(), "I spin on the spot")
    assert [a.kind for a in actions] == ["freeform"]
    assert actions[0].intent == "I spin on the spot"
    assert len(llm.prompts) == 2          # один повтор, не больше


def test_a_full_turn_runs_without_network():
    llm = FakeLLM(
        structured=[ProposedTurn(actions=[ProposedAction(kind="move",
                                                         target="corridor")])],
        texts=["You cross into the corridor. It smells of wet stone."],
    )
    sess = Session(llm, seed=5)
    turn = sess.turn("I go to the corridor")

    assert sess.engine.state.player.location == "corridor"
    assert turn.prose.startswith("You cross into")
    assert "move(to=" in turn.debug


def test_the_narrator_is_told_the_outcome_as_fact():
    """Проза пишется ПОСЛЕ броска и по его результату. Иначе модель
    начнёт подгонять исход под красивую фразу."""
    llm = FakeLLM(structured=[ProposedTurn(actions=[ProposedAction(
                      kind="move", target="corridor")])],
                  texts=["..."])
    Session(llm, seed=5).turn("I go to the corridor")
    narrate_prompt = llm.prompts[-1]
    assert "accomplished fact" in narrate_prompt
    assert "The engine resolved it as follows:" in narrate_prompt


def test_closed_knowledge_never_reaches_the_prompt():
    """Единственный надёжный способ хранить тайну — не класть её в контекст."""
    llm = FakeLLM(structured=[ProposedTurn(actions=[ProposedAction(
                      kind="talk", target="Toretel", about="what happened here")])],
                  texts=["..."])
    sess = Session(llm, seed=5)
    sess.engine.state.player.location = "library"
    sess.turn("I ask the old man")

    prompt = llm.prompts[-1]
    assert "shards count the same" in prompt           # открыто сразу
    assert "straight through the spiral" not in prompt  # откроется на 3-м витке


def test_the_opening_is_verbatim_not_generated():
    sess = Session(FakeLLM(), seed=1)
    assert "gold" in sess.opening
    assert FakeLLM().prompts == []


def test_the_scene_knows_the_house_is_dim_before_the_painting():
    """До касания — полутьма, после — все свечи. Два разных мира,
    и модель должна описывать их по-разному."""
    from game import context
    w, st = load_world(), load_story()
    assert "the candles are not lit" in context.scene(w, st)

    w.player.location = "bedroom"
    from game.engine import Engine
    eng = Engine(state=w, story=st)
    eng.take("take", item="portrait")
    assert "every candle is burning" in context.scene(eng.state, st)


def test_the_opening_has_no_unfilled_slots():
    """Иначе игрок видит фигурные скобки в первом же абзаце."""
    import re
    sess = Session(FakeLLM(), seed=1)
    assert not re.search(r"\{\w+\}", sess.opening)


def test_the_debt_is_generated_from_the_backstory():
    from game.debt import Debt
    llm = FakeLLM(structured=[Debt(amount="four hundred",
                                   organisation="the harbour crews")])
    sess = Session(llm, seed=1, backstory="former sailor, put ashore after a fight")
    assert "four hundred gold" in sess.opening
    assert "the harbour crews" in sess.opening


def test_a_silent_model_does_not_break_the_opening():
    """Декоративный вызов не имеет права ронять партию."""
    sess = Session(FakeLLM(structured=[None]), seed=1, backstory="anyone at all")
    assert "two hundred gold" in sess.opening


# --- уроки первых живых партий ----------------------------------------------


def test_a_compound_phrase_runs_as_several_actions():
    """«Иду в коридор и осматриваюсь» — два действия, не одно.

    Раньше схема брала одно, второе молча терялось, а проза пыталась
    описать оба. Отсюда была вся бессвязность."""
    llm = FakeLLM(
        structured=[ProposedTurn(actions=[
            ProposedAction(kind="move", target="corridor"),
            ProposedAction(kind="look", target=""),
        ])],
        texts=["..."])
    turn = Session(llm, seed=5).turn("I go to the corridor and look around")
    assert [a.kind for a in turn.actions] == ["move", "look"]
    assert len(turn.results) == 2


def test_a_chain_stops_at_the_first_refusal():
    """Дальше по цепочке игрок планировал из мира, которого уже нет."""
    llm = FakeLLM(
        structured=[ProposedTurn(actions=[
            ProposedAction(kind="move", target="bedroom"),   # отсюда нельзя
            ProposedAction(kind="take", target="portrait"),
        ])],
        texts=["..."])
    turn = Session(llm, seed=5).turn("I go to the bedroom and take the portrait")
    assert len(turn.results) == 1
    assert not turn.results[0].outcome.ok
    assert "ortrait" not in turn.results[0].outcome.what


def test_a_meta_question_is_answered_from_state_not_invented():
    """«Куда я могу пойти» — вопрос про игру. Раньше ведущий отправлял
    игрока искать потайные лазы, которых в доме нет."""
    llm = FakeLLM(
        structured=[ProposedTurn(actions=[ProposedAction(
            kind="meta", intent="where can I go")])],
        texts=["..."])
    turn = Session(llm, seed=5).turn("where can I go")
    what = turn.results[0].outcome.what
    assert "Corridor" in what and "outside" in what


def test_the_narrator_is_given_the_recent_turns():
    """Без истории ведущий сочиняет сцену заново и сам себе противоречит."""
    llm = FakeLLM(
        structured=[ProposedTurn(actions=[ProposedAction(kind="look")]),
                    ProposedTurn(actions=[ProposedAction(kind="look")])],
        texts=["The armour is bolted to a wooden plinth.", "..."])
    sess = Session(llm, seed=5)
    sess.turn("I look around")
    sess.turn("I look at the armour")
    assert "wooden plinth" in llm.prompts[-1]
    assert "What just happened" in llm.prompts[-1]


def test_the_narrator_is_told_to_stay_in_this_room():
    """Он описывал соседние комнаты так, будто игрок их видит."""
    llm = FakeLLM(structured=[ProposedTurn(actions=[ProposedAction(kind="look")])],
                  texts=["..."])
    Session(llm, seed=5).turn("I look around")
    assert "ONLY the room" in llm.prompts[-1]


def test_freeform_no_longer_hands_the_model_a_blank():
    """Пустой исход модель заполняла выдумкой — отсюда доспехи, которые
    на каждом ходу крепились по-новому."""
    from game.actions import do_freeform
    out = do_freeform(load_world(), "I put the armour on")
    assert out.what.strip()


# --- раздельные бэкенды ------------------------------------------------------


def test_split_llm_sends_each_call_to_its_own_backend():
    """propose локально, narrate в облако. Разные задачи — разные модели,
    и дело не в копейках, а в том, что классу модели требования разные."""
    from game.llm import SplitLLM
    from game.propose import ProposedAction as A, ProposedTurn as T

    local = FakeLLM(structured=[T(actions=[A(kind="look")])])
    cloud = FakeLLM(texts=["The dust lies even."])
    llm = SplitLLM(propose_with=local, narrate_with=cloud)

    turn = Session(llm, seed=1).turn("I look around")

    assert len(local.prompts) == 1 and len(cloud.prompts) == 1
    assert "You parse" not in cloud.prompts[0]     # облако не видит propose
    assert "accomplished fact" in cloud.prompts[0]
    assert turn.prose == "The dust lies even."
