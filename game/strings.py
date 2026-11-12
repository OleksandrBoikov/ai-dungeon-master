"""
Весь текст, который движок показывает игроку.

Почему отдельным модулем. Перевод игры на английский вскрыл то, что раньше
не болело: фразы отказов были зашиты прямо в actions.py. Игровой текст
в коде — тот же грех, что правила в models.py: он смешивает две вещи,
которые меняются по разным причинам и разными людьми.

Теперь actions.py отвечает на вопрос «что происходит с миром», а этот файл —
на вопрос «какими словами об этом сказать». Сменить язык игры = заменить
этот файл и content/.

Главное правило отказов не изменилось: НИКОГДА не «ты не можешь». Всегда
конкретная физическая причина — «поверхностей слишком много, ткани не
хватит». Игрок прощает «нет», если из «нет» понятно, что искать дальше.
"""

from __future__ import annotations

# --- слова, которые движок ищет в фразе игрока ------------------------------
# Не текст для показа, а словарь распознавания. Живёт здесь же, потому что
# меняется вместе с языком.

OUTSIDE_WORDS = ("outside", "out", "the door", "away")
LOOK_AROUND_WORDS = ("around", "the room", "look around")
THIEVES_TOOLS_QUERY = "thieves tools"
OUTSIDE = "outside"
NOTHING = "nothing"

# --- move -------------------------------------------------------------------

NO_SUCH_PLACE = 'Nothing in this house goes by the name "{name}".'
NO_DIRECT_ROUTE = "There is no way through from here. Only: {exits}."
LEFT_MANOR = "You step out of the house."
MOVED = "You cross into the {room}."
MOVED_CLEAN = "You cross into the {room} without catching a single glint."
SAW_SELF = "You see yourself."

# --- look -------------------------------------------------------------------

REFLECTS_HERE = "Reflecting here: {things}."
ITEMS_HERE = "Here: {things}."
NOTHING_HIDDEN = "Nothing beyond what is already in plain sight."
NOT_HERE = "{name} is not here."
MIRROR_NOT_HERE = "{name} is not in this room."
NO_SUCH_THING = 'There is nothing here like "{name}".'
MIRROR_LOOK = "{name}: {state}, {cover}."

# Состояние зеркала словами. Ключи — значения MirrorState.
MIRROR_STATE_WORD = {
    "intact": "whole",
    "cracked": "webbed with cracks",
    "shattered": "down to shards",
}
COVERED_WORD = "under cloth"
UNCOVERED_WORD = "uncovered"

# --- take -------------------------------------------------------------------

NO_SUCH_ITEM = 'There is no "{name}" in this house.'
ALREADY_HELD = "{name} is already in your hands."
ATTACHED = "{name} does not come away from what it is part of."
TAKEN = "{name} is in your hands."

# --- cover / uncover --------------------------------------------------------

NO_SUCH_MIRROR = 'There is no mirror here called "{name}".'
MIRROR_OTHER_ROOM = "{name} is not in this room."
ALREADY_COVERED = "{name} is covered already."
CANNOT_COVER = ("{name} cannot be covered: too many surfaces, and not enough "
                "cloth for all of them.")
ALREADY_UNCOVERED = "{name} is open as it is."
COVERED_OK = "{name} disappears under the cloth."
UNCOVERED_OK = "The cloth comes away from {name}."
UNCOVER_SAW_SELF = "The cloth slides down, and you see yourself."

# --- предметы в руках -------------------------------------------------------

DONT_HAVE = 'You have no "{name}".'
NOT_IN_HAND = "{name} is not in your hands."
WONT_DO = "{name} will not do: {why}."
WHY_SEE_THROUGH = "you can see through it"
WHY_WONT_DRAPE = "it will not sit flat"
WHY_WONT_STAY = "it will not stay on your head"

# --- голова под тканью ------------------------------------------------------

ALREADY_BLIND = "You cannot see anything as it is."
BLINDFOLDED_OK = ("The cloth is over your head. The world narrows to sound "
                  "and the stone under your feet.")
NOTHING_ON_HEAD = "There is nothing over your head."
UNBLINDFOLDED_OK = "You pull the cloth off your head."
UNBLIND_SAW_SELF = "You pull the cloth away and see yourself at once."

# --- свет -------------------------------------------------------------------

ALREADY_DARK = "It is dark here already."
ALREADY_LIT = "There is light here already."
WONT_BURN = "{name} does not burn."
EXTINGUISHED_OK = ("The wicks go out one after another. The room drops into "
                   "the dark.")
LIT_OK = ("The flame takes, and the room comes back — along with everything "
          "in it that shines.")

# --- cut --------------------------------------------------------------------

WONT_CUT = "{name} does not cut."
NOTHING_TO_CUT = 'There is nothing here to cut "{name}" from.'
ALREADY_CUT = "{name} is on the floor already."
CUT_OK = ("{name} comes down. The shards scatter across the floor, but they "
          "face the ceiling now.")

# --- unlock -----------------------------------------------------------------

NO_TOOLS = "A lock does not open without tools."
NOTHING_TO_UNLOCK = 'There is nothing here to pick on "{name}".'

# --- разговор ---------------------------------------------------------------

NO_SUCH_PERSON = 'There is nobody here by the name "{name}".'
NPC_OTHER_ROOM = "{name} is not in this room."
PERSUADE_OK = "{name} answers differently than he has answered so far."
PERSUADE_FAIL = "{name} stays where he stands."

# Ключи материала для разговора. Движок НЕ пишет реплику — он выдаёт сырьё,
# а слова из него делает модель.
TALK_WHO = "who"
TALK_KNOWS = "knows"
TALK_NEVER = "never"
TALK_ATTITUDE = "attitude"
TALK_LOOP = "loop"
TALK_ASKED = "asked_about"

# --- freeform ---------------------------------------------------------------

# Раньше здесь возвращалась пустота, и модель сочиняла исход целиком —
# отсюда доспехи, прикрученные то к постаменту, то к стене.
FREEFORM = "The attempt changed nothing in the house."

# --- meta -------------------------------------------------------------------

META_LOCATION = "You are in: {name}."
META_EXITS = "From here you can go: {exits}."
META_HELD = "In your hands: {items}."
META_LOOP = "Loop: {loop}. Wisdom: {wisdom}."
META_BLINDFOLDED = "Your head is covered with cloth."
