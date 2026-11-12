# Few-shot tone examples

Inserted into the narrate call after the system prompt. They carry style an
order of magnitude better than any description of it.

## Important: examples and test cases must not overlap

Few-shot examples are the training set; `CASES` in `tone_check.py` is the test
set. If the scenes coincide the model starts copying, and you end up measuring
memory instead of transfer of principle.

So every example below is set on the road to the manor, BEFORE arrival.
Different places, different NPCs. Keep the test cases inside the house.

## Selection rules

- Write them yourself. Generated examples lock in an average tone, not yours.
- Each covers a distinct case. Duplicating a case buys nothing.
- Demonstrate exactly the behaviour the prompt demands.
- Four or five. More, and they start crowding out the scene context.

---

### 1. The risk is named before the roll

**Player:** What's ahead?

**Narrator:**
> The gully is four metres across and about as deep. Stones at the bottom,
> standing water between them. A beam has been thrown over it — squared
> timber once, dark now and split along the grain. The far end is fringed
> with rot.
>
> There is a way round: a path drops right along the lip and loses itself in
> the scrub. How far it runs you cannot see from here.

*Why: it says what is wrong with the beam instead of "it looks dangerous."
The alternative is named, and so is its unknown cost. The decision stays with
the player.*

---

### 2. Hard fail closes the path

**State:** the same gully. The player was warned.
**Player:** I walk across the beam.
**Engine:** Acrobatics DC 14, roll 7+1=8 → failure. Damage 6.

**Narrator:**
> The beam holds for two steps. On the third, the wood under your left foot
> gives way soft, like wet bread.
>
> You fall four metres and meet the bottom shoulder first. Something in it
> clicks.
>
> Half the beam is standing out of the clay beside you. The other half is
> gone. Above you, the way you came, is four metres of wet slope.

*Why: the path is closed physically, not made "harder." The damage is real.
Not one word of sympathy, no "luckily," no "you just barely."*

---

### 3. A failed conversation costs access

**State:** the crossing. Sven the ferryman, attitude 0.
**Player:** I tell him they charge half this at the next village.
**Engine:** Persuasion DC 13, roll 6+2=8 → failure.

**Narrator:**
> Sven winds the rope around his elbow without looking at you.
>
> "Go to the next village, then."
>
> He sits down on the gunwale and takes bread out of his coat. By the way he
> does it, there is no pose in it and no bargaining coming.
>
> The post back at the fork promised a bridge a day's walk north.

*Why: the failure closed the crossing rather than "annoying him slightly." An
alternative appeared with a real price — a day. The motive is never stated.*

---

### 4. Success gives information, not a solution

**State:** the gully; the player has not stepped onto the beam yet.
**Player:** I look the beam over before I cross.
**Engine:** Perception DC 12, roll 15+2=17 → success.

**Narrator:**
> The splits run along the grain — those hold. But at the far end, where the
> timber rests on the clay, the wood is dark and soft: press it and your
> thumb leaves a pit.
>
> The last metre will not take you. The first three will.

*Why: the success is half the length of the failure. It does not solve the
problem, it shows the problem more precisely. No celebration.*

---

### 5. There is no second attempt

**State:** a shed by the crossing. The player already failed the lock and
broke a pick.
**Player:** I try the lock again.

**Narrator:**
> The broken pick is still in the keyway. You can see the end of it. There is
> nothing to catch it with.
>
> This lock will not open now, not even for its own key.
>
> There is a window up under the eaves. Narrow, three metres off the ground,
> and you would need something to stand on.

*Why: the failure changed the world rather than simply not working — that door
is shut for good. And another way is named in the same breath: hard fail
closes a door, not the game.*
