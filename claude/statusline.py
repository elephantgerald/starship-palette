#!/usr/bin/env python3
"""Claude Code status line.

Reads the status JSON from stdin and prints three lines:
  1. cwd (relative to ~), local time, UTC offset
  2. git branch, delta from upstream
  3. model, effort level, context-window fullness bar

Colors are driven by the same palette starship uses, exported by
~/.config/starship_colors.sh as STARSHIP_FG_1 / STARSHIP_FG_2 /
STARSHIP_BG_1..4 (date-seeded random hue). Text uses the palette hue;
genuine signals (context fill, git ahead/behind) keep traffic-light colors.
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime

# --- context window sizing ---------------------------------------------------
# The bar answers "how close am I to auto-compact?", so 100% is the COMPACT
# THRESHOLD, not the raw window.
#
# Three things were wrong before. The limit was pinned at 200_000 while the
# configured model is opus[1m] (a 1M window), so the bar saturated at a fifth of
# real usage. The window is not the threshold anyway, since compaction fires
# with headroom left. And the window is a property of the CURRENTLY SELECTED
# model, so it changes under you the moment you /model — a constant cannot be
# right for more than one model at a time.
#
# The threshold is learned from your own transcripts: an auto-compact records
# compactMetadata.preTokens, the exact context size that triggered it. Until one
# has been observed we fall back to a fraction of the window and mark the number
# with "~" so the bar never implies precision it does not have.

# Every current Claude model ships a 200k window; Sonnet and Opus additionally
# offer an opt-in 1M variant selected by a "[1m]" suffix (e.g. "opus[1m]").
MODEL_WINDOWS = (
    ("haiku", 200_000),
    ("sonnet", 200_000),
    ("opus", 200_000),
    ("fable", 200_000),
)
CONTEXT_LIMIT_DEFAULT = 200_000
CONTEXT_LIMIT_1M = 1_000_000
AUTOCOMPACT_FRACTION = 0.90   # estimate only; replaced by an observed value


def _family(text):
    """The model family named in text ("opus", "sonnet", ...), or None."""
    for name, _ in MODEL_WINDOWS:
        if name in text:
            return name
    return None


def _model_identity(data):
    """Everything we know about which model is live, lowercased."""
    m = data.get("model") or {}
    ident = " ".join(str(m.get(k, "")) for k in ("id", "display_name")).lower()
    if "1m" not in ident:
        # The payload's model id often omits the variant marker, so consult the
        # configured value for that one bit. Only for the marker — the payload
        # stays authoritative for WHICH model, since it tracks /model live. So
        # borrow it only when the configured model is the same family: after
        # /model from opus[1m] to sonnet, the setting no longer describes it.
        try:
            with open(os.path.expanduser("~/.claude/settings.json")) as fh:
                configured = str(json.load(fh).get("model", "")).lower()
        except Exception:
            configured = ""
        live = _family(ident)
        if "1m" in configured and (live is None or live == _family(configured)):
            ident += " " + configured
    return ident


def context_limit(data, used=0):
    """Context window for the currently selected model, in tokens.

    Inference from the model name is a starting point, not the answer. A prompt
    that has actually been sent is proof the window is at least that large, so
    an observed size always overrides the guess — which keeps the bar honest if
    the model lineup changes, if the marker format changes, or if the payload
    simply does not say. CLAUDE_CTX_LIMIT overrides everything.
    """
    env = os.environ.get("CLAUDE_CTX_LIMIT")
    if env and env.isdigit() and int(env) > 0:
        return int(env)

    # Claude Code (2.1.x) reports the live window itself; that beats any guess.
    size = (data.get("context_window") or {}).get("context_window_size")
    if isinstance(size, int) and size > 0:
        return max(size, used)

    ident = _model_identity(data)
    limit = dict(MODEL_WINDOWS).get(_family(ident), CONTEXT_LIMIT_DEFAULT)
    if "1m" in ident:
        limit = CONTEXT_LIMIT_1M

    if used > limit:
        limit = CONTEXT_LIMIT_1M if used <= CONTEXT_LIMIT_1M else used
    return limit


# --- palette (shared with starship via env vars) ----------------------------
RESET = "\033[0m"
BOLD = "\033[1m"


def _rgb(hex_str, default):
    s = (hex_str or "").lstrip("#")
    if len(s) != 6:
        s = default
    try:
        return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return tuple(int(default[i:i + 2], 16) for i in (0, 2, 4))


def _scale(rgb, f):
    return tuple(max(0, min(255, int(c * f))) for c in rgb)


def _fg(rgb):
    return f"\033[38;2;{rgb[0]};{rgb[1]};{rgb[2]}m"


# FG_1 is the loud/primary hue; derive muted + faint tones from it so they
# stay in-hue and legible on the terminal's plain background (FG_2 is tuned
# for colored powerline backgrounds and is too dark here).
_FG1 = _rgb(os.environ.get("STARSHIP_FG_1"), "C070FF")
PRIMARY = _fg(_FG1)
MUTED = _fg(_scale(_FG1, 0.55))
FAINT = _fg(_scale(_FG1, 0.30))

# Signal colors — git ahead/behind keep traffic-light meaning.
GREEN = _fg((80, 220, 120))
RED = _fg((235, 90, 90))
AMBER = _fg((235, 180, 80))


def _clean(value):
    """Drop control characters (C0, DEL, C1) before a value reaches the terminal.

    The directory, branch, model name and effort level come from the payload,
    the filesystem, git and a project's own .claude/settings.json. A cloned
    repo controls some of those, and an escape sequence in one could rewrite
    the terminal title, plant clipboard data (OSC 52) or spoof the display.
    """
    return "".join(c for c in str(value) if c >= " " and not "\x7f" <= c <= "\x9f")


def read_input():
    try:
        return json.load(sys.stdin)
    except Exception:
        return {}


def _cwd(data):
    return (
        data.get("cwd")
        or data.get("workspace", {}).get("current_dir")
        or os.getcwd()
    )


def git(cwd, *args):
    try:
        out = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=2,
        )
        if out.returncode == 0:
            return out.stdout.strip()
    except Exception:
        pass
    return None


def line_dir_time(data):
    cwd = _cwd(data)
    home = os.path.expanduser("~")
    if cwd == home:
        pretty = "~"
    elif cwd.startswith(home + os.sep):
        pretty = "~" + cwd[len(home):]
    else:
        pretty = cwd

    clock = datetime.now().strftime("%H:%M:%S")
    off = time.strftime("%z")  # like +0000 / -0700
    off = f"UTC{off[:3]}:{off[3:]}" if len(off) == 5 else "UTC"

    return f"{PRIMARY}{BOLD}{_clean(pretty)}{RESET}  {MUTED}◷ {clock}  {off}{RESET}"


def line_git(data):
    cwd = _cwd(data)
    branch = git(cwd, "rev-parse", "--abbrev-ref", "HEAD")
    if not branch:
        return f"{FAINT}⌥ not a git repo{RESET}"

    parts = [f"{PRIMARY}⌥ {_clean(branch)}{RESET}"]
    counts = git(cwd, "rev-list", "--left-right", "--count", "@{upstream}...HEAD")
    if counts and "\t" in counts:
        behind, ahead = (int(x) for x in counts.split("\t")[:2])
        if ahead == 0 and behind == 0:
            parts.append(f"{MUTED}≡ up to date{RESET}")
        else:
            seg = []
            if ahead:
                seg.append(f"{GREEN}↑{ahead}{RESET}")
            if behind:
                seg.append(f"{RED}↓{behind}{RESET}")
            parts.append(" ".join(seg))
    else:
        parts.append(f"{FAINT}no upstream{RESET}")

    return "  ".join(parts)


def read_effort(data):
    for key in ("effortLevel", "effort_level", "effort"):
        val = data.get(key)
        if isinstance(val, dict):
            val = val.get("level")
        if val:
            return str(val)
    for path in (
        os.path.expanduser("~/.claude/settings.json"),
        os.path.join(_cwd(data), ".claude", "settings.json"),
    ):
        try:
            with open(path) as fh:
                cfg = json.load(fh)
            if cfg.get("effortLevel"):
                return str(cfg["effortLevel"])
        except Exception:
            continue
    return "?"


def _tail_lines(path, max_bytes=8_000_000, chunk=262_144):
    """Yield lines from the END of a file backwards, without reading it all.

    Transcripts reach many megabytes and the interesting records — the latest
    request's usage, and the most recent compact — are both near the end. A
    forward scan costs ~0.25 s per render and grows with the session; this
    costs a couple of chunks.
    """
    with open(path, "rb") as fh:
        fh.seek(0, os.SEEK_END)
        pos = fh.tell()
        budget = min(pos, max_bytes)
        rest = b""
        while budget > 0:
            step = min(chunk, budget)
            pos -= step
            budget -= step
            fh.seek(pos)
            buf = fh.read(step) + rest
            parts = buf.split(b"\n")
            rest = parts.pop(0)      # may be a partial line; carry it down
            for raw in reversed(parts):
                if raw.strip():
                    yield raw.decode("utf-8", "replace")
        if rest.strip():
            yield rest.decode("utf-8", "replace")


def scan_transcript(data):
    """(tokens_in_context, observed_threshold), scanning from the end.

    tokens_in_context is the last real request's total prompt size. Verified
    against compactMetadata.preTokens, which Claude Code records independently:
    348_721 computed vs 348_846 reported for the same moment.

    observed_threshold is preTokens from the most recent AUTO compact — the
    measured size at which this setup actually compacts. Manual /compact
    boundaries are ignored; they say nothing about the threshold.
    """
    tp = data.get("transcript_path")
    if not tp or not os.path.exists(tp):
        return None, None

    used, observed = None, None
    try:
        for line in _tail_lines(tp):
            has_usage = used is None and '"usage"' in line
            has_meta = observed is None and "compactMetadata" in line
            if not (has_usage or has_meta):
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            if obj.get("isSidechain"):
                continue

            if has_meta:
                meta = obj.get("compactMetadata") or {}
                if meta.get("trigger") == "auto" and meta.get("preTokens"):
                    observed = int(meta["preTokens"])
                elif meta:
                    # A manual compact still resets the context, so nothing
                    # older than it can tell us about the current threshold.
                    break

            if has_usage:
                msg = obj.get("message") or {}
                usage = msg.get("usage")
                # A <synthetic> assistant turn carries a usage block with a
                # near-zero total; if one lands last the bar reads ~0%.
                if (
                    usage
                    and usage.get("input_tokens") is not None
                    and msg.get("model") != "<synthetic>"
                ):
                    used = (
                        usage.get("input_tokens", 0)
                        + usage.get("cache_creation_input_tokens", 0)
                        + usage.get("cache_read_input_tokens", 0)
                    )
            if used is not None and observed is not None:
                break
    except Exception:
        return None, None

    return used, observed


def _short(n):
    return f"{n / 1000:.0f}k" if n < 1_000_000 else f"{n / 1_000_000:.2f}M"


def _payload_used(data):
    """Tokens in context for the latest request, as Claude Code reports it."""
    cu = (data.get("context_window") or {}).get("current_usage") or {}
    if cu.get("input_tokens") is None:
        return None
    return (
        cu.get("input_tokens", 0)
        + cu.get("cache_creation_input_tokens", 0)
        + cu.get("cache_read_input_tokens", 0)
    )


def context_bar(data):
    used, observed = scan_transcript(data)
    used = _payload_used(data) or used
    width = 10
    if used is None:
        return f"{MUTED}ctx{RESET} [{FAINT}{'·' * width}{RESET}] {MUTED}--{RESET}"

    limit = context_limit(data, used)
    # An auto-compact seen under a different window (a /model switch, an older
    # version) says nothing about this one. If we're already past it without
    # compacting, or it's far below this window, it isn't the threshold.
    if observed and (observed < used or observed < limit * 0.5 or observed > limit):
        observed = None
    threshold = max(1, observed or int(limit * AUTOCOMPACT_FRACTION))
    mark = "" if observed else "~"

    frac = max(0.0, min(1.0, used / threshold))
    filled = int(round(frac * width))
    pct = int(round(frac * 100))

    # Distance to auto-compact is a genuine signal, so it gets traffic-light
    # colour rather than the palette hue.
    tone = PRIMARY if frac < 0.75 else (AMBER if frac < 0.90 else RED)
    bar = tone + "█" * filled + RESET + FAINT + "░" * (width - filled) + RESET
    return (
        f"{MUTED}ctx{RESET} [{bar}] {tone}{pct}%{RESET} "
        f"{FAINT}{_short(used)}/{mark}{_short(threshold)}{RESET}"
    )


def line_model(data):
    m = data.get("model", {})
    model = _clean(m.get("display_name") or m.get("id") or "?")
    effort = _clean(read_effort(data))
    return (
        f"{PRIMARY}{BOLD}◆ {model}{RESET}  "
        f"{MUTED}effort{RESET} {PRIMARY}{effort}{RESET}  {context_bar(data)}"
    )


def main():
    data = read_input()
    print(line_dir_time(data))
    print(line_git(data))
    print(line_model(data), end="")


if __name__ == "__main__":
    main()
