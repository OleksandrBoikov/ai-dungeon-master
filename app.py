"""
Временный интерфейс на M2–M5. На M6 заменится нормальным.

    streamlit run app.py

Нарочно некрасивый. Единственное, что в нём важно, — панель справа:
проза и механика видны одновременно, и расхождение между ними заметно
сразу. Это главный инструмент отладки до самого конца проекта.
"""

from __future__ import annotations

import streamlit as st

from game.llm import make_llm
from game.session import Session

st.set_page_config(page_title="Doreanne Manor", layout="wide")


@st.cache_resource
def new_session() -> Session:
    return Session(make_llm())


if "session" not in st.session_state:
    st.session_state.session = Session(make_llm())
    st.session_state.log = [("dm", st.session_state.session.opening, None)]

sess: Session = st.session_state.session
left, right = st.columns([3, 2])

with left:
    st.title("Doreanne Manor")
    for who, text, _ in st.session_state.log:
        with st.chat_message("user" if who == "player" else "assistant"):
            st.write(text)

    if sess.over:
        st.info(f"Ending: {sess.turns[-1].ending.summary}")
    elif prompt := st.chat_input("What do you do?"):
        st.session_state.log.append(("player", prompt, None))
        with st.spinner("..."):
            turn = sess.turn(prompt)
        st.session_state.log.append(("dm", turn.prose, turn.debug))
        st.rerun()

with right:
    s = sess.engine.state
    st.subheader("Character")
    st.metric("Loop", s.loop_count)
    st.metric("Wisdom", s.player.abilities["wis"],
              delta=s.player.abilities["wis"] - 12 or None)
    st.caption(f"Perception {s.player.skill_mod('Perception'):+d} · "
               f"{s.locations[s.player.location].name if s.player.location != 'outside' else 'outside'}")
    st.write("**In hands:** " + (", ".join(s.items[i].name for i in s.held()) or "nothing"))

    st.subheader("Mirrors")
    for m in s.mirrors.values():
        mark = "covered" if m.covered else ("cut down" if m.removed else m.state.value)
        st.caption(f"{m.name} — {mark} · risk {m.active_risk:.0f}")

    st.subheader("Mechanics")
    for _, _, debug in reversed(st.session_state.log):
        if debug:
            st.code(debug, language=None)
