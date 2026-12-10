<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="art/logo.svg">
    <img alt="yourturn" src="art/logo-light.svg" width="340">
  </picture>
</p>

<p align="center"><b>English</b> · <a href="README.pt-BR.md">Português</a></p>

<p align="center">A Claude Code plugin for people who run several sessions at once: one board that shows which session needs you, which one is waiting on your turn, and what each one is about.</p>

---

When you run five Claude Code sessions in parallel, the work stops being the code and becomes
going from terminal to terminal to find out who is stuck on a permission prompt, who finished
ten minutes ago and who is still working. yourturn records every session through hooks and puts
them all on one Kanban board, with a three-line summary of each, so you go straight to the one
that needs you.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="art/board-dark.png">
    <img alt="The board: needs you, your turn, working, idle" src="art/board-light.png" width="900">
  </picture>
</p>

<p align="center"><sub>Demo data. The board in the browser; inside Herdr it is a tab with the same columns.</sub></p>

## What it does

- **Every session on one board**, in four columns: 🔴 needs you (permission prompt or a
  question), 🟡 your turn (finished a turn), 🟢 working, ⚪ idle. Each card shows the project,
  branch, how long it has been in that state, the tool it is running, and a summary:
  *goal / done / now*, written in the language you chat in.
- **Names that tell sessions apart:** each card carries the name other sessions use to message
  it (`api-3f`), or the Herdr tab name.
- **macOS notifications** when a session needs you, or finishes a turn that took over a minute.
  With `terminal-notifier` (`brew install terminal-notifier`) a click jumps to that terminal in
  Herdr.
- **Inside [Herdr](https://github.com/herdrdev/herdr)**: the board as a tab, opened from the
  sidebar or with ⌘⇧S (Ctrl+Shift+S elsewhere). Clicking a card focuses that agent's terminal,
  or reopens a closed session with `claude --resume`.
- **Keyboard** (Herdr): `j`/`k` move, `↵` opens, `n` opens the session that has waited longest,
  `d` dismisses, `o` shows details.
- **Quiet by design:** the "your turn" column is the work queue and gets double width; empty
  columns shrink; repeated flips of the same session collapse into one feed line; sessions idle
  for over a day hide behind a "+N" line.
- **Without Herdr**: `~/.claude/yourturn/index.html` works in any browser.

## Getting started

In Claude Code:

```
/plugin marketplace add nahtzerk/yourturn
/plugin install yourturn@yourturn
```

The hooks start recording on the next session. If Herdr is installed, the first session also
sets it up on its own: it installs the mod, keeps it in step with the plugin on every update, and
binds the shortcut when the key is free. It never edits a layout by itself: the first session asks whether to add a "Sessions" entry
to the sidebar of your layout, and to do it later ask Claude **"set up yourturn in Herdr"** (`/yourturn:yourturn-setup-herdr`).
Turn the automatic part off with `touch ~/.claude/yourturn/herdr-auto-off`.

Requirements: Python 3 (standard library only). Herdr and `terminal-notifier` are optional.

## Cost and privacy

- After each turn, a background `claude -p --model haiku` call reads the last ~14k characters
  of that session's transcript and writes the three-line summary. That counts against your
  Claude usage (one small Haiku call per turn that grew the transcript by 1.5 KB or more).
  Turn it off with `touch ~/.claude/yourturn/summaries-off` or `YOURTURN_SUMMARIES=off`.
- Everything stays on your machine, in `~/.claude/yourturn/` (`sessions/*.json`,
  `feed.json`, `state.json`, `index.html`). Nothing is sent anywhere except that summary call.
- Notifications off: `touch ~/.claude/yourturn/notify-off`.
- Another folder: set `YOURTURN_HOME`.

## Layout

| Path | What |
|---|---|
| `hooks/` | `hooks.json` wires SessionStart, UserPromptSubmit, PostToolUse, PermissionRequest, Notification, Stop, SessionEnd and PreCompact to `yourturn.py`. It never blocks a session: any error exits 0 and goes to `errors.log`. |
| `herdr/mods/yourturn/` | The Herdr mod. Reads `state.json` with `watchFolder`, merges in Herdr's own agent status, and drives `agent.focus`, `tab.new`, `tab.select`, `space.select`, `pane.focus`. |
| `scripts/install_herdr.py` | Installs the mod (`mod`), the shortcut (`keys`), both on their own if Herdr is present (`auto`, run by SessionStart) and the sidebar entry (`nav <layout>`). Refuses to overwrite anything it didn't install. |
| `skills/yourturn-setup-herdr/` | The skill that walks through the Herdr setup. |
| `tests/` | `python3 -m unittest discover -s tests`: mock hook events and installer runs in a temp folder. |

## Limits

- Built and used on macOS. Linux and Windows are untested: the hooks and installer are plain
  Python with OS-neutral paths, and notifications are skipped off macOS.
- The sidebar entry lives in a personal copy of your Herdr layout, which doesn't follow Herdr's
  updates to the original. The shortcut works in every layout.

## License

[Apache 2.0](LICENSE).
