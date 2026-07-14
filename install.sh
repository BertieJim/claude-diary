#!/bin/bash
# 📖 Claude Diary installer — run on any Mac:  bash install.sh
# Idempotent: safe to re-run any time (also use it after moving this folder).
set -e
BASE="$(cd "$(dirname "$0")" && pwd)"
echo "📖 Installing Claude Diary from: $BASE"

# 1. (Re)build the clickable app — resolves its own location at runtime,
#    starts the mini viewer server, opens the diary.
if command -v osacompile >/dev/null 2>&1; then
  TMP_DIR="$(mktemp -d)"
  cat > "$TMP_DIR/app.applescript" <<'EOS'
set appPath to POSIX path of (path to me)
set basePath to do shell script "dirname " & quoted form of appPath
do shell script "/usr/bin/python3 " & quoted form of (basePath & "/extract.py") & " --quiet"
set diaryURL to do shell script "/usr/bin/python3 " & quoted form of (basePath & "/serve.py") & " --ensure"
open location diaryURL
EOS
  rm -rf "$BASE/Claude Diary.app"
  osacompile -o "$BASE/Claude Diary.app" "$TMP_DIR/app.applescript"
  rm -rf "$TMP_DIR"
  echo "✅ Claude Diary.app built"
else
  echo "⚠️  osacompile not found (not macOS?) — skipped the app. Run 'python3 serve.py --ensure' and open the printed URL."
fi

# 2. Install the /ccdiary slash command (fallback path when the hook doesn't catch it)
mkdir -p "$HOME/.claude/commands"
sed "s|__BASE__|$BASE|g" > "$HOME/.claude/commands/ccdiary.md" <<'EOF'
---
description: ⭐ Save a quote to Claude Diary favourites
argument-hint: [text worth keeping]
allowed-tools: Bash(/usr/bin/python3 __BASE__/favourite.py:*)
---
Save this text to Claude Diary favourites, exactly as given, by running:

```bash
/usr/bin/python3 "__BASE__/favourite.py" add --stdin <<'CCDIARY_EOF'
$ARGUMENTS
CCDIARY_EOF
```

If the text references pasted content (e.g. "[Pasted text #1]"), substitute the full pasted text inside the heredoc. Then reply with exactly "⭐ Saved to favourites." — nothing else.
EOF
echo "✅ /ccdiary command installed"

# 3. Add / refresh both hooks in ~/.claude/settings.json:
#    Stop → auto-save the diary · UserPromptSubmit → catch /ccdiary with zero tokens
/usr/bin/python3 - "$BASE" <<'EOF'
import json, os, shlex, sys
base = sys.argv[1]
path = os.path.expanduser("~/.claude/settings.json")
os.makedirs(os.path.dirname(path), exist_ok=True)
try:
    with open(path, encoding="utf-8") as f:
        settings = json.load(f)
except FileNotFoundError:
    settings = {}
except Exception:
    sys.exit("⚠️  ~/.claude/settings.json exists but is not valid JSON — fix it first; hooks NOT installed.")
if not isinstance(settings.get("hooks"), dict):
    settings["hooks"] = {}

def ensure_hook(event, frag, entry):
    if not isinstance(settings["hooks"].get(event), list):
        settings["hooks"][event] = []
    lst = settings["hooks"][event]
    lst[:] = [g for g in lst if not any(frag in h.get("command", "")
              for h in g.get("hooks", []) if isinstance(h, dict))]
    lst.append({"hooks": [entry]})

ensure_hook("Stop", "extract.py", {
    "type": "command",
    "command": f"/usr/bin/python3 {shlex.quote(base + '/extract.py')} --quiet",
    "timeout": 60, "async": True, "statusMessage": "Saving diary 📖",
})
ensure_hook("UserPromptSubmit", "favourite.py", {
    "type": "command",
    "command": f"/usr/bin/python3 {shlex.quote(base + '/favourite.py')} hook",
    "timeout": 10, "statusMessage": "Checking for /ccdiary ⭐",
})
with open(path, "w", encoding="utf-8") as f:
    json.dump(settings, f, indent=2, ensure_ascii=False)
print("✅ Hooks installed in ~/.claude/settings.json (diary auto-save + /ccdiary catcher)")
EOF

# 4. First extraction + favourites sync
/usr/bin/python3 "$BASE/extract.py"
/usr/bin/python3 "$BASE/favourite.py" sync

echo ""
echo "🎉 Done! Double-click 'Claude Diary.app' to open your diary."
echo "   If Claude Code is currently running, restart it (or open /hooks once) to load the hooks."
