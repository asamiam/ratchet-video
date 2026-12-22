# The hook: mark the opening on its own

The opening is everything said up to the end of the sentence running at 5 seconds. The viewer hasn't seen the title, and
a thumb is already moving. Four things keep them; mark each one the opening really has.

- **topic**: a stranger knows what this is about. A name or a "this" they can't place yet doesn't count.
- **you**: the viewer recognises their own problem, habit or wish. The creator's own story counts only if it's one the
  viewer has lived.
- **turn**: it goes against what the viewer believes or expects, or puts two things side by side that don't fit.
- **wait**: it leaves something specific unanswered that they'd stay to find out. A plain promise ("here's how I do X")
  is weak; a gap ("one hour decides it") is strong.

Every mark is a `quote` copied word for word from the opening, a `strength` and a `why`:
**1** it's there but any video could say it, **2** it works, **3** you'd stop scrolling for this line alone. Be strict:
when unsure between two, give the lower one. Greetings, intros and "in this video" earn nothing. If the opening doesn't do
one of the four, leave its list empty. One line can count for more than one.

Then mark what would lose a stranger:

- **lost**: words that need something the viewer hasn't heard yet, such as "the second one broke" before they know
  one of what, "she said no" when nobody has said who she is, or a name nobody explained. Quote only the confusing words, `strength`
  always 1, and say in `why` what is missing. Each spot costs 15 points, and its sentence earns nothing for turn or wait.

What is on screen counts as told: read `edit/visuals.json` if there is one. Curious is not lost. "One hour decides it" is a question on purpose: they know what they're waiting to find out.
Lost is when they can't tell what is being talked about. Read in order, and use only what was said before those words or
in the same sentence. If nothing is confusing, write `"lost": []`: leaving it out means clarity wasn't checked.

In `edit/story.json` these go under `"hook": {"topic": [], "you": [], "turn": [], "wait": [], "lost": []}`.
