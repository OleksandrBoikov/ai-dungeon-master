"""
Играть руками в терминале.

    python play.py            обычная партия
    python play.py --seed 5   с фиксированным кубиком, чтобы воспроизвести баг
    python play.py --mute     без модели: только механика, ноль запросов

    python play.py --games        список записанных партий
    python play.py --replay ID    пересчитать партию из журнала, без модели

Отличие от playthrough.py: там скриптовый бот без модели — приёмочный
тест M1. Здесь играешь ты, и работают оба вызова модели.

Команды: /quit выйти · /sheet состояние · /mechanics показать разбор хода
"""

from __future__ import annotations

import argparse
import random
import sys
import textwrap

from game.journal import ContentChanged, Journal
from game.llm import FakeLLM, make_llm
from game.session import Session

W = 78


def wrap(text: str, indent: str = "  ") -> str:
    """Переносить по абзацам, а не по строкам исходника.

    В markdown строки разорваны для удобства чтения файла; если
    переносить каждую отдельно, в терминале получается рвань.
    """
    out = []
    for para in text.strip().split("\n\n"):
        joined = " ".join(para.split())
        if joined:
            out.append(textwrap.fill(joined, W, initial_indent=indent,
                                     subsequent_indent=indent))
    return "\n\n".join(out)


def sheet(sess: Session) -> str:
    s = sess.engine.state
    where = ("outside" if s.player.location == "outside"
             else s.locations[s.player.location].name)
    lines = [
        f"  {where} · loop {s.loop_count} · Wisdom {s.player.abilities['wis']} "
        f"(Perception {s.player.skill_mod('Perception'):+d})",
        "  in hands: " + (", ".join(s.items[i].name for i in s.held()) or "nothing"),
    ]
    risk = s.reflection_risk(s.player.location)
    if risk:
        lines.append(f"  reflection risk here: {risk:.0f}")
    for m in s.mirrors.values():
        if m.location == s.player.location:
            mark = "covered" if m.covered else ("cut down" if m.removed else m.state.value)
            lines.append(f"    {m.name} — {mark}")
    return "\n".join(lines)


def list_games() -> None:
    rows = Journal().games()
    if not rows:
        print("  журнал пуст")
        return
    for g in rows:
        mark = "" if g.replayable else "  (контент изменился — не пересчитать)"
        end = g.ending or "—"
        print(f"  {g.id}  {g.started_at}  ходов {g.turns:3}  "
              f"конец {end:<20} seed {g.seed}{mark}")


def replay(game_id: str) -> None:
    """Пересчитать партию и показать, чем она кончилась.

    Ни одного вызова модели: в журнале лежат разобранные действия,
    а движок детерминирован. Поэтому это бесплатно и повторяемо.
    """
    try:
        engine = Journal().replay(game_id)
    except (KeyError, ContentChanged) as exc:
        sys.exit(f"  {exc}")

    s = engine.state
    where = ("outside" if s.player.location == "outside"
             else s.locations[s.player.location].name)
    print(f"  {where} · loop {s.loop_count} · Wisdom {s.player.abilities['wis']}")
    print("  in hands: " + (", ".join(s.items[i].name for i in s.held())
                            or "nothing"))
    for m in s.mirrors.values():
        print(f"    {m.name:36} {m.state.value}")
    ending = engine.story.reached_ending(s)
    print(f"\n  ending: {ending.id if ending else 'не дошла'}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--mute", action="store_true",
                    help="без модели: проверить механику, не тратя квоту")
    ap.add_argument("--no-journal", action="store_true",
                    help="не записывать партию")
    ap.add_argument("--games", action="store_true",
                    help="показать записанные партии")
    ap.add_argument("--replay", metavar="ID",
                    help="пересчитать партию из журнала")
    args = ap.parse_args()

    if args.games:
        list_games()
        return
    if args.replay:
        replay(args.replay)
        return

    if args.mute:
        llm = FakeLLM()
        print("  [no model: every turn becomes freeform, mechanics still run]\n")
    else:
        try:
            llm = make_llm()
        except Exception as exc:                      # нет ключа, нет сети
            sys.exit(f"Model unavailable: {exc}\nTry: python play.py --mute")

    print("  Who is your hero? A line or two — or Enter to skip.")
    try:
        backstory = input("  > ").strip()
    except (EOFError, KeyboardInterrupt):
        backstory = ""
    print()

    journal = None if args.no_journal else Journal()
    sess = Session(llm, seed=args.seed, backstory=backstory, journal=journal)
    print("═" * W)
    print(wrap(sess.opening))
    print("═" * W)
    print("  /quit · /sheet · /mechanics\n")

    show_debug = False
    while not sess.over:
        try:
            text = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not text:
            continue
        if text == "/quit":
            break
        if text == "/sheet":
            print(sheet(sess) + "\n")
            continue
        if text == "/mechanics":
            show_debug = not show_debug
            print(f"  [turn breakdown {'shown' if show_debug else 'hidden'}]\n")
            continue

        print()
        try:
            turn = None
            buffer = ""
            for piece in sess.turn_streamed(text):
                if isinstance(piece, str):
                    buffer += piece
                    # Печатаем законченными абзацами: так текст не прыгает,
                    # но первый появляется почти сразу.
                    while "\n\n" in buffer:
                        para, buffer = buffer.split("\n\n", 1)
                        print(wrap(para) + "\n")
                else:
                    turn = piece
            if buffer.strip():
                print(wrap(buffer))
        except Exception as exc:
            print(f"  [turn failed: {exc}]\n")
            continue
        if show_debug:
            print(f"\n  ── {turn.debug}")
        elif turn.timing:
            print(f"\n  ── {turn.timing}")
        if turn.rewound:
            print(f"\n  ⟲ loop {sess.engine.state.loop_count}")
        print()

        if turn.ending:
            print("═" * W)
            print(wrap(turn.ending.summary))
            print("═" * W)

    print("\n" + sheet(sess))
    print(f"\n  turns played: {len(sess.turns)}")
    if sess.game_id:
        # Печатаем в конце, потому что до конца он не нужен, а после —
        # это единственный способ вернуться к этой партии.
        print(f"  recorded as {sess.game_id} · "
              f"python play.py --replay {sess.game_id}")


if __name__ == "__main__":
    main()
