#!/usr/bin/env python3
"""Claude Code yourturn: hooks write per-session state, then render index.html."""
import html, json, os, shlex, shutil, subprocess, sys, time

# State lives outside the plugin dir, which plugin updates replace.
BASE = os.environ.get("YOURTURN_HOME") or os.path.expanduser("~/.claude/yourturn")
SESS = os.path.join(BASE, "sessions")
STALE_S = 2 * 3600       # sem evento ha 2h -> "parada?"
PRUNE_S = 24 * 3600      # sem evento ha 24h -> some da lista


def short(s, n):
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def tool_desc(name, inp):
    inp = inp or {}
    if name == "Bash":
        return "Bash: " + short(inp.get("description") or inp.get("command"), 90)
    for k in ("file_path", "path", "pattern", "url", "query", "description", "prompt"):
        if inp.get(k):
            v = str(inp[k])
            if k in ("file_path", "path"):
                v = os.path.basename(v.rstrip("/")) or v
            return f"{name}: {short(v, 90)}"
    return name


def branch(cwd):
    try:
        r = subprocess.run(["git", "-C", cwd, "rev-parse", "--abbrev-ref", "HEAD"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=2)
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


SUMMARY_PROMPT = """You summarize a Claude Code session for a dashboard.
Below is the latest part of the conversation between the user and the assistant (tool calls abridged).
Write the three values in the language the user writes in. Keep the labels in English.
Answer EXACTLY in this format, 3 lines, each at most 140 characters, no markdown:
Goal: <what the user wants in this session>
Done: <what is already finished, most important first>
Now: <where it stands: what it is doing, or what it needs from the user>
"""
# Labels in the summary -> stored keys (kept from the first version, so old summaries still show).
SUMMARY_KEYS = {"goal": "objetivo", "done": "feito", "now": "agora",
                "objetivo": "objetivo", "feito": "feito", "agora": "agora"}


def digest(transcript, limit=14000):
    """Condense the transcript tail: user prompts, assistant text, tool calls."""
    parts, first = [], None
    try:
        lines = open(transcript, encoding="utf-8").read().splitlines()
    except Exception:
        return ""
    for ln in lines:
        try:
            d = json.loads(ln)
        except Exception:
            continue
        msg = d.get("message") or {}
        role, content = msg.get("role"), msg.get("content")
        if d.get("type") not in ("user", "assistant") or d.get("isMeta"):
            continue
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        for c in content or []:
            t = c.get("type")
            if t == "text" and c.get("text", "").strip():
                txt = c["text"].strip()
                if role == "user" and txt.startswith("<"):
                    continue  # system reminders / command wrappers
                line = ("USUÁRIO: " if role == "user" else "ASSISTENTE: ") + short(txt, 700)
                if role == "user" and first is None:
                    first = line
                parts.append(line)
            elif t == "tool_use":
                parts.append("  [ferramenta] " + tool_desc(c.get("name"), c.get("input")))
    body = "\n".join(parts)
    if len(body) > limit:
        body = "…\n" + body[-limit:]
        if first:
            body = "PRIMEIRO PEDIDO: " + first + "\n" + body
    return body


def summarize(sid, transcript):
    path = os.path.join(SESS, sid + ".json")
    lock = path + ".summarizing"
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
    except FileExistsError:
        if time.time() - os.path.getmtime(lock) < 180:
            return
    try:
        text = digest(transcript)
        if not text:
            return
        env = dict(os.environ, YOURTURN_CHILD="1")
        for attempt in range(2):  # one retry: claude -p fails transiently (e.g. mid self-update)
            r = subprocess.run(
                ["claude", "-p", "--model", "haiku", "--no-session-persistence", "--tools", "",
                 "--settings", '{"disableAllHooks": true}'],
                input=SUMMARY_PROMPT + "\n---\n" + text, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=120, env=env, cwd=BASE)
            out = r.stdout.strip()
            if r.returncode == 0 and out:
                break
            time.sleep(8)
        if r.returncode != 0 or not out:
            raise RuntimeError(f"claude -p rc={r.returncode} {r.stderr[:200]!r}")
        summ = {}
        for ln in out.splitlines():
            k, _, v = ln.partition(":")
            k = SUMMARY_KEYS.get(k.strip().lower())
            if k and v.strip():
                summ[k] = short(v.strip(), 200)
        if not summ:
            summ = {"agora": short(out, 300)}
        try:
            st = json.load(open(path))
        except Exception:
            return  # session ended meanwhile
        st["summary"] = summ
        st["summary_at"] = time.time()
        st["summary_size"] = os.path.getsize(transcript)
        tmp = path + ".stmp"
        json.dump(st, open(tmp, "w"))
        os.replace(tmp, path)
        render()
    finally:
        try:
            os.remove(lock)
        except FileNotFoundError:
            pass


def maybe_summarize(st, transcript):
    """Spawn a detached summarizer if the transcript grew enough since last summary."""
    if os.path.exists(NO_SUMMARY) or os.environ.get("YOURTURN_SUMMARIES") == "off":
        return
    if not transcript or not os.path.exists(transcript) or not shutil.which("claude"):
        return
    size = os.path.getsize(transcript)
    if size - st.get("summary_size", 0) < 1500:
        return
    subprocess.Popen([sys.executable, os.path.abspath(__file__), "--summarize", st["id"], transcript],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


FEED = os.path.join(BASE, "feed.json")
FEED_MAX = 60


def feed_add(st, prev, now):
    """Append a status change to the shared activity feed (last FEED_MAX entries)."""
    if prev is None and st.get("status") == "idle":
        return  # a session merely opening is noise
    try:
        feed = json.load(open(FEED))
    except Exception:
        feed = []
    cwd = st.get("cwd", "")
    feed.append({"t": now, "id": st.get("id"), "proj": os.path.basename(cwd.rstrip("/")) or cwd,
                 "from": prev, "to": st.get("status"), "detail": short(st.get("detail", ""), 120)})
    feed = feed[-FEED_MAX:]
    tmp = FEED + f".{os.getpid()}.tmp"
    json.dump(feed, open(tmp, "w"), ensure_ascii=False)
    os.replace(tmp, FEED)


HERDR_BUNDLE = "dev.herdr.app"
HERDR_APP = shutil.which("herdr-app") or os.path.expanduser("~/.local/bin/herdr-app")
MIN_TURN_S = 60          # "Sua vez" only notifies after a turn at least this long
MUTE = os.path.join(BASE, "notify-off")  # touch this file to silence notifications
NO_SUMMARY = os.path.join(BASE, "summaries-off")  # touch this file to stop the Haiku summaries


def frontmost():
    try:
        r = subprocess.run(["lsappinfo", "info", "-only", "bundleid", subprocess.run(
            ["lsappinfo", "front"], capture_output=True, text=True, timeout=2).stdout.strip()],
            capture_output=True, text=True, timeout=2)
        m = r.stdout.split('bundleID="')
        return m[1].split('"')[0] if len(m) > 1 else ""
    except Exception:
        return ""


def last_reply(transcript, limit=200000):
    """The assistant's last text message: what it just told the user."""
    try:
        with open(transcript, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - limit))
            lines = f.read().decode("utf-8", "ignore").splitlines()
    except Exception:
        return ""
    for ln in reversed(lines):
        try:
            d = json.loads(ln)
        except Exception:
            continue
        if d.get("type") != "assistant":
            continue
        texts = [c.get("text", "") for c in (d.get("message") or {}).get("content") or []
                 if isinstance(c, dict) and c.get("type") == "text" and c.get("text", "").strip()]
        if texts:
            return texts[-1]
    return ""


def maybe_notify(st, prev, ev):
    status = st.get("status")
    if sys.platform != "darwin" or os.path.exists(MUTE) or status not in ("needs", "waiting"):
        return
    if status == "waiting":
        if ev.get("hook_event_name") != "Stop":
            return
        if time.time() - st.get("turn_start", time.time()) < MIN_TURN_S:
            return
    in_herdr = bool(st.get("terminal"))
    front = frontmost()
    if in_herdr and front == HERDR_BUNDLE:
        return  # Herdr shows its own toast while you're looking at it
    cwd = st.get("cwd", "")
    proj = os.path.basename(cwd.rstrip("/")) or cwd or "claude"
    goal = (st.get("summary") or {}).get("objetivo") or st.get("title") or ""
    if status == "needs":
        title = f"🔴 {proj} needs you"
        msg = st.get("detail") or "asking for your attention"
    else:
        title = f"🟡 {proj} — your turn"
        msg = short(last_reply(ev.get("transcript_path", "")) or st.get("detail", ""), 220)
    subtitle = short(goal, 90)
    tn = shutil.which("terminal-notifier") or next(
        (x for x in ("/opt/homebrew/bin/terminal-notifier", "/usr/local/bin/terminal-notifier") if os.path.exists(x)), None)
    if tn:
        cmd = [tn, "-title", title, "-message", msg or " ", "-group", f"sb-{st['id']}"]
        if subtitle:
            cmd += ["-subtitle", subtitle]
        if in_herdr:
            focus = json.dumps({"terminal": st["terminal"]})
            log = shlex.quote(os.path.join(BASE, "clicks.log"))
            cmd += ["-execute", f"echo \"$(date) click {st['terminal']}\" >> {log}; "
                    f"{shlex.quote(HERDR_APP)} do agent.focus {shlex.quote(focus)} >> {log} 2>&1; open -b {HERDR_BUNDLE}"]
        else:
            cmd += ["-sound", "Glass"]  # Herdr plays its own sound for its agents
    else:
        esc = lambda x: (x or "").replace("\\", "\\\\").replace('"', '\\"')
        script = f'display notification "{esc(msg)}" with title "{esc(title)}"'
        if subtitle:
            script += f' subtitle "{esc(subtitle)}"'
        if not in_herdr:
            script += ' sound name "Glass"'
        cmd = ["osascript", "-e", script]
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def update(ev):
    sid = ev.get("session_id")
    if not sid:
        return
    path = os.path.join(SESS, sid + ".json")
    name = ev.get("hook_event_name", "")
    if name == "SessionEnd":
        try:
            old_st = json.load(open(path))
            prev_status = old_st.get("status")
            old_st["status"] = "ended"
            old_st["detail"] = "session ended"
            feed_add(old_st, prev_status, time.time())
        except Exception:
            pass
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        return
    try:
        st = json.load(open(path))
    except Exception:
        st = {"id": sid, "started": time.time()}
    now = time.time()
    prev = st.get("status")
    cwd = ev.get("cwd") or st.get("cwd") or ""
    st["cwd"] = cwd
    if os.environ.get("HC_TERMINAL_ID"):  # running inside a Herdr / herdr-core terminal
        st["terminal"] = os.environ["HC_TERMINAL_ID"]
    if name in ("SessionStart", "UserPromptSubmit") or "branch" not in st:
        st["branch"] = branch(cwd) if cwd else ""
    if name == "SessionStart":
        herdr_auto()
        st.update(status="idle", detail=f"session started ({ev.get('source', '')})")
    elif name == "UserPromptSubmit":
        p = ev.get("prompt", "").strip()
        if p.startswith("<"):  # task notifications / system wrappers, not the user
            st.update(status="working", detail="handling a background task notification")
        else:
            if not st.get("title") or str(st.get("title", "")).startswith("<"):
                st["title"] = short(p, 80)
            st.update(status="working", prompt=short(p, 240), detail="thinking…", turn_start=time.time())
    elif name == "PostToolUse":
        st.update(status="working", detail=tool_desc(ev.get("tool_name"), ev.get("tool_input")))
    elif name in ("PermissionRequest",):
        st.update(status="needs", detail="asking permission: " + tool_desc(ev.get("tool_name"), ev.get("tool_input")))
    elif name == "Notification":
        msg = ev.get("message", "")
        if ev.get("notification_type") == "idle_prompt" or "waiting for your input" in msg:
            st.update(status="waiting", detail="waiting for you")
        else:
            st.update(status="needs", detail=short(msg, 120))
    elif name == "Stop":
        st.update(status="waiting", detail="finished — your turn")
    st["updated"] = now
    if st.get("status") != prev:
        st["since"] = now
        feed_add(st, prev, now)
        try:
            maybe_notify(st, prev, ev)
        except Exception as ex:
            open(os.path.join(BASE, "errors.log"), "a").write(f"{time.ctime()} notify {ex!r}\n")
    elif name == "PostToolUse" or name == "UserPromptSubmit":
        st["last_tool_at"] = now
    tmp = path + ".tmp"
    json.dump(st, open(tmp, "w"))
    os.replace(tmp, path)
    if name in ("Stop", "PreCompact"):
        maybe_summarize(st, ev.get("transcript_path"))


NAV_ASK = ("yourturn has just set up its Herdr panel (mod and shortcut). Early in this session, in the "
           "person's language, ask once whether they also want a \"Sessions\" tab in the sidebar of their "
           "Herdr layout. It edits a personal copy of the layout (shipped ones are cloned), so wait for a "
           "yes. If yes, follow step 4 of the yourturn:yourturn-setup-herdr skill; if no, do nothing more.")


def herdr_auto():
    """Install/refresh the Herdr mod and shortcut when Herdr is present; fails open."""
    try:
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "install_herdr.py")
        r = subprocess.run([sys.executable, script, "auto"], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, timeout=4)
        if '"ask_nav": true' in r.stdout:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": NAV_ASK}}))
    except Exception as ex:
        open(os.path.join(BASE, "errors.log"), "a").write(f"{time.ctime()} herdr_auto {ex!r}\n")


ORDER = ["needs", "waiting", "working", "idle", "stale"]


def peer_names():
    """sessionId -> the name other sessions use to message it (e.g. api-3f), from Claude Code's
    ~/.claude/sessions/<pid>.json. Best effort: an empty map if the folder or format changes."""
    names = {}
    d = os.path.expanduser("~/.claude/sessions")
    try:
        for f in os.listdir(d):
            if f.endswith(".json"):
                try:
                    j = json.load(open(os.path.join(d, f)))
                    if j.get("sessionId") and j.get("name"):
                        names[j["sessionId"]] = j["name"]
                except Exception:
                    pass
    except Exception:
        pass
    return names


def render():
    """Write state.js (data, changes on every event) and index.html (static shell)."""
    now = time.time()
    rows = []
    for f in os.listdir(SESS):
        if not f.endswith(".json"):
            continue
        p = os.path.join(SESS, f)
        try:
            st = json.load(open(p))
        except Exception:
            continue
        if now - st.get("updated", 0) > PRUNE_S:
            os.remove(p)
            continue
        rows.append(st)
    home = os.path.expanduser("~")
    names = peer_names()
    data = []
    for st in rows:
        cwd = st.get("cwd", "")
        data.append({
            "id": st.get("id", ""), "name": names.get(st.get("id", ""), ""), "status": st.get("status", "idle"),
            "proj": os.path.basename(cwd.rstrip("/")) or cwd, "cwd": cwd.replace(home, "~", 1),
            "cwd_full": cwd, "terminal": st.get("terminal", ""),
            "branch": st.get("branch", ""), "title": st.get("title") or "",
            "detail": st.get("detail", ""), "prompt": st.get("prompt", ""),
            "summary": st.get("summary") or {}, "summary_at": st.get("summary_at", 0),
            "updated": st.get("updated", now), "since": st.get("since", st.get("updated", now)),
            "started": st.get("started", now),
        })
    try:
        feed = json.load(open(FEED))[-FEED_MAX:]
    except Exception:
        feed = []
    payload = json.dumps({"generated": now, "sessions": data, "feed": feed}, ensure_ascii=False)
    jout = os.path.join(BASE, "state.json")  # read by the Herdr mod (mods/yourturn)
    jtmp = jout + f".{os.getpid()}.tmp"
    open(jtmp, "w", encoding="utf-8").write(payload)
    os.replace(jtmp, jout)
    out = os.path.join(BASE, "state.js")
    tmp = out + f".{os.getpid()}.tmp"
    open(tmp, "w", encoding="utf-8").write(f"window.__board && window.__board({payload});\n")
    os.replace(tmp, out)
    page = os.path.join(BASE, "index.html")
    if not os.path.exists(page) or "__board" not in open(page, encoding="utf-8").read() or \
            os.path.getmtime(page) < os.path.getmtime(__file__):
        tmp = page + f".{os.getpid()}.tmp"
        open(tmp, "w", encoding="utf-8").write(PAGE)
        os.replace(tmp, page)


PAGE = r"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sessions</title>
<style>
:root{--bg:#f6f5f2;--card:#fff;--fg:#1d1d1b;--mut:#6b6a66;--bd:#e4e2dc;--colbg:#eceae4;
--needs:#d64545;--waiting:#d9a21b;--working:#2f9e5b;--idle:#9a9893;--stale:#55534f}
@media (prefers-color-scheme:dark){:root{--bg:#141413;--card:#1e1e1c;--fg:#ecebe7;--mut:#9b9a95;--bd:#2e2d2a;--colbg:#191918}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.45 -apple-system,BlinkMacSystemFont,"Inter",sans-serif;padding:24px 16px}
main{max-width:1600px;margin:0 auto}
h1{font-size:20px;margin:0 0 4px}
.sum{color:var(--mut);margin-bottom:20px;display:flex;gap:10px;align-items:center}
.live{width:8px;height:8px;border-radius:50%;background:var(--working);display:inline-block}
.live.off{background:var(--needs)}
.board{display:grid;grid-template-columns:repeat(4,minmax(260px,1fr));gap:14px;align-items:start;overflow-x:auto;padding-bottom:8px}
.col{background:var(--colbg);border:1px solid var(--bd);border-radius:12px;padding:10px;min-width:0}
.col h3{margin:2px 4px 10px;font-size:13px;display:flex;justify-content:space-between;align-items:center}
.col .n{background:var(--bd);color:var(--fg);border-radius:999px;padding:0 8px;font-size:12px}
.col.needs{border-top:3px solid var(--needs)}.col.waiting{border-top:3px solid var(--waiting)}
.col.working{border-top:3px solid var(--working)}.col.idle{border-top:3px solid var(--idle)}
.stack{display:flex;flex-direction:column;gap:10px}
.card{background:var(--card);border:1px solid var(--bd);border-left:4px solid var(--idle);border-radius:10px;padding:12px 14px;min-width:0;box-shadow:0 1px 2px rgba(0,0,0,.05);transition:box-shadow .4s}
.card.needs{border-left-color:var(--needs)}.card.waiting{border-left-color:var(--waiting)}
.card.working{border-left-color:var(--working)}.card.stale{border-left-color:var(--stale);opacity:.6}
.card.fresh{box-shadow:0 0 0 2px var(--working)}
header{display:flex;justify-content:space-between;align-items:baseline;gap:8px;font-size:12px;color:var(--mut)}
header .ago{white-space:nowrap}
h2{font-size:15px;margin:0 0 4px;color:var(--fg);overflow-wrap:anywhere}
.br{font-size:12px;font-weight:500;color:var(--mut);margin-left:6px}
.title{font-weight:500;overflow-wrap:anywhere}
.detail{color:var(--mut);margin-top:6px;overflow-wrap:anywhere}
.prompt{margin-top:8px;padding:8px 10px;border-radius:6px;background:var(--bg);font-size:13px;overflow-wrap:anywhere}
.sum-box{margin:10px 0 0;display:grid;grid-template-columns:auto 1fr;gap:3px 10px;font-size:13px}
.sum-box dt{color:var(--mut);font-weight:600}.sum-box dd{margin:0;overflow-wrap:anywhere}
.sum-age{font-size:11px;color:var(--mut);margin-top:4px}
footer{display:flex;justify-content:space-between;gap:8px;margin-top:10px;font-size:11px;color:var(--mut)}
footer code{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.empty{color:var(--mut);text-align:center;padding:12px 0}
@media (max-width:700px){.board{grid-template-columns:1fr}}
</style></head><body><main>
<h1>Claude Code sessions</h1>
<div class="sum"><span id="live" class="live" title="connected to state.js"></span><span id="sum">loading…</span></div>
<div class="board" id="board"></div>
</main>
<script>
const STALE_S = 7200, POLL_MS = 1500;
const COLS = [["needs","🔴 Needs you",["needs"]],["waiting","🟡 Your turn",["waiting"]],
              ["working","🟢 Working",["working"]],["idle","⚪ Idle",["idle","stale"]]];
const ORDER = ["needs","waiting","working","idle","stale"];
let state = null, lastGen = 0, lastSeen = Date.now(), prevUpdated = {};
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
function ago(t){ const d = Math.max(0, Math.floor(Date.now()/1000 - t));
  return d < 60 ? d+"s" : d < 3600 ? Math.floor(d/60)+"m" : Math.floor(d/3600)+"h"+String(Math.floor(d%3600/60)).padStart(2,"0"); }
function status(s){ return (Date.now()/1000 - s.updated > STALE_S) ? "stale" : s.status; }
function card(s){
  const st = status(s), sm = s.summary || {};
  const items = [["objetivo","Goal"],["feito","Done"],["agora","Now"]].filter(([k]) => sm[k])
    .map(([k,l]) => `<dt>${l}</dt><dd>${esc(sm[k])}</dd>`).join("");
  const fresh = prevUpdated[s.id] && prevUpdated[s.id] !== s.updated ? " fresh" : "";
  return `<article class="card ${st}${fresh}" data-id="${esc(s.id)}">
  <header><h2>${esc(s.proj)}${s.branch ? ` <span class="br">⎇ ${esc(s.branch)}</span>` : ""}</h2>
  <span class="ago" data-t="${s.updated}">${ago(s.updated)} ago</span></header>
  <div class="title">${esc(s.title || sm.objetivo || "(no request yet)")}</div>
  <div class="detail">${esc(s.detail)}</div>
  ${items ? `<dl class="sum-box">${items}</dl><div class="sum-age">summary from <span data-t="${s.summary_at}">${ago(s.summary_at)}</span> ago</div>` : ""}
  ${s.prompt ? `<div class="prompt">“${esc(s.prompt)}”</div>` : ""}
  <footer><code>${esc(s.cwd)}</code><code title="claude --resume ${esc(s.id)}">${esc(s.id.slice(0,8))}</code></footer>
</article>`; }
function draw(){
  if (!state) return;
  const rows = state.sessions.slice().sort((a,b) => ORDER.indexOf(status(a)) - ORDER.indexOf(status(b)) || b.updated - a.updated);
  document.getElementById("board").innerHTML = COLS.map(([key,title,sts]) => {
    const items = rows.filter(s => sts.includes(status(s)));
    return `<section class="col ${key}"><h3>${title}<span class="n">${items.length}</span></h3>
      <div class="stack">${items.map(card).join("") || '<div class="empty">—</div>'}</div></section>`; }).join("");
  const n = k => rows.filter(s => status(s) === k).length;
  const attention = n("needs") + n("waiting");
  document.title = (n("needs") ? "🔴 " : "") + (attention ? `(${attention}) ` : "") + "Sessions";
  prevUpdated = Object.fromEntries(rows.map(s => [s.id, s.updated]));
  setTimeout(() => document.querySelectorAll(".card.fresh").forEach(c => c.classList.remove("fresh")), 1200);
  tick(); }
function tick(){
  document.querySelectorAll("[data-t]").forEach(el => { el.textContent = ago(+el.dataset.t) + (el.classList.contains("ago") ? " ago" : ""); });
  if (!state) return;
  const g = Math.floor(Date.now()/1000 - state.generated);
  const k = state.sessions.length;
  document.getElementById("sum").textContent = (k ? `${k} ${k>1?"sessions":"session"}` : "no open sessions") + ` · last event ${ago(state.generated)} ago`;
  document.getElementById("live").classList.toggle("off", Date.now() - lastSeen > 10000); }
window.__board = data => { lastSeen = Date.now();
  if (data.generated !== lastGen) { lastGen = data.generated; state = data; draw(); } };
function poll(){
  if (document.hidden) return;
  const old = document.getElementById("state-js"); if (old) old.remove();
  const sc = document.createElement("script"); sc.id = "state-js"; sc.src = "state.js?t=" + Date.now();
  document.head.appendChild(sc); }
document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
poll(); setInterval(poll, POLL_MS); setInterval(tick, 1000);
</script></body></html>
"""


if __name__ == "__main__":
    if os.environ.get("YOURTURN_CHILD"):
        sys.exit(0)  # the summarizer's own claude -p must not show up on the board
    if len(sys.argv) == 4 and sys.argv[1] == "--summarize":
        try:
            summarize(sys.argv[2], sys.argv[3])
        except Exception as ex:
            open(os.path.join(BASE, "errors.log"), "a").write(f"{time.ctime()} summarize {ex!r}\n")
        sys.exit(0)
    try:
        os.makedirs(SESS, exist_ok=True)
        raw = sys.stdin.buffer.read().decode("utf-8", "replace") if not sys.stdin.isatty() else ""  # not the Windows locale codepage
        if raw.strip():
            update(json.loads(raw))
        render()
    except Exception as ex:  # nunca atrapalhar a sessao
        try:
            open(os.path.join(BASE, "errors.log"), "a").write(f"{time.ctime()} {ex!r}\n")
        except Exception:
            pass
    sys.exit(0)
