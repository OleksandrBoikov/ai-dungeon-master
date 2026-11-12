"""
E1. Критерий закрытия M1: партия целиком, без единого вызова модели.

    python playthrough.py

Разведка → картина → побег. На провале отражения петля откатывает игрока
в спальню, и он идёт снова. Зеркала не чинятся, Мудрость не возвращается,
поэтому каждый следующий забег тяжелее предыдущего.

Играет нарочно глупо: бежит одним и тем же путём, ничего не гася и не
накрывая. Ровно за это игра его в конце концов и убивает — что и есть
смертельная спираль в действии.
"""

from __future__ import annotations

import random

from game.engine import Engine

SCOUTING = [
    ("look around",          ("look", {})),
    ("to the corridor",      ("move", {"to": "corridor"})),
    ("to the storeroom",     ("move", {"to": "storeroom"})),
    ("take the cloth",       ("take", {"item": "cloth"})),
    ("to the corridor",      ("move", {"to": "corridor"})),
    ("to the library",       ("move", {"to": "library"})),
    ("ask Toretel",          ("talk", {"npc": "Toretel",
                                       "about": "what is going on here"})),
    ("to the corridor",      ("move", {"to": "corridor"})),
    ("to the bedroom",       ("move", {"to": "bedroom"})),
    ("search the pillow",    ("look", {"target": "letter"})),
    ("TAKE THE PORTRAIT",    ("take", {"item": "portrait"})),
]

# Обратный путь. Гостиная с люстрой стоит между спальней и выходом —
# обойти её нельзя, в этом и была вся задумка планировки.
ESCAPE = ["corridor", "drawing room", "corridor", "entrance hall", "outside"]


def line(eng, label, result) -> str:
    s = eng.state
    where = ("outside" if s.player.location == "outside"
             else s.locations[s.player.location].name)
    head = (f"{label:22} │ {where:14} loop {s.loop_count}  "
            f"Wis {s.player.abilities['wis']:2} │ ")
    return head + str(result)


def main(seed: int = 5) -> None:
    eng = Engine(rng=random.Random(seed))
    print(f"=== Doreanne Manor · seed={seed} · "
          f"death at loop {eng.story.tuning.death_at_loop} ===\n")

    for label, (kind, kw) in SCOUTING:
        print(line(eng, label, eng.take(kind, **kw)))

    print("\n--- the candles are lit, the cloth is off every mirror ---\n")

    run = 1
    while run <= 40:
        step = 0
        while step < len(ESCAPE):
            result = eng.take("move", to=ESCAPE[step], actions=("running",))
            print(line(eng, f"run {run}: {ESCAPE[step]}", result))

            if result.ending:
                print(f"\n★ {result.ending.id.upper()} — "
                      f"{result.ending.summary.strip()}")
                summary(eng)
                return
            if result.rewound:
                run += 1
                break
            step += 1
        else:
            run += 1

    print("\n(forty runs and no resolution — something is wrong with the rules)")
    summary(eng)


def summary(eng) -> None:
    print("\n--- how the house ended up ---")
    for m in eng.state.mirrors.values():
        print(f"  {m.name:36} {m.state.value}")


if __name__ == "__main__":
    main()
