# 📖 Claude Diary

Saves every conversation with Claude Code as a personal diary — **zero tokens, zero AI**.
It mechanically parses the transcript files Claude Code already writes to
`~/.claude/projects/`, keeps only what **you typed** and what **Claude said to you**
(no thinking chains, no tool calls, no tool results, no system noise), and stores it forever
— even after Claude Code auto-deletes old transcripts (default: 30 days).

## 🖥 Local servers

Sessions that brought up a local server remember the address. Any `127.0.0.1:8088`,
`localhost:5173` or LAN address seen in the session — including in terminal output that
never reaches the diary text — becomes a **clickable pill in the chat header**, a `🖥 :8088`
tag on the session card, and a `Servers :` line in the `.txt` file. Search finds them too,
so typing `8088` pulls up the chat that ran it.

## Install on another Mac

1. Copy this whole folder over (AirDrop / USB / iCloud) — anywhere you like.
2. In Terminal: `bash <that-folder>/install.sh`
3. Done. It builds the app, installs the auto-save hook, and rescues that Mac's existing history.

Copying the folder brings your diary history with it, and the two machines' diaries
**merge** — old sessions are kept, the new Mac's chats get added alongside.
`install.sh` is idempotent: re-run it any time (e.g. after moving the folder).

## How to use

- **Double-click `Claude Diary.app`** → refreshes the diary, starts the mini local server,
  and opens the H5 viewer in your browser.
- The diary also updates **automatically after every Claude reply** (a background `Stop` hook
  in `~/.claude/settings.json` runs the extractor silently).

## ⭐ Favourites

- **While chatting with Claude**, type `/ccdiary <the text>` — it is saved instantly with
  **zero tokens**: a `UserPromptSubmit` hook catches it and blocks the prompt before it ever
  reaches the model. You just see "⭐ Saved".
- **In the viewer**, hover any bubble and tap **☆** to favourite it (tap ⭐ to remove).
- **See them all** with the "⭐ Favourites" button in the sidebar — searchable, with a chip
  that jumps back to the source chat.
- **Filter by project folder** — chips at the top of the ⭐ view (each in its folder's
  colour). Favourites remember which project they came from; older ones without a folder
  appear under "⌨️ unfiled".
- Favourites live in `favourites.json`, mirrored to pure-text `favourites.txt`, and travel
  with the folder between machines.

## What's inside

| Path | What it is |
|---|---|
| `Claude Diary.app` | Click me! Refresh + serve + open the viewer |
| `diary/<project>/<date>_<title>_<id>.txt` | Pure-text diary files, one per session |
| `favourites.txt` / `favourites.json` | Your ⭐ favourites (pure text + data) |
| `viewer/index.html` | The H5 viewer (cute UI, search, filters, light/dark, ⭐) |
| `viewer/data.js`, `viewer/favs.js` | Viewer data, regenerated automatically |
| `extract.py` | The extractor (pure Python stdlib, no dependencies) |
| `favourite.py` | Favourites engine + the /ccdiary zero-token hook |
| `serve.py` | Mini local server (127.0.0.1 only) so the ☆ button can save |
| `state.json` | Cache — lets sessions survive transcript pruning; don't edit |

## Commands

```bash
python3 extract.py            # refresh manually, prints a summary
python3 extract.py --quiet    # silent (what the hook runs)
python3 extract.py --rebuild  # full re-parse (after changing filters)
                              # keeps sessions whose transcripts are already pruned
```

## Viewer tips

- `/` focuses search · `Esc` clears · search looks inside every message
- Filter by project (dropdown) or time (All / Today / 7 days / 30 days)
- Every project folder gets its own colour — the stripe and project tag on a chat card
  share the folder's hue, so chats from the same folder look alike at a glance
- Chats active in the last hour show a **live badge**: ✅ done · ✋ needs input · ⏳ working
  (updates every 15 s; needs the mini server, i.e. opened via `Claude Diary.app`)
- Hover a bubble → 📋 copies that message
- 🌙/☀️ toggles the theme (remembered)
- Want your own colors? Edit the `:root { … }` palette at the top of `viewer/index.html`

## 🌏 Remote viewer

The diary is mirrored to `https://studyhuyu.com/diary/` (basic-auth; credentials in
`huyu_share/DEPLOYMENT.md`). A launchd agent (`com.claude-diary.sync`, log:
`~/Library/Logs/claude-diary-sync.log`) pushes it **hourly** via `deploy.sh --sync-only`;
run `bash deploy.sh` for a full deploy (also reinstalls the server unit). Sync is
one-way Mac → server, so ⭐ favourites starred in the remote viewer don't survive
the next sync.

## Moved this folder?

Just re-run `bash install.sh` — it rebuilds the app and points the hook at the new location.
