#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Claude Diary — mechanical extractor. Zero tokens, zero AI.

Parses the JSONL session transcripts Claude Code already writes to
~/.claude/projects/, keeps only what YOU typed and what CLAUDE said to you
(no thinking chains, no tool calls, no tool results, no system noise),
notes any local server address the session brought up (127.0.0.1:8088 …),
and saves:

  diary/<project>/<date>_<session title>_<id>.txt   — pure-text diary files
  viewer/data.js                                    — data for the H5 viewer

State is kept in state.json so sessions survive even after Claude Code
prunes old transcripts (default: 30 days). Runs incrementally: unchanged
transcript files are never re-parsed.

Usage:
  python3 extract.py            # scan everything, print a summary
  python3 extract.py --quiet    # same, silent (used by the Stop hook)
"""

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
PROJECTS = Path.home() / ".claude" / "projects"
DIARY = BASE / "diary"
VIEWER = BASE / "viewer"
DATA_JS = VIEWER / "data.js"
STATE_PATH = BASE / "state.json"
STATE_VERSION = 2  # bump when parsing changes: live transcripts are re-parsed once

SYS_REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)

# user-message text that is machinery, not diary
NOISE_MARKERS = ("<command-name>", "<local-command-stdout>", "<local-command-caveat>",
                 "<ide_opened_file>", "<ide_selection>", "<ide_diagnostics>")
NOISE_PREFIXES = ("Caveat:", "[Request interrupted", "<bash-input>", "<bash-stdout>",
                  "<bash-stderr>", "This session is being continued from a previous",
                  "/ccdiary")  # favourite captures live in favourites.json instead
HUMAN_SOURCES = ("typed", "queued", "suggestion_accepted")
SLASH_CMD = re.compile(r"^/[A-Za-z0-9_:-]+(\s+\S.*)?$")  # "/usage", "/model sonnet" …

# local server addresses (127.0.0.1:8088, http://localhost:5173/, LAN IPs …).
# Scanned over the whole raw transcript line — the address usually shows up in
# terminal output, which never reaches the diary text itself.
LOCAL_HOST = (r"localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\]|"
              r"192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|"
              r"172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}")
SERVER_RE = re.compile(r"(?<![\w.])(?:https?://)?(" + LOCAL_HOST + r"):(\d{1,5})(?![\w.])", re.I)
MAX_SERVERS = 12  # per session, most recently seen first


def scan_servers(raw, ts, found):
    """Collect 'host:port' local addresses out of one raw transcript line."""
    for host, port in SERVER_RE.findall(raw):
        if not 1 <= int(port) <= 65535:
            continue
        addr = f"{host.lower()}:{int(port)}"
        hit = found.setdefault(addr, {"a": addr, "ts": ts, "n": 0})
        hit["n"] += 1
        hit["ts"] = ts or hit["ts"]


def to_local(ts):
    """ISO UTC timestamp -> local 'YYYY-MM-DD HH:MM' string."""
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt.astimezone().strftime("%Y-%m-%d %H:%M")
    except Exception:
        return (ts or "")[:16].replace("T", " ")


def text_of(content, want_images=False):
    """Pull plain text out of a message content (string or block list)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for b in content:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "text":
                parts.append(b.get("text", ""))
            elif b.get("type") == "image" and want_images:
                parts.append("〔image〕")
        return "\n".join(p for p in parts if p)
    return ""


def is_human_line(line):
    """True if this user line was really produced by the human."""
    origin = line.get("origin")
    if isinstance(origin, dict):
        return origin.get("kind") == "human"
    if line.get("promptSource") in HUMAN_SOURCES:
        return True
    # old-format lines carry neither field: fall back to text heuristics
    return origin is None and line.get("promptSource") is None


def clean_user_text(text):
    text = SYS_REMINDER.sub("", text).strip()
    if not text:
        return None
    if any(m in text for m in NOISE_MARKERS):
        return None
    if text.startswith(NOISE_PREFIXES):
        return None
    if "\n" not in text and SLASH_CMD.match(text):
        return None  # bare slash command, machinery not diary
    return text


def parse_file(path):
    """One transcript -> {id, title, cwd, start, end, messages, servers} or None."""
    messages, title, sid, cwd = [], None, None, None
    first_ts = last_ts = None
    servers = {}
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            raw = raw.strip()
            if not raw:
                continue
            try:
                line = json.loads(raw)
            except Exception:
                continue
            scan_servers(raw, line.get("timestamp"), servers)
            ltype = line.get("type")
            if ltype == "ai-title":
                title = line.get("aiTitle") or title
                continue
            if ltype == "summary":  # older format
                title = line.get("summary") or title
                continue
            if ltype not in ("user", "assistant"):
                continue
            if line.get("isSidechain") or line.get("isMeta") or line.get("isCompactSummary"):
                continue
            msg = line.get("message") or {}
            ts = line.get("timestamp")
            text = None
            if ltype == "user" and msg.get("role") == "user":
                if not is_human_line(line):
                    continue
                text = clean_user_text(text_of(msg.get("content"), want_images=True))
                role = "m"
            elif ltype == "assistant" and msg.get("role") == "assistant":
                if line.get("isApiErrorMessage"):
                    continue
                text = text_of(msg.get("content")).strip() or None
                role = "c"
            if not text:
                continue
            messages.append({"r": role, "t": text, "ts": ts})
            sid = sid or line.get("sessionId")
            cwd = cwd or line.get("cwd")
            if ts:
                first_ts = first_ts or ts
                last_ts = ts
    if not any(m["r"] == "m" for m in messages):
        return None  # no human words -> not a diary entry
    # merge consecutive same-role lines (one turn is often split across lines)
    merged = []
    for m in messages:
        if merged and merged[-1]["r"] == m["r"]:
            merged[-1]["t"] += "\n\n" + m["t"]
        else:
            merged.append(dict(m))
    if not title:
        first_me = next((m for m in merged if m["r"] == "m"), merged[0])
        title = re.sub(r"\s+", " ", first_me["t"]).strip()[:60]
    srv = sorted(servers.values(), key=lambda s: s.get("ts") or "", reverse=True)
    return {"id": sid or path.stem, "title": title, "cwd": cwd or "",
            "start": first_ts, "end": last_ts, "messages": merged,
            "servers": srv[:MAX_SERVERS]}


def slugify(title, limit=48):
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", title)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:limit].strip() or "chat"


def pretty_project(cwd):
    home = str(Path.home())
    return cwd.replace(home, "~", 1) if cwd.startswith(home) else (cwd or "unknown")


def write_txt(session, project_dir_name, state_entry):
    """Write one session as a pure-text diary file. Returns relative path."""
    date = to_local(session["start"])[:10] if session["start"] else "undated"
    fname = f"{date}_{slugify(session['title'])}_{session['id'][:8]}.txt"
    folder = DIARY / project_dir_name
    folder.mkdir(parents=True, exist_ok=True)
    # if the title changed since last run, remove the old file
    old = state_entry.get("txt")
    if old and old != f"{project_dir_name}/{fname}":
        try:
            (DIARY / old).unlink()
        except OSError:
            pass
    lines = [
        "═" * 62,
        f"  {session['title']}",
        f"  Project : {pretty_project(session['cwd'])}",
        f"  Session : {session['id'][:8]} · {to_local(session['start'])} → {to_local(session['end'])}",
        f"  Resume  : claude --resume {session['id']}",
    ]
    if session.get("servers"):
        lines.append("  Servers : " + " · ".join("http://" + s["a"] for s in session["servers"]))
    lines += ["═" * 62, ""]
    for m in session["messages"]:
        who = "ME" if m["r"] == "m" else "CLAUDE"
        lines.append(f"[{to_local(m.get('ts'))}] {who}")
        lines.append(m["t"])
        lines.append("")
    (folder / fname).write_text("\n".join(lines), encoding="utf-8")
    return f"{project_dir_name}/{fname}"


def main():
    quiet = any(a in ("--quiet", "--hook") for a in sys.argv[1:])
    rebuild = "--rebuild" in sys.argv[1:]  # re-parse everything (after filter changes)
    try:
        state = json.loads(STATE_PATH.read_text())
        if not isinstance(state.get("files"), dict):
            raise ValueError
    except Exception:
        state = {"files": {}}
    files = state["files"]
    # A re-parse re-reads every transcript still on disk, but never drops cached
    # entries: transcripts Claude Code has already pruned exist nowhere else.
    reparse = rebuild or state.get("v") != STATE_VERSION
    state["v"] = STATE_VERSION

    seen, parsed_new = set(), 0
    if PROJECTS.is_dir():
        for path in sorted(PROJECTS.glob("*/*.jsonl")):
            if path.name.startswith("agent-"):
                continue
            rel = str(path.relative_to(PROJECTS))
            seen.add(rel)
            st = path.stat()
            entry = files.get(rel)
            if (entry and not reparse
                    and entry.get("mtime") == st.st_mtime and entry.get("size") == st.st_size):
                continue  # unchanged -> cached
            session = parse_file(path)
            entry = files.setdefault(rel, {})
            entry["mtime"], entry["size"] = st.st_mtime, st.st_size
            entry["session"] = session
            if session:
                entry["txt"] = write_txt(session, path.parent.name.lstrip("-") or "root", entry)
                parsed_new += 1
            entry.pop("gone", None)

    # transcripts pruned by Claude Code stay in the diary forever
    for rel, entry in files.items():
        if rel not in seen:
            entry["gone"] = True

    # collect sessions, dedupe resumed copies (same start + same first words)
    sessions = [e["session"] for e in files.values() if e.get("session")]
    best = {}
    for s in sessions:
        key = (s["start"], s["messages"][0]["t"][:80])
        if key not in best or len(s["messages"]) > len(best[key]["messages"]):
            best[key] = s
    sessions = sorted(best.values(), key=lambda s: s.get("end") or "", reverse=True)

    VIEWER.mkdir(parents=True, exist_ok=True)
    data = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "sessions": [{
            "id": s["id"], "title": s["title"], "proj": pretty_project(s["cwd"]),
            "start": s["start"], "end": s["end"], "messages": s["messages"],
            "servers": s.get("servers") or [],
        } for s in sessions],
    }
    tmp = DATA_JS.with_suffix(".js.tmp")
    tmp.write_text("window.DIARY_DATA = " + json.dumps(data, ensure_ascii=False) + ";",
                   encoding="utf-8")
    os.replace(tmp, DATA_JS)

    tmp_state = STATE_PATH.with_suffix(".json.tmp")
    tmp_state.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp_state, STATE_PATH)

    if not quiet:
        n_msgs = sum(len(s["messages"]) for s in sessions)
        print(f"📖 Claude Diary updated: {len(sessions)} sessions · {n_msgs} messages"
              f" ({parsed_new} re-parsed) → {DIARY}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # never break a hook
        print(f"claude-diary: {e}", file=sys.stderr)
    sys.exit(0)
