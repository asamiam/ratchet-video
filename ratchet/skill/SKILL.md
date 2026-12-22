---
name: ratchet
description: Edit any video by conversation. Transcribe, cut, color grade, generate overlay animations, burn subtitles — for talking heads, montages, tutorials, travel, interviews. No presets, no menus. Ask questions, confirm the plan, execute, iterate, persist. Production-correctness rules are hard; everything else is artistic freedom.
---

# Ratchet

## Principle

1. **LLM reasons from raw transcript + on-demand visuals.** The only derived artifact that earns its keep is a packed phrase-level transcript (`takes_packed.md`). Everything else — filler tagging, retake detection, shot classification, emphasis scoring — you derive at decision time.
2. **Audio is primary, visuals follow.** Cut candidates come from speech boundaries and silence gaps. Drill into visuals only at decision points.
3. **Ask → confirm → execute → iterate → persist.** Never touch the cut until the user has confirmed the strategy in plain English.
4. **Generalize.** Do not assume what kind of video this is. Look at the material, ask the user, then edit.
5. **Artistic freedom is the default.** Every specific value, preset, font, color, duration, pitch structure, and technique in this document is a *worked example* from one proven video — not a mandate. Read them to understand what's possible and why each worked. Then make your own taste calls based on what the material actually is and what the user actually wants. **The only things you MUST do are in the Hard Rules section below.** Everything else is yours.
6. **Invent freely.** If the material calls for a technique not described here — split-screen, picture-in-picture, lower-third identity cards, reaction cuts, speed ramps, freeze frames, crossfades, match cuts, L-cuts, J-cuts, speed ramps over breath, whatever — build it. The helpers are ffmpeg and PIL. They can do anything the format supports. Do not wait for permission.
7. **Verify your own output before showing it to the user.** If you wouldn't ship it, don't present it.

## Hard Rules (production correctness — non-negotiable)

These are the things where deviation produces silent failures or broken output. They are not taste, they are correctness. Memorize them.

1. **Subtitles are applied LAST in the filter chain**, after every overlay. Otherwise overlays hide captions. Silent failure.
2. **Per-segment extract → lossless `-c copy` concat**, not single-pass filtergraph. Otherwise you double-encode every segment when overlays are added.
3. **30ms audio fades at every segment boundary** (`afade=t=in:st=0:d=0.03,afade=t=out:st={dur-0.03}:d=0.03`). Otherwise audible pops at every cut.
4. **Overlays use `setpts=PTS-STARTPTS+T/TB`** to shift the overlay's frame 0 to its window start. Otherwise you see the middle of the animation during the overlay window.
5. **Master SRT uses output-timeline offsets**: `output_time = word.start - segment_start + segment_offset`. Otherwise captions misalign after segment concat.
6. **Never cut inside a word.** Snap every cut edge to a word boundary from the transcript.
7. **Pad every cut edge.** Working window: 30–200ms. Aligned word timestamps drift 50–100ms — padding absorbs the drift. Tighter for fast-paced, looser for cinematic.
8. **Word-level verbatim ASR only.** Never SRT/phrase mode (loses sub-second gap data). Never normalized fillers (loses editorial signal).
9. **Cache transcripts per source.** Never re-transcribe unless the source file itself changed.
10. **Parallel sub-agents for multiple animations.** Never sequential. Spawn N at once via the `Agent` tool; total wall time ≈ slowest one.
11. **Strategy confirmation before execution.** Never touch the cut until the user has approved the plain-English plan.
12. **All session outputs in `<video folder>/edit/`.** Tooling changes go in `ratchet/` with a test, never in a project.

Everything else in this document is a worked example. Deviate whenever the material calls for it.

## Three layers: core, theme, workspace

- **Core** = the `ratchet` package (this skill ships inside it at `ratchet/skill/`): the editor, storyboard, script and
  posting guides (`guides/`), motion templates (`ratchet/kit/motion/`) and a neutral default look (`ratchet/kit/theme.toml`).
  Nothing in core knows about one creator.
- **Theme** = a folder in the workspace (named by `ratchet.toml`: `theme = "theme"`), the creator's own extension:
  `theme.toml` (colours, fonts, window backgrounds: any subset of the core one), `assets/` (`sting.mp4`, `logo.png`,
  anything else), `motion/` (own templates, or same-named ones replacing the core's), `brand.css` (extra CSS),
  `THEME.md` (voice: who they are, recurring lines, CTA, positioning). **Read `THEME.md` before writing a script,
  a graphic's text or the posts.** `ratchet/theme.py` merges it over the core.
- **Workspace** = the folder with `ratchet.toml` (found from the cwd up, or `$RATCHET_WORKSPACE`): `videos/`, the theme,
  `lessons.md`, `CLAUDE.md`. `ratchet init "<folder>"` makes one.

Where a change goes: true for anyone's video → core (with a test); only about this creator's look or voice → their
theme; only this video → its `edit/video.py`. **Engineering rules (core):**
- **DRY:** anything a second video needs goes into `ratchet/` (or a template in `ratchet/kit/motion/`, or the theme's
  `motion/` if it's the creator's own), never copied into a project. A video folder holds only data: `edit/video.py`.
- **TDD:** a new behaviour or a bug fix starts with a failing test in `tests/` (`python -m pytest -q` in the core repo).
  Bugs found in review ("clipped word", "cut into a pause") become a test before the fix.
- A workspace can pin its published cuts as golden tests of its own (spec → EDL must stay identical).
- Commit in small, described steps (`git log` is the changelog).

The README's "Develop" section maps the modules.

## A video folder

```
videos/in progress/<date> <Topic>/
├── footage/ resources/            ← sources, never modified
└── edit/
    ├── video.py                   ← THE spec: sources, SCRIPT, ANCHORS, VERSIONS, overlays(o)  (edit this)
    ├── project.md                 ← memory; appended every session
    ├── takes_packed.md            ← phrase-level transcripts, the LLM's primary reading view
    ├── transcripts/<name>.json    ← cached word-level JSON (local whisper + forced alignment)
    ├── edl_<ver>.json beats_<ver>.json captions_<ver>.ass   ← generated by `ratchet build`
    ├── base_<ver>.mp4 final_<ver>.mp4 storyboard_edl_<ver>.html
    └── animations/<ver>/ animations/shared/ matted/ ae/ faces/ clips_graded/   ← caches (gitignored)
```

A complete `edit/video.py` (`ratchet new` creates this one; copy it if a folder has none):

```python
"""The edit of this video, as data. Replace the example lines, then: ratchet build "<folder>" --until cut -v

Times are source seconds from edit/takes_packed.md: first word's start .. last word's end. Edges are snapped to the
sound for you, so never cut inside a word. Several windows on one line are joined tight: use that to drop a false start.
"""
from ratchet.cut import Take
from ratchet.spec import Version

# (name = the footage file's name without its ending, path from edit/)
ME = Take("my recording", "../footage/my recording.mov")

SCRIPT = [  # (source, [(start, end), ...], name for this line), in the order they play
    (ME, [(3.60, 10.36)], "hook"),
    (ME, [(20.10, 22.45), (24.00, 27.18)], "setup"),
    (ME, [(41.02, 44.90)], "payoff"),
]

VERSIONS = {"mobile": Version()}
```

Pick times from `takes_packed.md` only. **Don't open `transcripts/*.json`**: it is the same words at 10x the size, and
`ratchet build` reads it for you. Then `ratchet build "<folder>" --until cut -v` checks the cut in a second.

Everything a spec can hold:
`Take("speaking", "../footage/speaking.mov", phone=..., ghosts=..., word_fixes=...)` for the creator's footage,
`Clip(name, file, vf=...)` for other creators; `SCRIPT = [(source, [(start, end[, end pad])], "item"[, hold]), ...]`
with windows = first word start .. last word end (leave fillers out); `ANCHORS` name -> (source, start, end|None)
time overlays; `VERSIONS = {"mobile": Version(), "x": Version(drop=..., hold=...), "window": Version(layout="window")}`.

## Setup

- The core README's environment (`environment.yml`): ffmpeg built with libass + freetype (conda-forge's; Homebrew's
  lacks the `subtitles`/`ass` filters), Python 3.12+, `pip install -e <core>`. Run commands in that env.
- Node.js 22+ for the HyperFrames motion templates. Remotion / Manim only on first use, inside a slot dir.

## Commands

- **`ratchet build "<folder>" [--ver mobile|x|window|all] [--until cut|base|final] [--preview] [-v]`** — the whole
  routine for one cut: spec → `edl_<ver>.json` + `beats_<ver>.json` → base render → `overlays(o)` → captions
  (the version's preset) → `final_<ver>.mp4` (overlays then captions LAST, -14 LUFS) → storyboard.
  `--until cut -v` prints every range with its output time (fast; use it while adjusting windows).
- **`ratchet serve "<folder>" [--ver mobile]`** (background) — storyboard on http://localhost:8765 + notes saved to
  `edit/storyboard_edl_<ver>_notes.md`; read that file instead of asking the user to paste.
- **`ratchet transcribe "<folder>"`** — faster-whisper large-v3 → forced alignment (Whisper times drift 0.2-0.5s) →
  `takes_packed.md`. Every video in `footage/`; cached per source.
- **`ratchet view <video> <start> <end>`** — filmstrip + waveform PNG for a decision point. **Not a scan tool.**
- **`ratchet new "<Topic>" [--script draft.md]`**, **`ratchet docx "<folder>"`**, **`ratchet publish "<folder>" <render>=<platform> ... [--keep]`**.
- **`ratchet score "<folder>" [--judge <local Ollama model>]`** — the script's score (0-100) and story-ladder level, from the marks in
  `edit/story.json`, with what to fix next and the change since last time.
  `--cut <version>` scores the finished cut at its real times instead (run it after every cut: an edit can drop a loop).
  Both also give the opening its own hook score (`guides/hook.md`) and measure the pace.
- **`ratchet dashboard`** (background) — the user's page on http://localhost:8770: every video with its scores and results, a line
  editor (move, remove, reuse a line of another video), notes, a script editor with a chat, file drop into `footage/` and `resources/`, and their own measures. It never writes `edit/video.py`:
  edits and notes are in `edit/page_<ver>.json` (format: `ratchet/changes.py`), and `ratchet build` applies them. **Read that file
  before you change a video**: `notes` are requests to you (key = line name, "" = the whole video). When you act on them, or
  move an edit into `video.py`, take it out of the file. **While they work on the page, keep `ratchet notes --wait` running in
  the background**: it ends and prints their notes when they press Send notes. Answer, then start it again. Graphics of a removed line are left out of the build.
- **The Script tab** — the user writes `script.md` there and chats with you under it; `ratchet notes --wait` prints their messages. The file is
  plain paragraphs, each marked `[me, Hook] words` or `[video, Proof] words`: always give every paragraph its who and a short section, one
  line per paragraph, and put a clip with no words in (parentheses). To answer: read `script.md` and `edit/script_chat.jsonl` first (they edit
  it themselves between messages), then do what they asked:
  - *rewrite*: edit `script.md` in place, only what they asked for. Their page shows it by itself and can put their version back.
  - *feedback or a score*: write the marks (`guides/storytelling.md`, `guides/hook.md`) to `edit/story.json` and run `ratchet score "<folder>"`.
    Marks of 2-3 are highlighted as working, 1 as weak. Put improvements in `edit/script_notes.json`: `[{"quote": "words in the script",
    "say": "why, in one line", "better": "the replacement, "" to cut it, or null"}]`, a handful, the most useful first. They press Use this, Reply or Dismiss.
    Every weak mark needs a suggestion for the same words: the page then shows one card for both, and a yellow line with no rewrite only
    confuses them. One without has "Suggest a rewrite" and Reply: answer by adding a suggestion with that `quote`.
  - *a reply to a suggestion* ("I like this, but..."): the message names it. Reword that entry in `edit/script_notes.json`, keeping its
    `quote` so it changes in place on their page. Leave `script.md` and the other suggestions alone.
  - *about words they selected* ("Ask Claude" on the page): the message names the words. Do what it asks, to those words. Your answer shows in
    the card under them as well as in the chat, so keep it short.
  - *refresh*: when they change the words, a card stays and says it's out of date, because they may be writing from it. Never drop one
    yourself: they have Clear for that. When they press Refresh, read the words as they are now and update that entry's `quote`, `say`
    and `better`. "Refresh this mark" is about a mark in `edit/story.json` (its `why` is the `say`): mark the words as they are now, or
    take it out if they no longer do that, and run `ratchet score` again.
  - *a fresh round* ("Score it again", "Give me a fresh round of suggestions"): the only time you replace the whole list. Have a fresh agent mark
    the script as if it were a first draft: give it the script, `edit/visuals.json` and the guides, never the earlier marks, scores or suggestions. Score it, and write
    new suggestions to `edit/script_notes.json`. Don't bring back one they used, rewrote or passed over.
  - *what's on screen*: write `edit/visuals.json` with every draft worth scoring, and keep it in step with the words: `[{"quote": "a few words
    said while it is up, found once in the script", "kind": "animation" | "recording" | "clip", "show": "what we see and what moves on which
    word"}]`. The page puts an icon above those words; a click opens it. `recording` is a screen the user must record: say which
    page, what to press, and what to hide. `clip` is footage or a picture: say which file and when. A few per beat, only where a picture helps,
    none on a line that opens a loop. This is where notes like [her clip plays] go, never in `script.md`. They add, move, reword and remove
    these on the page, so read the file again before you write it, and leave theirs as they are. One with an empty `show` marks a spot that
    needs an idea ("Suggest what to show here."): fill it in. A reply about one names its `quote` with the `show` as `say`: reword it here. It is the plan for the
    graphics in the first storyboard.
  - *footage is in* ("Ask Claude to plan the cut"): transcribe it, read it against the script, and answer with the plan in plain words. Cut only
    after they say yes. Then the files they see on the Script tab open the edit, and each clip shows what is planned on screen over it.
  - *a note on a clip of the cut*: the note comes with what is on screen there. Change both: the video (`edit/video.py`) and that entry in
    `edit/visuals.json` (what it shows, or a new one, or none), so the script always says what the video does. Leave the words of
    `script.md` alone unless the note is about them. Say in the chat what you changed in each.
  - *your own mistake*: when a suggestion of yours turns out wrong, correct that entry in place, never add a second one to correct it. If they
    already used it, fix those words in `script.md` (unless they have rewritten them) and say so in the chat.
  - *bring what you know*: when the script touches something there are numbers or facts on, look before you answer: `results.csv` and
    `ratchet results` (views, where people leave), `.ratchet/measures/` (sign-ups, visitors), other videos' scripts, dates and
    `edit/story_scores.jsonl`, `lessons.md`. Correct a wrong number, and suggest the specific fact that makes a line stronger or tells
    a better story than the draft. Say where each number is from and which are private. Never fill a gap with a guess: ask.
  - always finish with `ratchet notes --reply "<video>" "<short answer>"`, then start `ratchet notes --wait` again.
- **Measures** (`[measures]` in `ratchet.toml`, "Is it working?" on the dashboard) — what the user makes videos for, per day. When
  they want one, write a small script in their workspace that prints `2026-12-01, 14` lines (or one per origin, `2026-12-01, 9, tiktok.com`) and name its command there. Keep
  logins out of the script and out of git.
- **`ratchet tetra`** — optional: `results.csv` from the user's own Tetra goals (`ratchet tetra --help`). Without Tetra, `results.csv`
  can be written by hand (`ratchet results --help`).
- **`ratchet results`** — sets the scores beside what published videos did (`results.csv`: views and the retention curve per
  platform) and says which score tracks what, with the odds that it's luck. Never call a score a prediction of views until
  this shows it under 5% luck.
- **`ratchet setup [--check]`** — finishes an install: checks the tools, fetches every model into the environment.
- **`ratchet thumbnail "<folder>"`** — `edit/thumb.json` → `thumb_desktop.jpg` + `thumb_mobile.jpg`. Publish needs them.
- **`ratchet motion <template> --ver mobile --dur S --vars '{json}' -o out.mov`** (`--list`) — motion templates
  (core `ratchet/kit/motion/` + the theme's `motion/`): stat_card, stamp, badge, lower_third, header, tag, kinetic,
  steps, end_card. In a spec use `o.motion(template, beat, vars, cues=[...])` (rendered once, cached by its inputs).
  New graphic type → new template (core if anyone could use it, else the theme's `motion/`), never one-off code.
- **The creator's own commands**: `<theme>/commands/<name>.py` runs as `ratchet <name>`. Look there for tools only this workspace has.
- **`ratchet matte <video> [--ss S --seconds N] [--vf ...]`** — background removal (RVM) → alpha ProRes, cached.
  **Matte only the pieces used**, cropped/scaled to what's shown (in code: `ratchet.matte.cut_out`).
- **`ratchet sync <clip> <start> <end> <take>`** — where clip[start:end] plays inside another recording (audio xcorr).
- **`ratchet render|captions|storyboard <edl.json> ...`** — the individual stages, for one-off EDLs.
- **`ratchet init "<folder>"`** — new workspace (ratchet.toml, videos/, a starter theme, CLAUDE.md, this skill linked).

### Layouts (Version(layout=...))

- **full** (default): the take fills 9:16 (eyes on the upper third). Screens fill the frame with the speaker cut out
  bottom-right. Captions `vertical` (margin 640 = under the chin) or `social`.
- **window** (short-form layout, `ratchet/layout.py`): the theme's grid background (dark|light), the speaker in a
  rounded accent-rimmed window across the bottom with their head cut out peeking over its top edge, graphics in the
  zone above (y 130-1060): `o.header(beat, kicker, title)`, screen recordings as cards (`o.screen(...)`),
  `o.motion("tag", ...)` pointers. `o.screen(..., full=True)` = a full-screen moment that slides up over the
  window. Clips from other creators stay full frame. **Mixed framing** (`layout.mix`, run by the pipeline after
  the overlays): a line of theirs stays in the window only while an overlay with `zone="above"` (headers, cards,
  `o.motion(..., zone="above")`) covers it ≥0.3s; otherwise it's full frame, eyes on the upper third. Spec
  `FRAMING = {item: "window"|"full"}` forces it. Window lines get captions just above the head (`caption_pos`).
- **Word cues**: `o.motion(template, beat, vars, cues=["NPC", "main", ...])` → `vars["cues"]` = seconds from the
  beat start at which each word is said, in order (`timeline.cue_times`; raises if a word isn't said). `kinetic`
  (lines "|"-separated, `x` = strike the previous one, `*word*` highlight colour) and `steps` (items lit one per cue) use it.
- **Safe zones** (TikTok/Reels/Shorts UI, 1080x1920): nothing above y 130, nothing right of x 920 between
  y 700-1560, only the face below y 1560. `layout.safe(box)` checks a box.

### Zoom (per range in the EDL, or set by a spec)

`"zoom": {"type": "punch"|"push"|"pull", "to": 1.15, "at": <source s>, "ramp": 0.2, "focus": [fx, fy]}` on a range; `ratchet/zoom.py` applies it. `punch` = zoom in on an impactful word (`at` = that word's start in the transcript, `ramp` 0 = hard cut-in, default 0.2s eased), holds to the clip end (split the range to punch back out). `push` = slow 1→1.08 across the clip (openers, build-ups), `pull` = reverse (reveals). **Reframe (on by default, EDL `"reframe": false` to disable, `"reframe_max"` default 1.2):** every talking-head clip gets the smallest constant zoom that puts the eyes centred on the upper thirds line — one shared scale per run of consecutive clips (no size jumps at cuts), each clip anchored on its own eyes (face holds still across jump cuts). Clips that would need more than the cap (face-cam corner layouts, `vf` layouts, explicit `focus`) keep their framing. Effect zooms multiply on top — with a 1.2 reframe keep punches ≤1.12. Crop gotcha: ffmpeg's crop freezes `iw/ih` at the first frame, so zoom expressions compute the zoomed size themselves; never use `iw` in a per-frame crop after `scale eval=frame`. **Framing: zooms anchor on the eyes by default** — the renderer runs `eyes.py` (cached per source) and pans so the eyes land centred on the upper rule-of-thirds line (`target`, default [0.5, 0.333]), as far as the zoom margin allows; unzoomed frames keep the source framing. Give `focus` [fx, fy] only to zoom on something else (screen content); no face found / range has a `vf` layout → centre. Defaults: punch ~1.15, push/pull ~1.08 — keep ≤1.2 on 1080p or it softens. **Feel is on by default** (don't remove it): punch rushes in and settles with a ~5% overshoot, then creeps 2% over the hold; push/pull ease in and out; a slow handheld drift runs while zoomed; unset `to`/`ramp` vary ±20% per clip (seeded, re-renders identical). Per-zoom knobs: `overshoot` (1.2), `creep` (0.02), `drift` (1.0) — set to 0 for a deliberately rigid move. Captions/overlays don't zoom (burned after). Use sparingly: 1 punch per ~15-20s reads as emphasis, more reads as nervous.

Cut edges and caption times come from the 10ms loudness envelope (`ratchet/envelope.py`), never from raw ASR word times (ends run up to 0.4s early → clipped words). For another creator's clip with music under it, check each cut by transcribing the rendered piece.

For animations, create `<edit>/animations/slot_<id>/` with `Bash` and spawn a sub-agent via the `Agent` tool.

## Workspace workflow

- **New idea:** `ratchet new "<Topic>" [--script draft.md]` → `videos/in progress/<YYYY-MM-DD> <Topic>/` with
  `script.md` (`ratchet docx "<folder>"` exports it to Word without the brackets). Date = when the idea
  started. Given a topic + rough idea, draft a bare-bones script (hook / beats / CTA, as `[me, Hook] words` paragraphs) in the
  theme's voice (`THEME.md`), **mark it against the story ladder (`guides/storytelling.md`) and run `ratchet score "<folder>"`
  before showing it**. Show the score, the level and what blocks the next one; rescore after each round so the change shows.
- **Lessons:** read the workspace's `lessons.md` before drafting a script or planning an edit and apply it unasked.
  When feedback on a script or cut reveals something general, add it there right away. At publish, ask what worked /
  didn't and record it.
- **Iteration loop:** `ratchet build "<folder>" --ver all` → `ratchet serve "<folder>" --ver <ver>` (background; open
  `http://localhost:8765/storyboard_edl_<ver>.html`) → the user leaves per-clip notes → they auto-save to
  `edit/storyboard_edl_<ver>_notes.md` → read that file (no paste needed) → fix in `edit/video.py` (or core + a test,
  if the fix is general) by clip number → repeat.
- **Publish:** first the thumbnails (`edit/thumb.json`: 2-4 word headline that says what the video is about, an
  expressive cutout frame, 1-2 images of the subject, optional badge → `ratchet thumbnail "<folder>"`; show them) and
  the posts (`edit/copy.md`, one section each for YouTube, X, TikTok, Instagram and Facebook, following
  `guides/posting.md` and the theme's voice). Then `ratchet publish "<folder>" <render>=<platform> ...` copies the renders
  into `publish/` dated and moves the folder to `videos/published/` (`--keep`: the folder holds other ideas, so only
  the finished files go to `videos/published/<date> <Topic>/publish/`). Publish refuses without thumbnails and copy.
- Footage in `footage/` and `resources/` is never modified or deleted.

## The process

1. **Inventory.** `ffprobe` every source. `ratchet transcribe "<folder>"` (transcribes, aligns, packs `takes_packed.md`). Sample one or two `timeline_view`s for a visual first impression.
2. **Pre-scan for problems.** One pass over `takes_packed.md` to note verbal slips, obvious mis-speaks, or phrasings to avoid. Plain list, feed into the editor brief.
3. **Converse.** Describe what you see in plain English. Ask questions *shaped by the material*. Collect: content type, target length/aspect, aesthetic/brand direction, pacing feel, must-preserve moments, must-cut moments, animation and grade preferences, subtitle needs. Do not use a fixed checklist — the right questions are different every time.
4. **Propose strategy.** 4–8 sentences: shape, take choices, cut direction, animation plan, grade direction, subtitle style, length estimate. **Wait for confirmation.**
   **The animation plan is part of the first storyboard, not a later pass.** Walk the script and pick the few lines
   where a picture adds something the words can't: a number changing (a chart that moves with the voice), a
   metaphor made literal (a trade, bars over logos), a list (one item per spoken cue, the next on its word),
   a process (input → result), a time span (sun then moon). Each one moves on the speaker's words (`cues=`), and
   the speaker drops into the window only while it plays. Everything else is full frame. Never kinetic text that
   restates the line, and never show the answer on a curiosity-loop line (a list item that is still a tease shows
   `?`). Section markers (`01 …`, `02 …`) go top-left on "first / second / third". Propose each one in a line
   ("on 'X': Y happens"), then build them in parallel sub-agents.
5. **Execute.** Write `edit/video.py` (SCRIPT windows from the editor sub-agent brief, ANCHORS, VERSIONS, overlays). Drill into `ratchet view` at ambiguous moments. Build new animations in parallel sub-agents (as brand-kit templates when reusable). `ratchet build "<folder>" --ver all`.
6. **Preview.** `ratchet build ... --preview` (faster encode) when iterating on looks.
7. **Self-eval (before showing the user).** Run `timeline_view` on the **rendered output** (not the sources) at every cut boundary (±1.5s window). Check each image for:
   - Visual discontinuity / flash / jump at the cut
   - Waveform spike at the boundary (audio pop that slipped past the 30ms fade)
   - Subtitle hidden behind an overlay (Rule 1 violation)
   - Overlay misaligned or showing wrong frames (Rule 4 violation)

   Also sample: first 2s, last 2s, and 2–3 mid-points — check grade consistency, subtitle readability, overall coherence. Run `ffprobe` on the output to verify duration matches the EDL expectation.

   Measure the audio, don't assume it: `ffmpeg -i out.mp4 -af ebur128=peak=true -f null -` for integrated loudness and true peak, plus RMS per section (dialogue, music-only, end card). An end card 15 dB under the dialogue, or effects louder than speech, is a bug. You cannot listen: say so, and report the numbers.

   For anything the user will publish (launch, promo, ad), also spawn one **critic sub-agent** with the rendered file, the EDL, and any reference videos the user gave. Brief it to roast, not to praise: a verdict, ranked problems with timecodes and evidence (frames, levels), and the 5 fixes to do first. Fresh eyes catch what the author stopped seeing — cut-off payoff lines, 0.5s memes, unreadable 28px text at phone size.

   If anything fails: fix → re-render → re-eval. **Cap at 3 self-eval passes** — if issues remain after 3, flag them to the user rather than looping forever. Only present the preview once the self-eval passes.
8. **Storyboard.** `ratchet build` writes it; `ratchet serve "<folder>"` (background) and hand the user the URL. Fix every ⚠ edge before they see it.
9. **Iterate + persist.** Feedback arrives as clip numbers ("clip 7 too short", "clip 12 cuts off my sound") or as pasted storyboard notes (`- clip N (out a-b s, src c-d): note`). Clip N = `edl["ranges"][N-1]`; match on the src times, since numbers shift after an edit. Change `edit/video.py` (windows, pads, anchors) or `ratchet/` (rules, with a test), never edl.json by hand: the next build overwrites it. Sound cut off → move that edge out to the first silent run in the envelope. Re-render, re-storyboard, list what changed per clip number. Never re-transcribe. Final render on confirmation. Append to `project.md`.

## Cut craft (techniques)

- **Audio-first.** Candidate cuts from word boundaries and silence gaps.
- **Preserve peaks.** Laughs, punchlines, emphasis beats. Extend past punchlines to include reactions — the laugh IS the beat.
- **Speaker handoffs** benefit from air between utterances. Common values: 400–600ms. Less for fast-paced, more for cinematic. Taste call.
- **Audio events as signals.** `(laughs)`, `(sighs)`, `(applause)` mark beats. Extend past them.
- **Silence gaps are cut candidates.** Silences ≥400ms are usually the cleanest. 150–400ms phrase boundaries are usable with a visual check. <150ms is unsafe (mid-phrase).
- **Example cut padding**: 50ms before the first kept word, 80ms after the last. Tighter for montage energy, looser for documentary. Stay in the 30–200ms working window (Hard Rule 7).
- **Never reason audio and video independently.** Every cut must work on both tracks.

## The packed transcript (primary reading view)

`ratchet pack` (part of `ratchet transcribe`) reads all `transcripts/*.json` and produces one markdown file where each take is a list of phrase-level lines, each prefixed with its `[start-end]` time range. Phrases break on any silence ≥ 0.5s OR speaker change. This is the artifact the editor sub-agent reads to pick cuts — it gives word-boundary precision from text alone at 1/10 the tokens of raw JSON.

Example line:
```
## C0103  (duration: 43.0s, 8 phrases)
  [002.52-005.36] S0 Ninety percent of what a web agent does is completely wasted.
  [006.08-006.74] S0 We fixed this.
```

## Editor sub-agent brief (for multi-take selection)

When the task is "pick the best take of each beat across many clips," spawn a dedicated sub-agent with a brief shaped like this. The structure is load-bearing; the pitch-shape example is not.

```
You are editing a <type> video. Pick the best take of each beat and 
assemble them chronologically by beat, not by source clip order.

INPUTS:
  - takes_packed.md (time-annotated phrase-level transcripts of all takes)
  - Product/narrative context: <2 sentences from the user>
  - Speaker(s): <name, role, delivery style note>
  - Expected structure: <pick an archetype or invent one>
  - Verbal slips to avoid: <list from the pre-scan pass>
  - Target runtime: <seconds>

Common structural archetypes (pick, adapt, or invent):
  - Tech launch / demo:   HOOK → PROBLEM → SOLUTION → BENEFIT → EXAMPLE → CTA
  - Tutorial:             INTRO → SETUP → STEPS → GOTCHAS → RECAP
  - Interview:            (QUESTION → ANSWER → FOLLOWUP) repeat
  - Travel / event:       ARRIVAL → HIGHLIGHTS → QUIET MOMENTS → DEPARTURE
  - Documentary:          THESIS → EVIDENCE → COUNTERPOINT → CONCLUSION
  - Music / performance:  INTRO → VERSE → CHORUS → BRIDGE → OUTRO
  - Or invent your own.

RULES:
  - Start/end times must fall on word boundaries from the transcript.
  - Pad cut boundaries (working window 30–200ms).
  - Prefer silences ≥ 400ms as cut targets.
  - Unavoidable slips are kept if no better take exists. Note them in "reason".
  - If over budget, revise: drop a beat or trim tails. Report total and self-correct.

OUTPUT (JSON array, no prose):
  [{"source": "C0103", "start": 2.42, "end": 6.85, "beat": "HOOK",
    "quote": "...", "reason": "..."}, ...]

Return the final EDL and a one-line total runtime check.
```

## Color grade (when requested)

Your job is to **reason about the image**, not apply a preset. Look at a frame (via `timeline_view`), decide what's wrong, adjust one thing, look again.

Mental model is ASC CDL. Per channel: `out = (in * slope + offset) ** power`, then global saturation. `slope` → highlights, `offset` → shadows, `power` → midtones.

**Example filter chains** (`ratchet grade --list-presets` names them; use them as starting points or mix your own):

- **`warm_cinematic`** — retro/technical, subtle teal/orange split, desaturated. Safe for talking heads.
- **`neutral_punch`** — minimal corrective: contrast bump + gentle S-curve. No hue shifts.
- **`none`** — straight copy. Default when the user hasn't asked.

For anything else — portraiture, nature, product, music video, documentary — invent your own chain. `ratchet grade --filter '<raw ffmpeg>'` accepts any filter string.

Hard rules: apply **per-segment during extraction** (not post-concat, which re-encodes twice). Never go aggressive without testing skin tones.

## Subtitles (when requested)

Subtitles have three dimensions worth reasoning about: **chunking** (1/2/3/sentence per line), **case** (UPPER/Title/Natural), and **placement** (margin from bottom). The right combo depends on content.

**Worked styles** — pick, adapt, or invent:

**`bold-overlay`** — short-form tech launch, fast-paced social. ~2-word chunks, UPPERCASE, break on punctuation and pauses ≥ 0.3s, grow to 3 words rather than flash a cue < 0.35s (`chunk_words` in `ratchet/captions.py`), Helvetica 18 Bold, white-on-outline, `MarginV=90` (clear of the apps' buttons; never below about 75). `ratchet/render.py` ships with this as `SUB_FORCE_STYLE`.

```
FontName=Helvetica,FontSize=18,Bold=1,
PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BackColour=&H00000000,
BorderStyle=1,Outline=2,Shadow=0,
Alignment=2,MarginV=90
```

**`natural-sentence`** (if you invent this mode) — narrative, documentary, education. 4–7 word chunks, sentence case, break on natural pauses, `MarginV=60–80`, larger font for readability, slightly wider max-width. No shipped force_style — design one if you need it.

Invent a third style if neither fits. Hard rules: subtitles LAST (Rule 1), output-timeline offsets (Rule 5).

## Animations (when requested)

Animations match the content and the brand. **Get the palette, font, and visual language from the conversation** — never assume a default. If the user hasn't told you, propose a palette in the strategy phase and wait for confirmation before building anything.

**Tool options:**

Pick the engine per animation slot. Do not default to Remotion just because the animation is web-adjacent.

- **HyperFrames** — Browser-native HTML/CSS/GSAP video compositions: product UI motion, website-to-video or mockup-to-video captures, kinetic typography, landing-page/storyboard promos, data-driven UI states, transparent WebM overlays, and clips that need deterministic frame capture plus HyperFrames lint/validate/render checks. Best when the animation should be authored and verified like a web composition instead of a React component tree.
- **Remotion** — React/CSS compositions with component state, reusable React primitives, or an existing Remotion brand system. Best when the user specifically asks for React/Remotion or when React composition is the simpler authoring model.
- **Manim** — formal diagrams, state machines, equation derivations, graph morphs. For depth, see the [manim-video skill](https://github.com/NousResearch/hermes-agent/tree/main/skills/creative/manim-video) (not included).
- **PIL + PNG sequence + ffmpeg** — simple overlay cards: counters, typewriter text, single bar reveals, progressive draws. Fast to iterate, any aesthetic you want.

For HyperFrames slots, scaffold the slot inside `edit/animations/slot_<id>/` with `npx --yes hyperframes init . --example blank --non-interactive --skip-skills`, build the HTML composition there, run the HyperFrames checks that fit the slot (`lint`, `validate`, and a draft render when practical), then produce the final overlay video with `npx --yes hyperframes render . -o render.mp4` or `--format webm -o render.webm` when alpha is required. Point the EDL overlay `file` at the actual rendered path.

For Remotion slots, keep the Remotion project isolated inside the same slot directory, scaffold with `npx create-video@latest` or install Remotion locally there, render the composition to `render.mp4` with the project-local `remotion render` command, and verify duration and dimensions with `ffprobe`.

None is mandatory. Invent hybrids if useful (e.g., PIL background with a HyperFrames or Remotion layer on top).

**Duration rules of thumb, context-dependent:**

- **Sync-to-narration explanations.** A viewer needs to parse the content at 1×. Rough floor 3s, typical 5–7s for simple cards, 8–14s for complex diagrams.
- **Beat-synced accents** (music video, fast montage). 0.5–2s is fine — they're visual accents, not information. The "readable at 1×" rule becomes *"recognizable at 1×"*, not *"fully parseable."*
- **Hold the final frame ≥ 1s** before the cut (universal).
- **Over voiceover:** total duration ≥ `narration_length + 1s` (universal).
- **Never parallel-reveal independent elements** — the eye can't track two new things at once. One thing, pause, next thing.

**Animation payoff timing (rule for sync-to-narration):** get the payoff word's timestamp. Start the overlay `reveal_duration` seconds earlier so the landing frame coincides with the spoken payoff word. Without this sync the animation feels disconnected.

**Easing** (universal — never `linear`, it looks robotic):

```python
def ease_out_cubic(t):    return 1 - (1 - t) ** 3
def ease_in_out_cubic(t):
    if t < 0.5: return 4 * t ** 3
    return 1 - (-2 * t + 2) ** 3 / 2
```

`ease_out_cubic` for single reveals (slow landing). `ease_in_out_cubic` for continuous draws.

**Typing text anchor trick:** center on the FULL string's width, not the partial-string width — otherwise text slides left during reveal.

**Example palette** (one aesthetic among infinite):
- Background `(10, 10, 10)` near-black
- Accent `#FF5A00` / `(255, 90, 0)` orange
- Labels `(110, 110, 110)` dim gray
- Font: Menlo Bold at `/System/Library/Fonts/Menlo.ttc` (index 1)
- ≤ 2 accent colors, ~40% empty space, minimal chrome
- Result: terminal / retro tech feel

This is one style. If the brand is warm and serif, use that. If it's colorful and playful, use that. If the user handed you a style guide, follow it. If they didn't, propose one and confirm.

**Fonts fail silently.** A web font that didn't load renders in a fallback face with no error — the video ships in "almost Arial". In HyperFrames/Remotion, await the font load and then assert it: `if (!document.fonts.check('700 76px "Inter"')) throw new Error(...)`. In PIL, pass an explicit font path; never rely on the default.

**Worked example — "show the edit" hook.** Instead of a title card, the first 3s visualize the editing itself: each transcript word pops in on its transcript timestamp, with bars under it drawn from the real audio envelope; a filler ("ummm") grows letter by letter while it is spoken, turns orange and is cut out on screen at the same frame the audio cuts, and the next line lands immediately. It works because the picture is *driven by the same data as the sound* — one composition (Remotion) reads frame-exact word/envelope JSON produced in Python, so nothing can drift. Use the idea whenever the story is "we removed something": make the removal visible.

**Parallel sub-agent brief** — each animation is one sub-agent spawned via the `Agent` tool. Each prompt is self-contained (sub-agents have no parent context). Include:

1. One-sentence goal: *"Build ONE animation: [spec]. Nothing else."*
2. Absolute output path (`<edit>/animations/slot_<id>/render.mp4`)
3. Exact technical spec: resolution, fps, codec, pix_fmt, CRF, duration
4. Style palette as concrete values (RGB tuples, hex, or reference to a design system)
5. Font path with index
6. Frame-by-frame timeline (what happens when, with easing)
7. Anti-list ("no chrome, no extras, no titles unless specified")
8. Code pattern reference (copy helpers inline, don't import across slots)
9. Deliverable checklist (script, render, verify duration via ffprobe, report)
10. **"Do not ask questions. If anything is ambiguous, pick the most obvious interpretation and proceed."**

One sub-agent = one file (unique filenames, parallel agents don't overwrite each other).

## Music and sound effects (when requested)

Sound is where generated videos sound cheap. Worked rules from launch edits:

- **Fewer effects.** Every effect is tied to something visible (a cut, a landing, a click). ~20 stock whooshes/risers/impacts in 18s reads as generic; ~8 reads as designed.
- **Hit on the frame.** Most effects have an attack (silence or a build before the transient). Measure it (first sample above ~-30 dBFS of the peak) and start the file `attack` seconds *before* the visible contact frame.
- **Duck music under speech** (roughly -12 to -15 dB relative to its music-only level), and ramp it out before a stinger or end card instead of letting its own tail decay under your CTA.
- **Master once:** mix to PCM, then two-pass loudnorm (-14 LUFS, true peak ≤ -1 dBTP) on the final mix. Then measure per section (see Self-eval).
- **Music taste is the user's call.** Generated music defaults to "hype"; offer two contrasting beds and let the user listen. Don't claim a mix sounds good — you can only measure it.

## Output spec

Match the source unless the user asked for something specific. Common targets: `1920×1080@24` cinematic, `1920×1080@30` screen content, `1080×1920@30` vertical social, `3840×2160@24` 4K cinema, `1080×1080@30` square. `ratchet/render.py` scales any source to a 1920 px long side, and `ratchet build` makes 9:16. Worth asking the user which delivery format matters.

## EDL format

```json
{
  "version": 1,
  "sources": {"C0103": "/abs/path/C0103.MP4", "C0108": "/abs/path/C0108.MP4"},
  "ranges": [
    {"source": "C0103", "start": 2.42, "end": 6.85,
     "beat": "HOOK", "quote": "...", "reason": "Cleanest delivery, stops before slip at 38.46."},
    {"source": "C0108", "start": 14.30, "end": 28.90,
     "beat": "SOLUTION", "quote": "...", "reason": "Only take without the false start."}
  ],
  "grade": "warm_cinematic",
  "overlays": [
    {"file": "animations/slot_1/render.mp4", "start_in_output": 0.0, "duration": 5.0}
  ],
  "subtitles": "master.srt",
  "total_duration_s": 87.4
}
```

`grade` is a preset name or raw ffmpeg filter. `overlays` are rendered animation clips; paths are relative to `edit/`. `subtitles` is optional and applied LAST.

## Memory — `project.md`

Append one section per session at `<edit>/project.md`:

```markdown
## Session N — YYYY-MM-DD

**Strategy:** one paragraph describing the approach
**Decisions:** take choices, cuts, grades, animations + why
**Reasoning log:** one-line rationale for non-obvious decisions
**Outstanding:** deferred items
```

On startup, read `project.md` if it exists and summarize the last session in one sentence before asking whether to continue.

## Anti-patterns

Things that consistently fail regardless of style:

- **Hierarchical pre-computed codec formats** with USABILITY / tone tags / shot layers. Over-engineering. Derive from the transcript at decision time.
- **Hand-tuned moment-scoring functions.** The LLM picks better than any heuristic you'll write.
- **Whisper SRT / phrase-level output.** Loses sub-second gap data. Always word-level verbatim.
- **Raw Whisper word times.** They drift 0.2-0.5s; always run alignment (`ratchet transcribe` does).
- **Burning subtitles into base before compositing overlays.** Overlays hide them. (Hard Rule 1.)
- **Single-pass filtergraph when you have overlays.** Double re-encodes. Use per-segment extract → concat.
- **Linear animation easing.** Looks robotic. Always cubic.
- **Unverified web fonts.** A failed load silently falls back to a system face. Assert the font loaded before rendering.
- **Stock SFX on every transition.** Tie each effect to a visible event; cap the count.
- **Hard audio cuts at segment boundaries.** Audible pops. (Hard Rule 3.)
- **Typing text centered on the partial string.** Text slides left as it grows.
- **Sequential sub-agents for multiple animations.** Always parallel.
- **Editing before confirming the strategy.** Never.
- **Re-transcribing cached sources.** Immutable outputs of immutable inputs.
- **Assuming what kind of video it is.** Look first, ask second, edit last.
