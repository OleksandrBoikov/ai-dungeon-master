# AI Dungeon Master

A text RPG where an LLM plays the dungeon master and Python rolls the dice.

**The rule the whole design follows: the model proposes, the engine decides.**
The model never chooses the outcome of a check.

## Run it

    conda env create -f environment.yml
    conda activate aidm
    cp .env.example .env      # add an OpenAI or Gemini key

    python playthrough.py     # full game, scripted, zero model calls
    python play.py            # play it yourself in the terminal
    python play.py --mute     # mechanics only, no model, no quota spent
    pytest                    # 78 tests, all offline

## How a turn works

    player text
        │
        ├─► propose   (LLM #1)  phrase ──► a validated action, or up to three
        │                        no outcome, no numbers, no state
        │
        ├─► engine    (Python)  preconditions ──► dice ──► new state
        │                        the only place the game decides anything
        │
        └─► narrate   (LLM #2)  the resolved outcome ──► prose
                                 receives the outcome as an accomplished fact

Two model calls with a pure-Python engine between them. The boundary is the
whole point: a model that cannot roll cannot cheat, and a model that is handed
the result cannot soften it.

## Layout

    content/            world and story — authored, never invented by the model
      dm_persona.md       narrator's tone → system prompt (cached)
      style_examples.md   few-shot tone examples
      opening.md          opening scene, handed to the player verbatim
      seed/world.yaml     locations, mirrors, NPCs, items
      seed/story.yaml     story frame, read by code
    game/               engine: state, rules, beat manager, context assembly
      strings.py          every line of text the engine shows the player
    tests/              unit tests, no network
    runs/               tone_check.py runs, for comparing prompt revisions
    content_ru/         the original Russian content

## Providers

`PROVIDER` picks between OpenAI and Gemini; `game/llm.py` is the only file
that knows which. Each turn uses two models — a cheap one to turn the
player's sentence into a verb, a better one to write the prose — because
those are different jobs, not to save pennies.

The prompt puts the persona and the style examples first and the scene
last, so the unchanged prefix can be cached. That only pays off above the
provider's minimum: OpenAI caches from 1,024 tokens and bills cached input
at a twentieth of the rate, so an ~87% hit rate on a 2,565-token prompt is
normal. Gemini's minimum is 4,096, which this prompt never reached — the
ordering was right and the saving was imaginary. `cache_check.py` settles
it in two calls rather than by arithmetic.

Reasoning effort is set to none. Reasoning tokens bill as output, output is
already about three quarters of the bill, and neither job needs it.

## Two things worth looking at

**Context assembly is the only gate.** Secrets are not protected by telling the
model to keep them. They are simply absent from the prompt until the beat or
the loop that opens them. What is not there does not exist for the model.

**The engine is language-independent, the content is swappable.** The game was
authored in Russian and moved to English by replacing `content/` and
`game/strings.py`; the rules did not change. The Russian original is kept in
`content_ru/`.
