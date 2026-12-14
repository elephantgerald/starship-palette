# Claude Code status line

The [Claude Code](https://claude.com/claude-code) status line can use the same
daily palette as the Starship prompt, so the bar under Claude's input box shares
the prompt's hue. Nothing in this repo has to change for that to work. The status
line script reads the colors that `starship_colors.sh` already exports.

## What it shows

Three lines, rendered by `~/.claude/statusline.py`:

```
~/PROJECTs/starship-palette  ◷ 14:02:51  UTC-08:00
⌥ main  ≡ up to date
◆ Opus 5.5  effort xhigh  ctx [███░░░░░░░] 31% 279k/~900k
```

1. **Directory and time.** The working directory, shortened with `~`, then the local time and UTC offset.
2. **Git.** The branch, then how far it is ahead (`↑`, green) or behind (`↓`, red) its
   upstream. If either is missing it shows `no upstream` or `not a git repo`.
3. **Model.** The model's display name, the effort level, and a context bar.

### The context bar

The bar is full when Claude Code is about to **auto-compact**. It does not show
how full the whole context window is, because compaction starts before the
window fills.

- **Tokens used** come from `context_window.current_usage` in the status JSON.
  If that's missing, the script reads the latest request's `usage` from the end of
  the session transcript.
- **The threshold** is the `preTokens` value of the most recent automatic compact
  in the transcript, which is the context size where compaction really happened.
  Until the script has seen an automatic compact, it uses 90% of the window and
  puts `~` in front of the number to show that it's an estimate.
- **The window** is `context_window.context_window_size` from the status JSON.
  If that's missing, the script works it out from the model name, using 1M for a
  `[1m]` variant such as `opus[1m]`. Set `CLAUDE_CTX_LIMIT` to a number of tokens
  to override it.
- **Color.** The bar uses the palette color below 75%, amber from 75% to 90%, and red from 90%.

## How it gets the palette

```
~/.bashrc
  └─ source ~/.config/starship_colors.sh   → exports STARSHIP_FG_1, STARSHIP_BG_1…4, …
       └─ claude                              (inherits the shell's environment)
            └─ python3 ~/.claude/statusline.py   (inherits Claude's environment)
```

Claude Code runs the status line command as a child process, so the command gets
the environment of the shell you started `claude` from. The bashrc block that
`install.sh` adds sources `starship_colors.sh` in every interactive shell, which
means `STARSHIP_FG_1` is already set when the script runs.

The script uses only `STARSHIP_FG_1`. It builds three tones from it:

| Tone | Derivation | Used for |
|---|---|---|
| `PRIMARY` | `FG_1` as is | directory, branch, model, effort, context bar under 75% |
| `MUTED` | `FG_1` × 0.55 | clock, labels, `up to date` |
| `FAINT` | `FG_1` × 0.30 | empty part of the bar, token counts, `no upstream` |

`FG_2` and the backgrounds aren't used. They're tuned for text on the prompt's
colored segments, and the status line is drawn on the terminal's own background,
where `FG_2` is too dark. Git ahead/behind and the context warning use fixed
green, amber and red, so their meaning doesn't change from day to day.

The contrast guard in `starship_colors.sh` checks `FG_1` against `BG_1`, not
against the terminal background. On a dark terminal `FG_1` is bright enough to
read. `MUTED` and `FAINT` are dimmed on purpose and aren't contrast-checked.

## Configure it

1. Install the palette (see the [README](../README.md)) and open a new shell. Check
   that the variable is set:

   ```bash
   echo "$STARSHIP_FG_1"   # e.g. #D9A6FF
   ```

2. Run the installer from your clone:

   ```bash
   ~/starship-palette/install-claude-statusline.sh
   ```

   It symlinks [`claude/statusline.py`](../claude/statusline.py) to
   `~/.claude/statusline.py`, so a `git pull` updates it, and sets `statusLine`
   in `~/.claude/settings.json`. Before it replaces an existing regular
   `statusline.py` or edits `settings.json`, it saves a `.bak` copy. If you
   already have a `statusLine` that runs something else, it leaves it alone and
   tells you. Add `--force` to replace it. You can run it again safely. It needs
   Python 3, and the status line also needs `git`.

3. To set it up by hand instead, link or copy the script and add this to
   `~/.claude/settings.json`:

   ```json
   {
     "statusLine": {
       "type": "command",
       "command": "python3 ~/.claude/statusline.py",
       "padding": 0
     }
   }
   ```

   Claude Code sends the session's status JSON to the script on stdin and shows
   whatever it prints. `padding: 0` lines the status line up with the input box.

4. Start `claude` from a shell that sourced the palette. The status line should
   be the same hue as your prompt.

### Effort level

The effort level comes from the status JSON when Claude Code includes it.
Otherwise the script reads `effortLevel` from `~/.claude/settings.json`, then from
`.claude/settings.json` in the project. It shows `?` if it finds neither.

## Things to know

- **The palette is set when `claude` starts.** A session that's still open the
  next day keeps the previous day's colors, and so does a new `claude` started
  from an old shell. Run `source ~/.config/starship_colors.sh` in that shell, or
  open a new one, before starting `claude`.
- **Trying a palette.** Run
  `STARSHIP_HUE=271 STARSHIP_INTENSITY=57 source ~/.config/starship_colors.sh`,
  then start `claude` from that shell. The prompt and the status line both change.
- **Started from somewhere other than bash.** If `claude` runs from the desktop
  app, an IDE, or a shell that didn't source the script, `STARSHIP_FG_1` isn't
  set. The script then falls back to `#C070FF`, a violet.
- **Fonts.** The glyphs (`◷ ⌥ ◆ █ ░ ↑ ↓ ≡`) are ordinary Unicode, so the status
  line doesn't need the Nerd Font that the prompt uses. It does need a terminal
  with 24-bit color.
