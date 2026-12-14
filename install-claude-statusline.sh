#!/usr/bin/env bash
# Install the palette-colored Claude Code status line:
#   1. symlink claude/statusline.py to ~/.claude/statusline.py
#   2. set "statusLine" in ~/.claude/settings.json to run it
# An existing regular statusline.py or settings.json is backed up to <name>.bak first.
# A statusLine that runs some other command is left alone unless you pass --force.
# Safe to re-run. Needs python3.
set -euo pipefail
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
force=0
[ "${1:-}" = "--force" ] && force=1

command -v python3 >/dev/null || { echo "error: python3 is required" >&2; exit 1; }

mkdir -p ~/.claude
target=~/.claude/statusline.py
if [ -e "$target" ] && [ ! -L "$target" ]; then
    mv "$target" "$target.bak"
    echo "backed up $target -> $target.bak"
fi
ln -sfn "$repo/claude/statusline.py" "$target"
echo "linked $target -> $repo/claude/statusline.py"

FORCE=$force python3 - <<'EOF'
import json, os, shutil, sys

path = os.path.expanduser("~/.claude/settings.json")
command = "python3 " + os.path.expanduser("~/.claude/statusline.py")
wanted = {"type": "command", "command": command, "padding": 0}

settings = {}
if os.path.exists(path):
    try:
        with open(path) as fh:
            settings = json.load(fh)
    except ValueError as err:
        sys.exit(f"error: {path} is not valid JSON ({err}); fix it and re-run")
    if not isinstance(settings, dict):
        sys.exit(f"error: {path} is not a JSON object")

current = settings.get("statusLine")
if current == wanted:
    print(f"{path} already uses the status line")
    sys.exit(0)
ours = isinstance(current, dict) and "statusline.py" in str(current.get("command", ""))
if current and not ours and os.environ["FORCE"] != "1":
    print(f"{path} already has a different statusLine:")
    print("    " + json.dumps(current))
    print("Left it alone. Re-run with --force to replace it.")
    sys.exit(0)

if os.path.exists(path):
    shutil.copy2(path, path + ".bak")
    print(f"backed up {path} -> {path}.bak")
settings["statusLine"] = wanted
with open(path, "w") as fh:
    json.dump(settings, fh, indent=2)
    fh.write("\n")
print(f"set statusLine in {path}")
EOF

echo "Restart claude from a shell that sourced starship_colors.sh to see it."
