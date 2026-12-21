# Motion kit

HyperFrames templates (pinned `hyperframes@0.9.64`) shared by every video. They read their colours and font from CSS
variables (`--bg`, `--bg-2`, `--accent`, `--accent-soft`, `--accent-light`, `--highlight`, `--text`, `--paper`,
`--glow`, `--grid`, `--font`) that ratchet writes from the theme's `theme.toml` at render time, so one theme restyles
every template. `brand.css` holds the shared rules (glass card, weights). A theme can add templates or replace one by
name in its `motion/` folder, and reference its own files as `assets/<name>` (the end card uses `assets/logo.png`).

| Template | Variables | Default placement (desktop / mobile) |
|---|---|---|
| `stat_card` | value, label | right third, upper / under the caption band |
| `stamp` | text (`\n` = new line) | right third / under the captions |
| `badge` | value, sub | lower left / under the captions |
| `lower_third` | name, role | lower left |
| `header` | kicker, title, theme (dark/light) | top of the graphics zone (window layout), centred |
| `tag` | text, x, y (tag), px, py (point it labels) | wherever it points; keep inside the safe zone |
| `kinetic` | lines (`\|`-separated; `x` = strike the line before; `*word*` highlight), cues, theme, y, size | graphics zone above the window |
| `steps` | items (`\|`-separated), cues (one per item), title, theme, y | graphics zone, left of the right rail |
| `end_card` | tagline (`*word*` = highlight colour), cta | full frame, opaque |

Most take `x`, `y` (centre, px) to override placement. In a video spec: `o.motion(template, beat, vars)` (cached); `cues=["word", ...]` fills `cues` from the transcript. Render one on its own:

    ratchet motion stat_card --ver mobile --dur 4 \
        --vars '{"value": "42%", "label": "FINISH THE FIRST WEEK"}' -o stat.mov

In: ~0.4 s eased (back.out pop), out: last ~0.3 s. Templates render from a staging folder (core + theme templates,
the theme's `assets/`, merged `brand.css`), so preview with `ratchet motion` rather than opening the file here.
Add a new graphic type as a new template here (or in your theme's `motion/` if it's yours only) (copy one, keep the variables + `place()` pattern), then `npx hyperframes@0.9.64 lint <file>`.
