#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Claude Diary — favourites. Zero tokens, pure file operations.

  favourite.py hook              UserPromptSubmit hook: catches "/ccdiary <text>",
                                 saves it and blocks the prompt (never reaches the model)
  favourite.py add "text"        add a favourite (or: add --stdin)
  favourite.py remove <id>       remove by id
  favourite.py sync              regenerate favourites.txt + viewer/favs.js
  favourite.py list              print favourites as JSON

Storage: favourites.json (source of truth) mirrored to favourites.txt (pure text)
and viewer/favs.js (for the H5 viewer when opened without the server).
"""

import hashlib
import json
import os
import re
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
FAVS_JSON = BASE / "favourites.json"
FAVS_TXT = BASE / "favourites.txt"
FAVS_JS = BASE / "viewer" / "favs.js"
_LOCK = threading.Lock()

CCDIARY = re.compile(r"^\s*/?ccdiary\b[:：]?\s*([\s\S]*)$", re.I)


def _now():
    return datetime.now(timezone.utc).isoformat()


def load():
    try:
        favs = json.loads(FAVS_JSON.read_text(encoding="utf-8"))
        if not isinstance(favs, list):
            raise ValueError
    except Exception:
        favs = []
    return sorted(favs, key=lambda f: f.get("ts") or "", reverse=True)


def _local(ts):
    try:
        return datetime.fromisoformat(ts).astimezone().strftime("%Y-%m-%d %H:%M")
    except Exception:
        return (ts or "")[:16].replace("T", " ")


def _as_text(favs):
    out = ["⭐ Claude Diary — favourites", ""]
    for f in favs:
        src = f.get("title") or ("/ccdiary" if f.get("origin") == "command" else "viewer")
        loc = f" · {f['proj']}" if f.get("proj") else ""
        out += [f"⭐ {_local(f.get('ts'))} · {src}{loc}", f.get("text", ""), "─" * 40, ""]
    return "\n".join(out)


def _write(favs):
    for path, payload in (
        (FAVS_JSON, json.dumps(favs, ensure_ascii=False, indent=1)),
        (FAVS_JS, "window.DIARY_FAVS = " + json.dumps(favs, ensure_ascii=False) + ";"),
        (FAVS_TXT, _as_text(favs)),
    ):
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, path)


def pretty_project(cwd):
    """Same shaping as extract.py: absolute path -> '~/…' pretty form."""
    if not cwd:
        return None
    home = str(Path.home())
    return cwd.replace(home, "~", 1) if cwd.startswith(home) else cwd


def add(text, session=None, title=None, origin="command", proj=None):
    text = (text or "").strip()
    if not text:
        return None
    fid = hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
    with _LOCK:
        favs = load()
        for f in favs:
            if f.get("id") == fid:
                return f  # already a favourite
        entry = {"id": fid, "text": text, "ts": _now(), "origin": origin,
                 "session": session, "title": title, "proj": proj}
        favs.insert(0, entry)
        _write(favs)
    return entry


def remove(fid):
    with _LOCK:
        _write([f for f in load() if f.get("id") != fid])


def run_hook():
    """UserPromptSubmit: on '/ccdiary <text>' save it and block the prompt (0 tokens).
    On anything else, print nothing (plain stdout would be injected as context)."""
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    prompt = data.get("prompt")
    if not isinstance(prompt, str):
        return
    m = CCDIARY.match(prompt)
    if not m:
        return
    text = m.group(1).strip()
    if "[Pasted text #" in text:
        return  # placeholder, not real content: let the /ccdiary command (model) resolve it
    if not text:
        print(json.dumps({"decision": "block",
                          "reason": "⭐ Nothing to save — use: /ccdiary <the text>"},
                         ensure_ascii=False))
        return
    add(text, origin="command", session=data.get("session_id"),
        proj=pretty_project(data.get("cwd")))
    peek = re.sub(r"\s+", " ", text)
    peek = peek[:60] + ("…" if len(peek) > 60 else "")
    print(json.dumps(
        {"decision": "block",
         "reason": f"⭐ Saved to Claude Diary favourites: “{peek}”"},
        ensure_ascii=False))


def main():
    args = sys.argv[1:]
    cmd = args[0] if args else "sync"
    if cmd == "hook":
        run_hook()
    elif cmd == "add":
        text = sys.stdin.read() if "--stdin" in args[1:] else " ".join(
            a for a in args[1:] if a != "--stdin")
        print("⭐ saved" if add(text, origin="command") else "nothing to save")
    elif cmd == "remove" and len(args) > 1:
        remove(args[1])
    elif cmd == "list":
        print(json.dumps(load(), ensure_ascii=False, indent=1))
    else:  # sync
        favs = load()
        _write(favs)
        print(f"⭐ synced {len(favs)} favourites")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # never break a prompt
        print(f"claude-diary favourites: {e}", file=sys.stderr)
    sys.exit(0)
