---
name: yourturn-setup-herdr
description: Installs or refreshes the yourturn Kanban panel inside the Herdr desktop app — copies the Herdr mod, optionally binds ⌘⇧S (Ctrl+Shift+S off macOS) to open it from any layout, and optionally adds a "Sessions" entry to the sidebar of a personal layout. Use when the user asks to set up, install, update or fix yourturn / painel de sessões in Herdr, wants the ⌘⇧S shortcut, or says the "Sessions" item is missing from the Herdr sidebar.
---

# Set up yourturn in Herdr

The plugin's hooks already record every Claude Code session in
`~/.claude/yourturn/` (`index.html` there works in any browser). This skill
puts the same board inside Herdr. When Herdr is installed, the SessionStart hook already
installs the mod and binds the shortcut by itself (`install_herdr.py auto`, off with
`herdr-auto-off` in the board folder), so use this skill to check or repair that, to refresh
after a refusal, and for the sidebar entry. All writes go through `scripts/install_herdr.py`; don't
hand-edit the files it touches.

Herdr home is `$HERDR_APP_HOME` or `~/.config/herdr-app`. `herdr-app` must be on PATH
(`herdr-app --version`); if it isn't, Herdr isn't installed — stop and say so. The commands
below say `python3`; on Windows use `python` (or `py`).

```
Progress:
- [ ] 1. Tell the person what the mod does (disclosure below)
- [ ] 2. Install the mod
- [ ] 3. Ask: shortcut (⌘⇧S / Ctrl+Shift+S)?
- [ ] 4. Ask: "Sessions" in the sidebar?
- [ ] 5. Verify
```

**1. Disclosure** (Herdr asks for it before adding a mod): it reads files outside its own
folder (`~/.claude/yourturn/state.json`) and runs Herdr commands
(`agent.focus`, `tab.new` with `claude --resume <id>`, `tab.select`, `space.select`). No network.

**2. Mod**

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/install_herdr.py" mod
```

Rerun it after a plugin update to refresh the mod. Exit 2 means `mods/yourturn`
exists and was not installed by this plugin: show the reason and ask before moving that
folder aside (`mv` to `yourturn.old`), then rerun.

**3. Shortcut (opt-in).** Ask before running. Herdr treats any edit to `keys.json` as
"this file is yours" and stops giving it new default shortcuts on upgrade — tell the person
that in the question.

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/install_herdr.py" keys
```

It binds `cmd-shift-s` on macOS, `ctrl-shift-s` elsewhere. Exit 2 = that key already does
something else. Report it; offer another free key by editing
the `global` section by hand only if they pick one.

**4. Sidebar entry (opt-in).** The SessionStart hook asks for this once, right after the
automatic setup. Shipped layouts (`main`, `terminals`, …) are read-only, so the
entry goes in a personal copy:

- Current layout: `herdr-app status` → `layout`.
- Herdr's own layouts also have a file in `layouts/`, so the file existing proves nothing:
  a layout is shipped when `installed.json` has a `layout:<name>` key. The script refuses those.
- Shipped → clone it: `herdr-app do layout.clone '{"name":"<layout>","as":"<layout>-sessoes"}'`
  (this also switches to the copy), then patch `layouts/<layout>-sessoes.json`.
  Personal → patch its own file.

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/install_herdr.py" nav "<layout file>"
```

It inserts a 34px block under `sidebar-top` and a **"Sessions in the sidebar"** switch in
Settings → Look. Exit 2 = shipped layout (clone first) or no `sidebar` node (skip the
entry and point them to the shortcut). A clone does not follow later Herdr updates to the original; say so, and that
`ctrl-shift-l` cycles layouts (the usual reason the entry "disappears").

**5. Verify**

```bash
herdr-app check ~/.config/herdr-app/mods/yourturn
herdr-app do layout.switch '{"name":"<patched layout>"}'   # only if step 4 ran
herdr-app status                                           # no errors listed
```

If the board is empty, no session has fired a hook since the plugin was installed: start
or continue any Claude Code session and it shows up.
