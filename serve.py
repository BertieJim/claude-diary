#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Claude Diary — tiny local server for the H5 viewer. No dependencies.

Serves viewer/ plus a favourites API.

  serve.py --ensure     start the server if not already running, print the diary URL
  serve.py --daemon N   (internal) run the server on port N
  DIARY_BIND=0.0.0.0 serve.py --daemon N   (remote mode, listen on all interfaces)
"""

import http.client
import json
import os
import socket
import subprocess
import sys
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import favourite  # noqa: E402

PORTS = [8489, 8490, 8491]
PY = "/usr/bin/python3"
PROJECTS = Path.home() / ".claude" / "projects"
BIND_ADDR = os.environ.get("DIARY_BIND", "127.0.0.1")  # remote deploy sets to 0.0.0.0

# tool calls that mean Claude has stopped and is waiting for the human
INPUT_TOOLS = {"AskUserQuestion", "ExitPlanMode"}
CURRENT_WINDOW = 3600   # a session is "current" if its transcript moved in the last hour
WORKING_STALE = 600     # a mid-flight session older than this was probably abandoned


def _last_event(path):
    """Read the tail of a transcript, return (session id, last user/assistant line)."""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 65536))
            tail = f.read().decode("utf-8", "replace")
    except OSError:
        return path.stem, None
    sid, last = path.stem, None
    for raw in tail.splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            line = json.loads(raw)
        except Exception:
            continue  # the first tail line may be cut mid-record
        if line.get("type") not in ("user", "assistant"):
            continue
        if line.get("isSidechain") or line.get("isMeta") or line.get("isCompactSummary"):
            continue
        sid = line.get("sessionId") or sid
        last = line
    return sid, last


def session_status():
    """{session id: 'done' | 'input' | 'working'} for recently-active transcripts."""
    out = {}
    if not PROJECTS.is_dir():
        return out
    now = time.time()
    for path in PROJECTS.glob("*/*.jsonl"):
        if path.name.startswith("agent-"):
            continue
        try:
            age = now - path.stat().st_mtime
        except OSError:
            continue
        if age > CURRENT_WINDOW:
            continue
        sid, last = _last_event(path)
        if not last:
            continue
        status = "working"  # a user line (prompt or tool result) means Claude is on it
        if last.get("type") == "assistant":
            content = (last.get("message") or {}).get("content")
            blocks = content if isinstance(content, list) else []
            tools = {b.get("name") for b in blocks
                     if isinstance(b, dict) and b.get("type") == "tool_use"}
            if tools & INPUT_TOOLS:
                status = "input"
            elif not tools:
                status = "done"  # turn ended on plain text: task finished
        if status == "working" and age > WORKING_STALE:
            continue
        out[sid] = status
    return out


class DiaryHandler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(BASE / "viewer"), **kw)

    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/ping":
            return self._json({"app": "claude-diary"})
        if self.path == "/api/favs":
            return self._json(favourite.load())
        if self.path == "/api/status":
            return self._json(session_status())
        super().do_GET()

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 500_000:
                return self._json({"ok": False, "err": "too big"}, 413)
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return self._json({"ok": False, "err": "bad json"}, 400)
        if self.path == "/api/fav":
            favourite.add(body.get("text", ""), session=body.get("session"),
                          title=body.get("title"), origin=body.get("origin") or "viewer",
                          proj=body.get("proj"))
            return self._json({"ok": True, "favs": favourite.load()})
        if self.path == "/api/unfav":
            favourite.remove(str(body.get("id") or ""))
            return self._json({"ok": True, "favs": favourite.load()})
        self._json({"ok": False, "err": "unknown"}, 404)


def ping(port):
    """Direct localhost probe — deliberately avoids urllib so a system-wide
    HTTP proxy (Clash, Surge, …) can never swallow the request."""
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=0.5)
        conn.request("GET", "/api/ping")
        ok = json.loads(conn.getresponse().read()).get("app") == "claude-diary"
        conn.close()
        return ok
    except Exception:
        return False


def port_free(port, addr="127.0.0.1"):
    with socket.socket() as s:
        try:
            s.bind((addr, port))
            return True
        except OSError:
            return False


def ensure():
    for p in PORTS:
        if ping(p):
            return f"http://127.0.0.1:{p}/"
    for p in PORTS:
        if port_free(p, BIND_ADDR):
            subprocess.Popen([PY, str(BASE / "serve.py"), "--daemon", str(p)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
            for _ in range(80):  # system python can cold-start slowly the first time
                time.sleep(0.1)
                if ping(p):
                    return f"http://127.0.0.1:{p}/"
            break
    return (BASE / "viewer" / "index.html").as_uri()  # fallback: plain file:// page


if __name__ == "__main__":
    if "--daemon" in sys.argv:
        port = int(sys.argv[sys.argv.index("--daemon") + 1])
        ThreadingHTTPServer((BIND_ADDR, port), DiaryHandler).serve_forever()
    else:
        print(ensure())
