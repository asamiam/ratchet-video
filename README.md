# Ratchet

A free, open source video editor you drive by conversation with [Claude Code](https://claude.com/claude-code). It is
made for short vertical videos of someone talking: it helps you write the script, transcribes your takes, cuts on word
boundaries, frames the shot, burns captions, animates graphics on the words you say, and gives you a storyboard to leave notes on, round after round, until you publish.

- **Script help:** every draft gets a score out of 100 and a level, from Reporter to Maestro, with what to fix next
  (`ratchet score`). The marks are quotes from your script, checked by code, not a number a model made up.
  The opening gets its own hook score, and `ratchet results` checks the scores against your real views and retention.
- **Cutting:** local transcription (faster-whisper + forced alignment), cuts snapped to the audio, never inside a word.
- **Short-form layouts:** full frame with eyes on the upper third, or a "window" layout (you at the bottom, graphics
  above) that switches automatically while a graphic is on screen. Platform safe zones built in.
- **Motion graphics:** HyperFrames templates (stat cards, headers, tags, kinetic type, lit-up lists, end card) timed
  to words from the transcript.
- **Storyboard:** every clip with frames, times and a notes box; notes save to a file Claude reads next round.
- **Dashboard:** `ratchet dashboard` opens a page on your computer to start videos, write scripts, drop in footage, move and
  reuse lines, and see every video with its scores and what it did on each platform.
- **Publishing:** thumbnails, per-platform post copy rules, dated publish folders.

## Install

```sh
git clone https://github.com/asamiam/ratchet-video.git && cd ratchet-video
conda env create -f environment.yml && conda activate video
ratchet setup
```

That is everything: Python 3.14, ffmpeg, Node.js, pandoc and the libraries come with the environment, and `ratchet setup`
fetches the models into it (about 4.5 GB), then renders a test graphic. Your footage stays on your computer: transcribing,
cutting and rendering all run there. Claude Code reads the transcripts and still frames it needs to edit.
`ratchet setup --check` says what is missing.

**What it can't do yet**

- Speech in languages other than English.
- Finished videos in any shape but vertical (9:16). Your takes can be wide or vertical.
- Windows is untested. It is made on a Mac and its tests also run on Linux; there, set `font`, `css_font` and `font_file` in
  your `theme.toml`, because the default look uses a Mac font.
- Motion graphics need the internet: their animation library and renderer load from the web.

| Model | For | Licence |
|---|---|---|
| faster-whisper large-v3 | transcripts | MIT |
| torchaudio MMS_FA | exact word times | **CC-BY-NC 4.0 (non-commercial)** |
| Robust Video Matting | background removal | GPL-3.0 |
| OpenCV YuNet | eye tracking | MIT |

The models are downloaded from their authors, not shipped with Ratchet. Check the licences if you sell what you make.

## Use a local model instead of Claude

The skill is plain Markdown and every step is a command, so other agents can drive it. Tried with
[OpenCode](https://opencode.ai) and Qwen 3.8 27B on [Ollama](https://ollama.com):

- **Scoring scripts** works well.
- **A first rough cut** works, but check it: it can leave a false start in. Start `opencode` in your workspace, where it
  finds the skill in `.claude/skills/`. Turn long thinking off (`"options": {"reasoningEffort": "none"}` on the model),
  or it can run out of output before writing the cut, and give it 128k+ tokens of context.
- **Graphics, storyboard rounds and publishing** haven't been tried with a local model.

`ratchet score "<folder>" --judge <model>` needs only Ollama. Claude does the scoring unless you choose otherwise; for a
Score button on the dashboard that uses your model, add this to `ratchet.toml`:

```toml
[score]
judge = "qwen3.8:27b"
```

## Make it yours: workspace + theme

```sh
ratchet init ~/Videos/my-channel      # ratchet.toml, videos/, lessons.md, CLAUDE.md, theme/, .claude/skills/ratchet
cd ~/Videos/my-channel && claude    # then: "new video about <topic>: <rough idea>"
```

Your workspace is yours (keep it private); Ratchet stays generic. The **theme** folder is your extension:

| File | What it changes |
|---|---|
| `theme/theme.toml` | colours, fonts, window-layout backgrounds (override any key of [`ratchet/kit/theme.toml`](ratchet/kit/theme.toml)) |
| `theme/assets/` | `sting.mp4` (intro sting), `logo.png` (end card), anything your templates use |
| `theme/motion/*.html` | your own templates, or a same-named one replacing a core template |
| `theme/brand.css` | extra CSS for the templates (colours already come from `theme.toml`) |
| `theme/commands/*.py` | your own commands: `theme/commands/hello.py` runs as `ratchet hello` |
| `theme/THEME.md` | your voice: who you are, signature, recurring lines, CTA. Claude reads it before writing |

To share commands between workspaces, put them in a package with an entry point and `pip install` it beside Ratchet:

```toml
[project.entry-points."ratchet.commands"]
hello = "my_addon:main"                   # runs as `ratchet hello`
```

## See what works: the dashboard

```sh
cd ~/Videos/my-channel && ratchet dashboard
```

It runs on your computer, for you only. **+** starts a video. Its **Script** tab is plain text to write in, with who says each paragraph, its
section and its time beside it (Copy text leaves those out), highlights of what works and what to improve, the scores, and a chat with Claude.
Drop footage or clips anywhere on the video's pages and they are copied into its folder. In **Edit**, move, remove or reuse lines and leave notes for Claude (Send notes tells it they're ready); Render builds the
video. Your script file and footage are never changed, so every edit can be undone.

Two kinds of numbers are optional, both set in `ratchet.toml`. What you don't set up doesn't show.

```toml
[measures]                                # what you make videos for, counted per day
Sales = "exports/sales.csv"               # a file with "2026-12-01, 14" lines
Visits = "python visits.py"               # or any command that prints them

[tetra]                                   # views and retention, if you log them as goals in Tetra (read with tetra-cli)
views = "Social Media > Audience"
retention = "Social Media > Retention"
```

Put `leads = "Sales"` at the top of `ratchet.toml` to show one of them as a Leads column beside every video.
You can also type or paste daily numbers on the page. Add an origin to see where they came from: `2026-12-01, 9, tiktok.com`. Views and retention can also be a `results.csv` you
keep yourself (`ratchet results --help`); [Tetra](https://tetraseneca.com) is a goal tracker, and only one way to fill it.

A video's `edit/video.py` is Python and `ratchet.toml` can name commands to run, so only open workspaces you trust.

## Commands

`ratchet` alone lists them. The main loop: `ratchet new "<Topic>"` → record → `ratchet transcribe "<folder>"` → write
`edit/video.py` with Claude → `ratchet build "<folder>" --ver all` → `ratchet serve "<folder>"` (storyboard + notes) →
repeat → `ratchet thumbnail` → `ratchet publish`.

## Develop

```sh
python -m pytest -q && ruff check
```

The tests make their own tiny footage, so they need nothing but the environment.

| Part | Modules in `ratchet/` |
|---|---|
| The edit, from spec to finished video | `spec` `cut` `framing` `zoom` `timeline` `layout` `overlays` `motion` `grade` `captions` `render` `pipeline` |
| Listening and looking | `transcribe` `transcribe_local` `align` `pack` `words` `envelope` `sync` `eyes` `matte` `timeline_view` |
| Scripts and scores | `script` `score` `hook` `results` `measures` |
| Pages | `dashboard` `files` `changes` `library` `notes` `storyboard` `web`, and `kit/dashboard/` (plain JavaScript, no build step) |
| Workspace and install | `cli` `workspace` `project` `paths` `theme` `thumbnail` `models` `setup` `media` |
| Optional | `tetra` |

`kit/` holds the default look, the motion templates and what `ratchet init` copies. `skill/` is what Claude reads.

Fixes and ideas are welcome:

- Start with a failing test. `spec`, `cut` and `overlays` are what people's own `video.py` files import, so keep those names working.
- Anything about one creator's look or voice belongs in a theme. Ratchet itself stays neutral.
- A video folder only holds data (`edit/video.py`); shared logic goes in `ratchet/`.

## Credits

The editing skill (`ratchet/skill/`) began as [browser-use/video-use](https://github.com/browser-use/video-use)
(MIT, see `ratchet/LICENSE-video-use`). Motion templates use [HyperFrames](https://hyperframes.heygen.com)
and [GSAP](https://gsap.com), which load when a graphic is rendered.
