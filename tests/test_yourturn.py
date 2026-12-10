#!/usr/bin/env python3
"""Drives hooks/yourturn.py and scripts/install_herdr.py with mock events in a temp dir.

No Claude, no Herdr, no network: summaries are off (no `claude` on PATH) and notifications
only run on macOS with a status worth notifying, which these events avoid or mute.
"""
import json, os, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, "hooks", "yourturn.py")
INSTALL = os.path.join(ROOT, "scripts", "install_herdr.py")
KEY = "cmd-shift-s" if sys.platform == "darwin" else "ctrl-shift-s"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.board = os.path.join(self.tmp, "board")
        self.env = {"PATH": os.environ.get("TEST_PATH", "/usr/bin:/bin"), "HOME": self.tmp, "YOURTURN_HOME": self.board,
                    "HERDR_APP_HOME": os.path.join(self.tmp, "herdr")}
        os.makedirs(self.board)
        open(os.path.join(self.board, "notify-off"), "w").close()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def hook(self, **ev):
        ev.setdefault("session_id", "s1")
        ev.setdefault("cwd", "/work/my-game")
        r = subprocess.run([sys.executable, HOOK], input=json.dumps(ev), env=self.env,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)

    def state(self):
        return json.load(open(os.path.join(self.board, "state.json"), encoding="utf-8"))

    def session(self, sid="s1"):
        return next((s for s in self.state()["sessions"] if s["id"] == sid), None)


class HookTest(Base):
    def test_non_ascii_prompt_keeps_its_accents(self):
        ev = {"session_id": "s1", "cwd": "/work/x", "hook_event_name": "UserPromptSubmit", "prompt": "Instala\u00e7\u00e3o do GitHub"}
        r = subprocess.run([sys.executable, HOOK], input=json.dumps(ev, ensure_ascii=False).encode("utf-8"),
                           env=self.env, capture_output=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.session()["title"], "Instala\u00e7\u00e3o do GitHub")

    def test_lifecycle(self):
        self.hook(hook_event_name="SessionStart")
        self.assertEqual(self.session()["status"], "idle")
        self.hook(hook_event_name="UserPromptSubmit", prompt="fix the race timer")
        s = self.session()
        self.assertEqual((s["status"], s["title"], s["proj"]), ("working", "fix the race timer", "my-game"))
        self.hook(hook_event_name="PostToolUse", tool_name="Bash",
                  tool_input={"command": "ls", "description": "List files"})
        self.assertIn("List files", self.session()["detail"])
        self.hook(hook_event_name="PermissionRequest", tool_name="Bash", tool_input={"command": "rm x"})
        self.assertEqual(self.session()["status"], "needs")
        self.hook(hook_event_name="Stop")
        self.assertEqual(self.session()["status"], "waiting")
        self.assertTrue(os.path.exists(os.path.join(self.board, "index.html")))
        self.assertTrue(os.path.exists(os.path.join(self.board, "state.js")))
        self.hook(hook_event_name="SessionEnd")
        self.assertIsNone(self.session())
        kinds = [f["to"] for f in self.state()["feed"]]
        self.assertIn("ended", kinds)

    def test_system_prompts_do_not_become_titles(self):
        self.hook(hook_event_name="UserPromptSubmit", prompt="real task")
        self.hook(hook_event_name="UserPromptSubmit", prompt="<task-notification>done</task-notification>")
        self.assertEqual(self.session()["title"], "real task")

    def test_bad_input_never_fails(self):
        r = subprocess.run([sys.executable, HOOK], input="not json", env=self.env,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0)
        self.assertTrue(os.path.exists(os.path.join(self.board, "errors.log")))

    def test_summarizer_child_is_ignored(self):
        env = dict(self.env, YOURTURN_CHILD="1")
        subprocess.run([sys.executable, HOOK], input=json.dumps({"session_id": "kid", "hook_event_name": "SessionStart"}),
                       env=env, capture_output=True, text=True, timeout=30)
        self.assertFalse(os.path.exists(os.path.join(self.board, "sessions", "kid.json")))


class InstallTest(Base):
    def run_install(self, *args):
        r = subprocess.run([sys.executable, INSTALL, *args], env=self.env, capture_output=True, text=True, timeout=30)
        return r.returncode, [json.loads(l) for l in r.stdout.splitlines() if l.startswith("{")]

    def test_mod_install_and_refresh(self):
        self.assertEqual(self.run_install("mod")[0], 0)
        self.assertEqual(self.run_install("mod")[0], 0)  # our own copy: refreshed
        self.assertTrue(os.path.exists(os.path.join(self.env["HERDR_APP_HOME"], "mods", "yourturn", "main.js")))

    def test_mod_never_overwrites_foreign_folder(self):
        d = os.path.join(self.env["HERDR_APP_HOME"], "mods", "yourturn")
        os.makedirs(d)
        open(os.path.join(d, "main.js"), "w").write("// someone else's\n")
        self.assertEqual(self.run_install("mod")[0], 2)
        self.assertEqual(open(os.path.join(d, "main.js")).read(), "// someone else's\n")

    def test_keys_merge_and_refuse_taken_key(self):
        h = self.env["HERDR_APP_HOME"]
        os.makedirs(h)
        json.dump({"global": {"ctrl-shift-t": "tab.new"}}, open(os.path.join(h, "keys.json"), "w"))
        self.assertEqual(self.run_install("keys")[0], 0)
        keys = json.load(open(os.path.join(h, "keys.json")))
        self.assertEqual(keys["global"], {"ctrl-shift-t": "tab.new", KEY: "mod.open:yourturn"})
        json.dump({"global": {KEY: "tab.new"}}, open(os.path.join(h, "keys.json"), "w"))
        self.assertEqual(self.run_install("keys")[0], 2)

    def test_nav_inserted_once_under_sidebar_top(self):
        lay = os.path.join(self.tmp, "l.json")
        json.dump({"id": "root", "type": "row", "children": [
            {"id": "sidebar", "type": "column", "children": [
                {"id": "sidebar-top", "type": "block"}, {"id": "sidebar-lists", "type": "block"}]}]},
            open(lay, "w"))
        self.assertEqual(self.run_install("nav", lay)[0], 0)
        self.assertEqual(self.run_install("nav", lay)[0], 0)
        d = json.load(open(lay))
        ids = [c["id"] for c in d["children"][0]["children"]]
        self.assertEqual(ids, ["sidebar-top", "sessions-nav", "sidebar-lists"])
        self.assertIn("sessions_nav", d["options"])

    def test_nav_refuses_shipped_layout(self):
        h = self.env["HERDR_APP_HOME"]
        os.makedirs(os.path.join(h, "layouts"))
        json.dump({"layout:main": {"json": "x"}}, open(os.path.join(h, "installed.json"), "w"))
        lay = os.path.join(h, "layouts", "main.json")
        json.dump({"id": "root", "children": [{"id": "sidebar", "children": []}]}, open(lay, "w"))
        self.assertEqual(self.run_install("nav", lay)[0], 2)

    def test_mod_creates_data_folder(self):
        shutil.rmtree(self.board)
        self.run_install("mod")
        self.assertTrue(os.path.isdir(self.board))

    def test_nav_refuses_layout_without_sidebar(self):
        lay = os.path.join(self.tmp, "l.json")
        json.dump({"id": "root", "type": "row", "children": []}, open(lay, "w"))
        self.assertEqual(self.run_install("nav", lay)[0], 2)

    def test_auto_skips_when_herdr_absent(self):
        self.assertEqual(self.run_install("auto")[0], 0)
        self.assertFalse(os.path.exists(os.path.join(self.env["HERDR_APP_HOME"], "mods")))

    def test_auto_installs_mod_and_key_then_is_quiet(self):
        h = self.env["HERDR_APP_HOME"]
        os.makedirs(h)
        code, lines = self.run_install("auto")
        self.assertEqual(code, 0)
        self.assertEqual(lines[-1], {"action": "auto", "ask_nav": True})  # asks about the sidebar once
        self.assertTrue(os.path.exists(os.path.join(h, "mods", "yourturn", "main.js")))
        self.assertEqual(json.load(open(os.path.join(h, "keys.json")))["global"][KEY], "mod.open:yourturn")
        self.assertEqual(self.run_install("auto"), (0, []))  # nothing left to do

    def test_auto_refreshes_stale_mod_and_never_touches_layouts(self):
        h = self.env["HERDR_APP_HOME"]
        os.makedirs(h)
        self.run_install("auto")
        main = os.path.join(h, "mods", "yourturn", "main.js")
        open(main, "a").write("// stale\n")
        self.run_install("auto")
        self.assertNotIn("// stale", open(main, encoding="utf-8").read())
        self.assertFalse(os.path.exists(os.path.join(h, "layouts")))

    def test_auto_opt_out(self):
        os.makedirs(self.env["HERDR_APP_HOME"])
        open(os.path.join(self.board, "herdr-auto-off"), "w").close()
        self.run_install("auto")
        self.assertFalse(os.path.exists(os.path.join(self.env["HERDR_APP_HOME"], "mods")))


if __name__ == "__main__":
    unittest.main()
