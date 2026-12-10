#!/usr/bin/env python3
"""Install the yourturn Herdr mod into a person's Herdr home.

  install_herdr.py mod                 copy herdr/mods/yourturn (refresh only our own copy)
  install_herdr.py keys                merge cmd-shift-s into keys.json (asks nothing: the skill asks first)
  install_herdr.py nav <layout-file>   add the "Sessions" sidebar entry + its option to a personal layout
  install_herdr.py auto                mod + shortcut, only if Herdr is installed (run by the SessionStart hook)

Herdr home: $HERDR_APP_HOME or ~/.config/herdr-app. Prints one JSON line per action.
Exit 2 = refused (name clash, key taken, layout shape unknown); nothing is written then.
"""
import filecmp, json, os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "herdr", "mods", "yourturn")
HOME = os.environ.get("HERDR_APP_HOME") or os.path.expanduser("~/.config/herdr-app")
MARKER = "Installed by the yourturn plugin"
KEY = "cmd-shift-s" if sys.platform == "darwin" else "ctrl-shift-s"
ACTION = "mod.open:yourturn"
DATA = os.environ.get("YOURTURN_HOME") or os.path.expanduser("~/.claude/yourturn")
NAV_ID = "sessions-nav"
NAV = {"id": NAV_ID, "type": "block", "size": {"px": 34},
       "content": {"mod": "yourturn", "props": {"part": "nav"}}}
OPTION = {"kind": "switch", "label": "Sessions in the sidebar",
          "description": "Shows the Claude Code sessions board in the sidebar (⌘⇧S opens it in any layout).",
          "default": True, "set": {"off": {NAV_ID: {"hidden": True}}}}


def out(**kw):
    print(json.dumps(kw, ensure_ascii=False))


def install_mod():
    dst = os.path.join(HOME, "mods", "yourturn")
    main = os.path.join(dst, "main.js")
    if os.path.exists(dst):
        ours = os.path.exists(main) and MARKER in open(main, encoding="utf-8").read(600)
        if not ours:
            out(action="mod", ok=False, reason=f"{dst} exists and is not ours; not overwriting")
            return 2
        shutil.rmtree(dst)
    shutil.copytree(SRC, dst)
    os.makedirs(DATA, exist_ok=True)  # the mod watches it; hooks may not have run yet
    out(action="mod", ok=True, path=dst)
    return 0


def merge_keys():
    path = os.path.join(HOME, "keys.json")
    keys = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    glob = keys.setdefault("global", {})
    have = glob.get(KEY)
    if have == ACTION:
        out(action="keys", ok=True, changed=False)
        return 0
    if have:
        out(action="keys", ok=False, reason=f"{KEY} already does {have!r}; not replacing")
        return 2
    glob[KEY] = ACTION
    backup = None
    if os.path.exists(path):
        backup = path + ".bak-yourturn"
        shutil.copy(path, backup)
    json.dump(keys, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    out(action="keys", ok=True, changed=True, backup=backup)
    return 0


def find(node, nid):
    if isinstance(node, dict):
        if node.get("id") == nid:
            return node
        for c in node.get("children") or []:
            hit = find(c, nid)
            if hit:
                return hit
    return None


def shipped(layout_file):
    """Herdr's own layouts sit in layouts/ too; installed.json lists them as layout:<name>."""
    name = os.path.splitext(os.path.basename(layout_file))[0]
    try:
        return f"layout:{name}" in json.load(open(os.path.join(HOME, "installed.json"), encoding="utf-8"))
    except Exception:
        return False


def add_nav(layout_file):
    if shipped(layout_file):
        out(action="nav", ok=False, reason="shipped layout (read-only): clone it with layout.clone first")
        return 2
    d = json.load(open(layout_file, encoding="utf-8"))
    sidebar = find(d, "sidebar")
    kids = (sidebar or {}).get("children")
    if not isinstance(kids, list):
        out(action="nav", ok=False, reason="no 'sidebar' node with children in this layout")
        return 2
    ids = [k.get("id") if isinstance(k, dict) else k for k in kids]
    if NAV_ID in ids or find(d, NAV_ID):
        out(action="nav", ok=True, changed=False)
        return 0
    # Under the top block (space switcher / logo), above the lists; else first.
    at = ids.index("sidebar-top") + 1 if "sidebar-top" in ids else 0
    kids.insert(at, NAV)
    opts = d.setdefault("options", {})
    d["options"] = {"sessions_nav": OPTION, **{k: v for k, v in opts.items() if k != "sessions_nav"}}
    shutil.copy(layout_file, layout_file + ".bak-yourturn")
    json.dump(d, open(layout_file, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    out(action="nav", ok=True, changed=True, layout=layout_file, position=at)
    return 0


def herdr_present():
    return os.path.isdir(HOME) or bool(shutil.which("herdr-app"))


def mod_current():
    dst = os.path.join(HOME, "mods", "yourturn")
    if not os.path.isdir(dst):
        return False
    cmp = filecmp.dircmp(SRC, dst)
    return not (cmp.left_only or cmp.right_only or cmp.diff_files or cmp.funny_files)


def auto():
    """Default setup: mod (kept in step with the plugin) and shortcut. Never touches layouts.

    Quiet and idempotent; prints ask_nav once so the hook can have Claude offer the sidebar entry
    (delete `herdr-nav-asked` in the board folder to be asked again). A refusal (foreign mod folder, key already taken) is not retried
    until the plugin changes; `herdr-auto-off` in the board folder turns this off.
    """
    if os.path.exists(os.path.join(DATA, "herdr-auto-off")) or not herdr_present():
        return 0
    stamp = os.path.join(DATA, "herdr-auto.json")
    done = False
    try:
        want = {"src": sorted(os.listdir(SRC)), "mtime": max(os.path.getmtime(os.path.join(SRC, f)) for f in os.listdir(SRC))}
        done = json.load(open(stamp, encoding="utf-8")) == want and mod_current()
    except Exception:
        pass
    if not done:
        if not mod_current() and install_mod() != 0:
            return 2
        merge_keys()  # exit 2 (key taken) is reported once and left alone
        os.makedirs(DATA, exist_ok=True)
        json.dump(want, open(stamp, "w", encoding="utf-8"))
    # The sidebar entry edits a layout, so it is never automatic: say once that it is worth asking.
    asked = os.path.join(DATA, "herdr-nav-asked")
    if not os.path.exists(asked):
        open(asked, "w").close()
        out(action="auto", ask_nav=True)
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "mod":
        sys.exit(install_mod())
    if cmd == "keys":
        sys.exit(merge_keys())
    if cmd == "auto":
        sys.exit(auto())
    if cmd == "nav" and len(sys.argv) == 3:
        sys.exit(add_nav(sys.argv[2]))
    print(__doc__)
    sys.exit(1)
