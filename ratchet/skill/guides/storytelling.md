# Story ladder: mark every script against it

Five rungs; each one keeps the ones below it. The level is the highest rung reached with every rung below it reached
too. A draft isn't ready below level 4.

| Level | Storyteller | What it adds |
|---|---|---|
| 1 | **Reporter** | The core facts, told in a predictable order: this happened, then this, then this. |
| 2 | **Magician** | **Hooks**, in the intro and the body. A hook is misdirection: lean the viewer one way, snap them back the other. |
| 3 | **Fortune Teller** | **Stakes**: a use case, problem or desire that makes the viewer feel it's about them. Without it they never opt in. |
| 4 | **Architect** | **Arcs** (tension added, then released, for rhythm) and **loops** (a question opened early and closed later). |
| 5 | **Maestro** | A **signature**: the way this creator tells it, one of one. The theme's `THEME.md` says what it is. |

## Marking a script

Write `edit/story.json`, then run `ratchet score "<folder>"`: it gives the score, the level and what to fix next. Mark what
is there; never pick a number for the whole script.

```json
{"judge": "claude",
 "facts": [{"quote": "...", "strength": 2, "why": "..."}],
 "hooks": [{"quote": "the lean", "to": "the snap", "strength": 3, "why": "..."}],
 "stakes": [{"quote": "...", "strength": 2, "why": "..."}],
 "arcs": [{"quote": "the tension", "to": "the release", "strength": 2, "why": "..."}],
 "loops": [{"quote": "the question it opens", "to": "the line that answers it", "strength": 3, "why": "..."}],
 "signature": [{"quote": "...", "strength": 2, "why": "..."}],
 "lost": [{"quote": "the confusing words", "strength": 1, "why": "what they haven't been told"}]}
```

- `quote` and `to` are copied from the script word for word, one line or less. A quote that isn't there doesn't count.
- `to` comes after `quote`. A loop that is never answered gets `"to": null`.
- **facts**: concrete ones, such as a number, a name or a thing that happened. Not opinions.
- **hooks**: the viewer must expect one thing and get another. A bold claim or a question alone is not a hook.
- **stakes**: what the *viewer* loses or gains. The creator's own stake counts only if the viewer would feel it too.
- **arcs**: a hard or tense line, then the payoff, relief or laugh. A list is not an arc.
- **loops**: the viewer is made to wait for something specific. A question answered in the next line is not a loop.
- **signature**: something `THEME.md` lists, or that recurs in this creator's videos.
- **lost**: words after the opening that a stranger can't place, going only by what was said before them or in the same
  sentence. Ask of every line: will they know what I'm talking about, and why it matters to me? "The oven was
  still cold" means nothing until they know there's a bakery opening at six. A result is lost too when nobody has said what
  the creator was trying to do: "we sold four" is only a number until they know the stall had to pay the rent. Having to work the aim
  out from hints counts as not told. Quote only the confusing words, `strength`
  always 1, `why` says what is missing. Each costs 5 points and its sentence earns nothing. A question left open on purpose is not lost,
  and neither is anything the viewer can see: read `edit/visuals.json` (what is on screen, by the words said over it) before you mark.
  If nothing is confusing write `"lost": []`: leaving it out means clarity wasn't checked. (The opening has its own list: `hook.md`.)
- One line can count in two lists (the line that closes a loop is often a hook's snap). A loop teased again later is still one loop.
- Judge the words only: a signature that is purely visual can't be marked from a script.
- `strength`: **1** it's there but weak or generic, **2** it works, **3** you'd keep watching for this line alone. Be strict:
  most marks in a decent draft are 2. When unsure between two, give the lower one. If nothing fits, leave the list empty.

Judge as a stranger scrolling past. When you wrote the draft yourself, have someone else mark it (a fresh agent, or
`ratchet score "<folder>" --judge <local model>`), and compare scores from the same judge only. A change under 5 points is noise.

## Flow

`ratchet score` also lists what drones when read out (no points): too many sentences opening on the same joining word, and
runs of sentences the same length. Mix lengths, so the lines stacked down the page have a jagged edge: a long one, then three words. Cut a
joining word when the next line follows without it, turn one into a question, or let a short line stand alone. Keep repetition that builds
on purpose ("I rewrote it. Then I rewrote it again.").

## How to apply

- Drafting: mark, score, fix what the score says blocks the next level, score again. Show the score with the draft.
- The score is a checklist, not a verdict: it can't tell whether a line is funny or true. The creator's ear wins.
- Graphics follow the story: a visual lands on a hook's turn; never give away a loop before it closes.
