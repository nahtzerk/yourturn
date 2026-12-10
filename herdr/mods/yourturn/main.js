// YourTurn: a lead's view of every Claude Code session on this machine.
// Installed by the yourturn plugin; /yourturn-setup-herdr
// overwrites this folder only while this marker line is here.
// Fed by ~/.claude/yourturn/state.json (the plugin's hooks, yourturn.py),
// updated the moment the hook writes (watchFolder). Sessions running in Herdr also use
// Herdr's own agent status (blocked / done = finished while you weren't looking).
//   props.part === "nav" -> the sidebar entry; otherwise the board.
import { View, div, svg } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { readTextFile, watchFolder, home, theme, notify, checking, props, run, agents, spaces, panes, shared, setShared, closeOverlay } from "herdr";
import { openBoard, toggleBoard, boardShown } from "./toggle.js";

const STALE_S = 7200;
const OLD_S = 86400; // idle longer than this hides behind "+N antigas"
const TITLE_MAX = 150; // collapsed card title, in characters
const ORDER = ["needs", "waiting", "working", "idle", "stale"];
const COLS = [
  { key: "needs", title: "Precisa de você", hint: "mais antiga primeiro", tone: "blocked", sts: ["needs"] },
  { key: "waiting", title: "Sua vez", hint: "fila: mais antiga primeiro", tone: "done", sts: ["waiting"] },
  { key: "working", title: "Trabalhando", hint: "atividade mais recente", tone: "working", sts: ["working"] },
  { key: "idle", title: "Ociosas", hint: "abertas sem nada rolando", tone: "dim", sts: ["idle", "stale"] },
];
const PALETTE = ["#7aa2f7", "#9ece6a", "#e0af68", "#bb9af7", "#7dcfff", "#f7768e", "#73daca", "#ff9e64"];
const LABEL = { needs: "Precisa de você", waiting: "Sua vez", working: "Trabalhando", idle: "Ociosa", stale: "Parada", ended: "Encerrada" };

const now = () => Date.now() / 1000;
function ago(t) {
  const d = Math.max(0, Math.floor(now() - t));
  if (d < 60) return `${d}s`;
  if (d < 3600) return `${Math.floor(d / 60)}min`;
  if (d < 86400) return `${Math.floor(d / 3600)}h${String(Math.floor((d % 3600) / 60)).padStart(2, "0")}`;
  return `${Math.floor(d / 86400)}d`;
}
function clock(t) {
  const d = new Date(t * 1000);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}
function projColor(name) {
  let h = 0;
  for (const c of name || "") h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return PALETTE[h % PALETTE.length];
}
const tint = (c, a = "26") => (/^#[0-9a-f]{6}$/i.test(c || "") ? c + a : c);

function herdrAgent(s) {
  return s.terminal ? agents().find((a) => a.address === s.terminal) : undefined;
}
// Effective status: Herdr's "blocked" wins (it saw the prompt before any hook fired).
function statusOf(s) {
  if (s.herdr) {
    const a = herdrAgent(s);
    const st = a ? fromHerdr(a) : s.status;
    return st === "idle" && now() - s.updated > STALE_S ? "stale" : st;
  }
  if (now() - s.updated > STALE_S) return "stale";
  if (herdrAgent(s)?.status === "blocked") return "needs";
  return s.status;
}
const unseen = (s) => herdrAgent(s)?.status === "done";
// What tells sessions of the same project apart: the name other sessions message it by
// (e.g. api-3f), else the Herdr tab / pane name.
function label(s) {
  const a = herdrAgent(s);
  return s.name || a?.tab_name || a?.pane_name || "";
}
const clip = (txt, n) => (txt.length > n ? txt.slice(0, n - 1).trimEnd() + "…" : txt);

// Herdr status -> board column. "idle" = at the prompt and already looked at: recent ones are
// still your turn, long-quiet ones are just open.
function fromHerdr(a) {
  if (a.status === "blocked") return "needs";
  if (a.status === "done") return "waiting";
  if (a.status === "working") return "working";
  const since = a.since ? a.since / 1000 : now();
  return now() - since < 1800 ? "waiting" : "idle";
}

// Every session: the hooks' ones, plus Herdr agents the hooks haven't reported yet
// (opened before the hooks existed) so the whole team is on the board from day one.
function allSessions(state) {
  const hooked = state?.sessions ?? [];
  const known = new Set(hooked.map((s) => s.terminal).filter(Boolean));
  const home_ = home();
  const extra = agents().filter((a) => a.app && !known.has(a.address)).map((a) => {
    const pane = panes().find((p) => p.pane === a.pane);
    const cwd = pane?.cwd || "";
    const since = a.since ? a.since / 1000 : now();
    return {
      id: `herdr:${a.address}`, herdr: true, terminal: a.address, app: a.app,
      proj: cwd.split(/[\\/]/).filter(Boolean).pop() || a.space_name, cwd: cwd.replace(home_, "~"), cwd_full: cwd,
      branch: pane?.branch || "", title: a.pane_name || a.title || a.tab_name || "",
      detail: a.app === "claude-code" ? "" : a.app, prompt: "", summary: {}, summary_at: 0,
      status: fromHerdr(a), since, updated: since,
    };
  });
  return [...hooked, ...extra];
}

function uiState() {
  return { showIdle: true, showFeed: true, filter: null, ...(shared("yourturn.ui") ?? {}) };
}
function setUi(patch) { setShared("yourturn.ui", { ...uiState(), ...patch }); }
function dismissed() { return shared("yourturn.dismissed") ?? {}; }
function dismiss(s) { setShared("yourturn.dismissed", { ...dismissed(), [s.id]: s.updated }); }

// Go to the session. In Herdr -> its terminal. Elsewhere and busy -> copy the command
// (resuming a live session twice forks it). Elsewhere and quiet -> resume in a new tab.
function openSession(s, cx) {
  if (herdrAgent(s)) { run("agent.focus", { terminal: s.terminal }); return; }
  const st = statusOf(s);
  const cmd = `cd ${s.cwd} && claude --resume ${s.id}`;
  if (st === "working" || st === "needs") {
    cx.write_to_clipboard(cmd);
    notify({ title: "Sessão rodando fora do Herdr", body: "Está ativa em outro terminal; copiei o comando para retomar.", level: "info" });
    return;
  }
  run("tab.new", { name: s.proj || "claude", folder: s.cwd_full || undefined, argv: ["claude", "--resume", s.id] });
}

export default class YourTurn extends View {
  init(_props, cx) {
    this.dir = `${home()}/.claude/yourturn`;
    this.state = null;
    this.raw = null;
    this.error = null;
    this.open = new Set(); // expanded cards
    this.sel = null;       // selected card id (keyboard)
    this.order = [];       // card ids in on-screen order, rebuilt every render
    this.h = cx.focus_handle();
    if (checking()) return;
    // Opened as an overlay (⌘⇧S -> mod.open yourturn, any layout): toggle and vanish.
    if (props()?.overlay) {
      this.isKey = true;
      toggleBoard();
      closeOverlay(props().overlay);
      return;
    }
    cx.spawn(async (cx) => { await this.load(cx); });
    cx.spawn(async (cx) => {
      try {
        let w = null;
        for (;;) {
          // No folder yet (no hook has run): the watch fails; poll every 5s and retry it.
          w ??= watchFolder(this.dir).then(() => "changed", () => "failed");
          const got = await Promise.race([w, cx.sleep(5000)]);
          if (got === "failed") { w = null; await cx.sleep(5000); await this.load(cx); continue; }
          if (got !== "changed") continue; // 5s safety tick, watch still armed
          w = null;
          await cx.sleep(150); // one read per burst of writes
          await this.load(cx);
        }
      } catch {}
    });
    cx.spawn(async (cx) => { for (;;) { await cx.sleep(15000); cx.notify(); } }); // clocks
  }

  async load(cx) {
    try {
      const text = await readTextFile(`${this.dir}/state.json`);
      if (text === this.raw) return;
      this.raw = text;
      this.state = text ? JSON.parse(text) : { sessions: [], feed: [] };
      this.error = null;
    } catch (e) {
      this.error = String(e?.message ?? e);
    }
    cx.notify();
  }

  // ---------- pieces ----------
  pill(t, n, label, color) {
    return h_flex().gap(6).items_center().px(9).h(24).rounded(12).bg(tint(color, "1f"))
      .child(div().size(7).rounded(4).bg(color))
      .child(div().text_size(12).font_semibold().text_color(t.foreground).child(String(n)))
      .child(div().text_size(12).text_color(t.muted).child(label));
  }

  toggle(t, id, label, on, fn) {
    return h_flex().id(id).h(26).px(10).gap(6).items_center().rounded(7).cursor_pointer()
      .bg(on ? t.selected : t.background).border_1().border_color(t.border)
      .text_size(12).text_color(on ? t.foreground : t.dim)
      .hover((el) => el.text_color(t.foreground))
      .on_click((_e, cx) => { cx.stop_propagation(); fn(); cx.notify(); })
      .child(div().size(6).rounded(3).bg(on ? t.accent : t.dim))
      .child(label);
  }

  chip(t, id, label, n, color, on, fn) {
    return h_flex().id(id).h(24).px(9).gap(6).items_center().rounded(12).cursor_pointer()
      .bg(on ? tint(color ?? t.accent, "33") : "#00000000").border_1().border_color(on ? (color ?? t.accent) : t.border)
      .text_size(12).text_color(on ? t.foreground : t.muted)
      .hover((el) => el.text_color(t.foreground))
      .on_click((_e, cx) => { cx.stop_propagation(); fn(); cx.notify(); })
      .when(Boolean(color), (el) => el.child(div().size(7).rounded(4).bg(color)))
      .child(label)
      .child(div().text_color(t.dim).child(String(n)));
  }

  waitColor(t, s, st) {
    if (st !== "needs" && st !== "waiting") return t.dim;
    const d = now() - (s.since ?? s.updated);
    return d >= 600 ? t.blocked : d >= 180 ? t.working : t.dim;
  }

  card(s, t) {
    const st = statusOf(s);
    const sm = s.summary || {};
    const open = this.open.has(s.id);
    const statusColor = { needs: t.blocked, waiting: t.done, working: t.working, idle: t.dim, stale: t.dim }[st] ?? t.dim;
    const compact = st === "idle" || st === "stale";
    const since = s.since ?? s.updated;
    const sinceLabel = { needs: "esperando há", waiting: "esperando há", working: "há", idle: "aberta há", stale: "parada há" }[st];
    const fullTitle = sm.objetivo || s.title || "(sem pedido ainda)";
    const title = open ? fullTitle : clip(fullTitle, compact ? 90 : TITLE_MAX);
    const selected = this.sel === s.id;

    const head = h_flex().gap(7).items_center().min_w(0)
      .child(div().flex_none().size(8).rounded(4).bg(projColor(s.proj)))
      .child(div().flex_none().font_semibold().text_size(12.5).text_color(t.foreground).child(s.proj || "?"))
      .when(Boolean(label(s)), (el) => el.child(div().flex_none().px(6).h(17).rounded(5).bg(t.background).flex().items_center()
        .text_size(11).font_medium().text_color(t.muted).child(label(s))))
      .when(Boolean(s.branch), (el) => el.child(div().flex_1().min_w(0).truncate().text_size(11.5).text_color(t.dim).child(`⎇ ${s.branch}`)))
      .when(!s.branch, (el) => el.child(div().flex_1()))
      .when(unseen(s), (el) => el.child(div().flex_none().px(6).h(17).rounded(9).bg(t.done).text_size(10.5).font_semibold()
        .text_color(t.background).flex().items_center().child("novo")))
      .child(div().flex_none().whitespace_nowrap().text_size(11.5).text_color(this.waitColor(t, s, st))
        .child(`${sinceLabel} ${ago(since)}`));

    // "Agora": what this engineer needs from you / is doing.
    let now_ = null;
    if (st === "needs") {
      now_ = h_flex().gap(8).items_start().p(8).rounded(6).bg(tint(t.blocked, "22"))
        .child(div().flex_none().font_semibold().text_size(12).text_color(t.blocked).child("Pede"))
        .child(div().flex_1().min_w(0).text_size(12.5).text_color(t.foreground).child(s.detail || "sua atenção"));
    } else if (st === "waiting") {
      now_ = h_flex().gap(8).items_start().p(8).rounded(6).bg(tint(t.done, "1c"))
        .child(div().flex_none().font_semibold().text_size(12).text_color(t.done).child("Agora"))
        .child(div().flex_1().min_w(0).text_size(12.5).text_color(t.foreground).child(sm.agora || s.detail || "terminou — sua vez"));
    } else if (st === "working") {
      now_ = v_flex().gap(4)
        .child(h_flex().gap(7).items_center().min_w(0)
          .child(div().flex_none().size(6).rounded(3).bg(t.working))
          .child(div().flex_1().min_w(0).truncate().text_size(12).text_color(t.muted).child(s.detail || "pensando…")))
        .when(Boolean(sm.agora), (el) => el.child(div().text_size(12).text_color(t.dim).child(`Último resumo: ${sm.agora}`)));
    }

    const detailRow = (label, value) => h_flex().gap(8).items_start()
      .child(div().flex_none().w(64).text_size(11.5).font_medium().text_color(t.dim).child(label))
      .child(div().flex_1().min_w(0).text_size(12).text_color(t.foreground).child(value));

    const details = v_flex().gap(5).pt(8).border_t(1).border_color(t.border)
      .when(Boolean(sm.feito), (el) => el.child(detailRow("Feito", sm.feito)))
      .when(Boolean(s.prompt), (el) => el.child(detailRow("Seu pedido", `“${s.prompt}”`)))
      .child(detailRow("Pasta", s.cwd || "?"))
      .child(detailRow("Sessão", s.herdr ? `terminal ${s.terminal} · sem resumo ainda (aberta antes dos hooks; aparece no próximo turno)`
        : `${s.id}${s.terminal ? ` · terminal ${s.terminal}` : " · fora do Herdr"}`))
      .when(Boolean(s.summary_at), (el) => el.child(detailRow("Resumo", `gerado há ${ago(s.summary_at)}`)));

    const action = (id, label, fn) => div().id(id).px(7).h(22).flex().items_center().rounded(5).cursor_pointer()
      .text_size(11.5).text_color(t.dim).hover((el) => el.bg(t.hover).text_color(t.foreground))
      .on_click((_e, cx) => { cx.stop_propagation(); fn(cx); cx.notify(); })
      .child(label);

    const primary = div().id(`open-${s.id}`).px(9).h(24).flex().items_center().gap(5).rounded(6).cursor_pointer()
      .bg(tint(statusColor, "2e")).text_size(12).font_medium().text_color(t.foreground)
      .hover((el) => el.bg(tint(statusColor, "55")))
      .on_click((_e, cx) => { cx.stop_propagation(); openSession(s, cx); })
      .child(herdrAgent(s) ? "Ir para a sessão" : "Retomar")
      .child(div().text_size(10.5).text_color(t.dim).child("↵"));
    const actions = h_flex().gap(4).items_center()
      .child(compact ? action(`open-${s.id}`, herdrAgent(s) ? "Ir para a sessão" : "Retomar", (cx) => openSession(s, cx)) : primary)
      .child(action(`more-${s.id}`, open ? "Menos" : "Detalhes", () => { open ? this.open.delete(s.id) : this.open.add(s.id); }))
      .child(div().flex_1())
      .child(action(`hide-${s.id}`, "Dispensar", () => dismiss(s)));

    const body = v_flex().flex_1().min_w(0).gap(compact ? 4 : 7).p(compact ? 9 : 11)
      .child(head)
      .child(div().text_size(compact ? 12.5 : 13.5).font_medium().text_color(compact ? t.muted : t.foreground).child(title))
      .when(Boolean(now_), (el) => el.child(now_))
      .when(open, (el) => el.child(details))
      .child(actions);

    return h_flex().id(`card-${s.id}`).items_stretch().rounded(9).overflow_hidden()
      .bg(t.raised ?? t.background).border_1().border_color(selected ? t.accent : unseen(s) ? t.done : t.border)
      .when(selected, (el) => el.border_2())
      .when(st === "stale", (el) => el.opacity(0.55))
      .cursor_pointer().hover((el) => el.border_color(t.accent))
      .on_click((_e, cx) => { this.sel = s.id; openSession(s, cx); })
      .child(div().flex_none().w(3).bg(statusColor))
      .child(body);
  }

  // grow: how much width the column takes relative to the others; 0 = a slim fixed strip.
  column(t, col, items, grow = 1, extra = null) {
    const color = t[col.tone] ?? t.dim;
    return v_flex().id(`col-${col.key}`).h_full().min_h(0).rounded(11)
      .when(grow > 0, (el) => el.flex_grow(grow).flex_shrink(1).flex_basis(0).min_w(0))
      .when(grow === 0, (el) => el.flex_none().w(170))
      .bg(t.chrome ?? t.background).border_1().border_color(t.border)
      .child(v_flex().flex_none().px(12).pt(10).pb(8).gap(1)
        .child(h_flex().gap(8).items_center()
          .child(div().size(8).rounded(4).bg(color))
          .child(div().font_semibold().text_size(13).text_color(t.foreground).child(col.title))
          .child(div().flex_1())
          .child(div().px(8).h(20).rounded(10).bg(items.length ? tint(color, "2e") : t.background).flex().items_center()
            .text_size(11.5).font_semibold().text_color(items.length ? t.foreground : t.dim).child(String(items.length))))
        .child(div().pl(16).text_size(11).text_color(t.dim).child(col.hint)))
      .child(v_flex().id(`stack-${col.key}`).flex_1().min_h(0).gap(8).px(8).pb(8).overflow_y_scrollbar()
        .children(items.length ? items.map((s) => this.card(s, t))
          : [div().py(18).text_center().text_size(12).text_color(t.dim).child(col.key === "needs" ? "Ninguém travado 🎉" : "—")])
        .when(Boolean(extra), (el) => el.child(extra)));
  }

  feed(t, byId) {
    // Newest first, and a session flipping working <-> sua vez collapses into its latest line
    // with a count. A change to "precisa de você" always keeps its own line.
    const feed = [];
    for (const e of (this.state?.feed ?? []).slice().reverse()) {
      const last = feed[feed.length - 1];
      if (last && last.id === e.id && e.to !== "needs" && last.to !== "needs") { last.n += 1; continue; }
      feed.push({ ...e, n: 1 });
      if (feed.length >= 40) break;
    }
    const color = (st) => ({ needs: t.blocked, waiting: t.done, working: t.working, ended: t.dim }[st] ?? t.dim);
    return v_flex().id("feed").flex_none().w(270).h_full().min_h(0).rounded(11)
      .bg(t.chrome ?? t.background).border_1().border_color(t.border)
      .child(v_flex().flex_none().px(12).pt(10).pb(8).gap(1)
        .child(div().font_semibold().text_size(13).text_color(t.foreground).child("Atividade"))
        .child(div().text_size(11).text_color(t.dim).child("mudanças de estado, mais recente primeiro")))
      .child(v_flex().id("feed-list").flex_1().min_h(0).px(6).pb(8).overflow_y_scrollbar()
        .children(feed.length ? feed.map((e, i) => {
          const s = byId.get(e.id);
          return h_flex().id(`feed-${i}`).gap(8).items_start().px(6).py(6).rounded(6)
            .when(Boolean(s), (el) => el.cursor_pointer().hover((h) => h.bg(t.hover)).on_click((_e, cx) => openSession(s, cx)))
            .child(div().flex_none().w(36).text_size(11).text_color(t.dim).child(clock(e.t)))
            .child(v_flex().flex_1().min_w(0).gap(1)
              .child(h_flex().gap(6).items_center().min_w(0)
                .child(div().flex_none().size(7).rounded(4).bg(projColor(e.proj)))
                .child(div().truncate().text_size(12).font_medium().text_color(s ? t.foreground : t.muted)
                  .child(s && label(s) ? `${e.proj} · ${label(s)}` : e.proj || "?"))
                .child(div().flex_none().text_size(12).text_color(t.dim).child("→"))
                .child(div().flex_none().text_size(12).font_medium().text_color(color(e.to)).child(LABEL[e.to] ?? e.to))
                .when(e.n > 1, (el) => el.child(div().flex_none().text_size(11).text_color(t.dim).child(`· ${e.n} trocas`))))
              .when(Boolean(e.detail) && e.to === "needs", (el) => el.child(div().truncate().text_size(11).text_color(t.muted).child(e.detail))));
        }) : [div().py(18).text_center().text_size(12).text_color(t.dim).child("Nada ainda")]));
  }

  nav(t, rows) {
    const needs = rows.filter((s) => statusOf(s) === "needs").length;
    const waiting = rows.filter((s) => statusOf(s) === "waiting").length;
    const shown = boardShown();
    const badge = (n, color) => div().flex_none().min_w(18).h(18).px(5).rounded(9).bg(color)
      .text_size(11).font_semibold().text_color(t.background).flex().items_center().justify_center().child(String(n));
    return h_flex().size_full().px(8).items_center()
      .child(h_flex().id("sb-nav").h(28).flex_1().min_w(0).items_center().px(9).gap(8).rounded(7)
        .bg(shown ? t.selected : t.background).text_color(shown ? t.foreground : t.muted)
        .hover((el) => el.bg(t.selected).text_color(t.foreground)).cursor_pointer()
        .on_mouse_down("left", (_e, cx) => cx.stop_propagation())
        .on_click(() => openBoard())
        .child(svg("mods/yourturn/kanban.svg").size(15).flex_none())
        .child(div().flex_1().min_w(0).truncate().text_size(12.5).child("Sessões"))
        .when(needs > 0, (el) => el.child(badge(needs, t.blocked)))
        .when(waiting > 0, (el) => el.child(badge(waiting, t.done)))
        .when(needs + waiting === 0 && rows.length > 0, (el) =>
          el.child(div().flex_none().text_size(11).text_color(t.dim).child(String(rows.length)))));
  }

  // ---------- keyboard ----------
  onKey(e, cx) {
    if (e.modifiers?.platform || e.modifiers?.control || e.modifiers?.alt) return;
    const ids = this.order;
    const cur = this.byId?.get(this.sel);
    const move = (d) => {
      if (!ids.length) return;
      const i = ids.indexOf(this.sel);
      this.sel = ids[i < 0 ? 0 : Math.min(ids.length - 1, Math.max(0, i + d))];
    };
    switch (e.key) {
      case "j": case "down": move(1); break;
      case "k": case "up": move(-1); break;
      case "enter": if (cur) openSession(cur, cx); break;
      case "o": if (cur) { this.open.has(cur.id) ? this.open.delete(cur.id) : this.open.add(cur.id); } break;
      case "d": if (cur) { move(1); if (this.sel === cur.id) this.sel = null; dismiss(cur); } break;
      case "n": { // the session waiting on you the longest: needs first, then sua vez
        const next = this.lists?.needs[0] ?? this.lists?.waiting[0];
        if (next) { this.sel = next.id; openSession(next, cx); }
        break;
      }
      case "escape": this.sel = null; break;
      default: return;
    }
    cx.stop_propagation();
    cx.notify();
  }

  // ---------- board ----------
  render(cx) {
    if (this.isKey) return div();
    const t = theme();
    const hidden = dismissed();
    const all = allSessions(this.state).filter((s) => !(hidden[s.id] >= s.updated));
    if (props()?.part === "nav") return this.nav(t, all);

    // Each time the board comes into view (⌘⇧S, sidebar), take the keyboard so the shortcuts
    // work without clicking first. Deferred: focus moves after this frame, not during render.
    const shown = boardShown();
    if (shown && !this.wasShown) cx?.spawn(async () => { this.h.focus(); });
    this.wasShown = shown;

    const ui = uiState();
    const projects = [...new Set(all.map((s) => s.proj))].sort();
    const filter = projects.includes(ui.filter) ? ui.filter : null;
    const rows = filter ? all.filter((s) => s.proj === filter) : all;
    const byId = new Map(all.map((s) => [s.id, s]));
    const of = (sts) => rows.filter((s) => sts.includes(statusOf(s)));
    const bySinceAsc = (a, b) => (a.since ?? a.updated) - (b.since ?? b.updated);
    const byUpdatedDesc = (a, b) => b.updated - a.updated;
    const lists = {
      needs: of(["needs"]).sort(bySinceAsc),
      waiting: of(["waiting"]).sort((a, b) => Number(unseen(b)) - Number(unseen(a)) || bySinceAsc(a, b)),
      working: of(["working"]).sort(byUpdatedDesc),
      idle: of(["idle", "stale"]).sort(byUpdatedDesc),
    };
    // Idle for over a day: out of the column, behind a "+N antigas" line (a nudge to close them).
    const old = lists.idle.filter((s) => now() - s.updated > OLD_S);
    if (!ui.showOld) lists.idle = lists.idle.filter((s) => now() - s.updated <= OLD_S);
    const cols = COLS.filter((c) => c.key !== "idle" || ui.showIdle);
    this.order = cols.flatMap((c) => lists[c.key].map((s) => s.id));
    if (this.sel && !this.order.includes(this.sel)) this.sel = null;
    this.byId = byId;
    this.lists = lists;

    const header = h_flex().flex_none().h(52).px(16).gap(10).items_center().border_b(1).border_color(t.border)
      .child(svg("mods/yourturn/kanban.svg").size(17).text_color(t.foreground))
      .child(div().font_semibold().text_size(15).text_color(t.foreground).child("Sessões"))
      .child(div().w(6))
      .child(this.pill(t, lists.needs.length, "precisam de você", t.blocked))
      .child(this.pill(t, lists.waiting.length, "sua vez", t.done))
      .child(this.pill(t, lists.working.length, "trabalhando", t.working))
      .child(div().flex_1())
      .child(div().text_size(11).text_color(t.dim).child("j/k mover · ↵ abrir · n próxima · d dispensar · o detalhes"))
      .when(Boolean(this.state?.generated), (el) => el.child(div().text_size(11.5).text_color(t.dim).child(`· último evento há ${ago(this.state.generated)}`)))
      .child(this.toggle(t, "tg-idle", "Ociosas", ui.showIdle, () => setUi({ showIdle: !ui.showIdle })))
      .child(this.toggle(t, "tg-feed", "Atividade", ui.showFeed, () => setUi({ showFeed: !ui.showFeed })));

    const filters = h_flex().flex_none().px(16).py(8).gap(6).items_center().flex_wrap()
      .child(this.chip(t, "f-all", "Todos", all.length, null, !filter, () => setUi({ filter: null })))
      .children(projects.map((p, i) => this.chip(t, `f-${i}`, p, all.filter((s) => s.proj === p).length, projColor(p), filter === p,
        () => setUi({ filter: filter === p ? null : p }))));

    // Columns split the width evenly and text wraps inside them. A horizontal scroll container
    // here made text measure unwrapped, so long titles stretched every column past the screen.
    // When each column would get under MIN_COL px, the board breaks into two rows instead.
    const MIN_COL = 260;
    const vw = globalThis.window?.viewport_size?.().width ?? 1600;
    const avail = vw - 300 - (ui.showFeed ? 280 : 0); // ~sidebar + feed
    const twoRows = cols.length > 2 && avail / cols.length < MIN_COL;
    // "Sua vez" is the work queue: double width. An empty column shrinks to a slim strip.
    const grow = (c) => (twoRows ? 1 : !lists[c.key].length && c.key !== "idle" ? 0 : c.key === "waiting" ? 2 : 1);
    const oldLine = old.length ? div().id("old-toggle").py(8).text_center().text_size(11.5).text_color(t.dim).cursor_pointer()
      .hover((el) => el.text_color(t.foreground))
      .on_click((_e, cx) => { cx.stop_propagation(); setUi({ showOld: !ui.showOld }); cx.notify(); })
      .child(ui.showOld ? "esconder as paradas há mais de 1 dia" : `+${old.length} paradas há mais de 1 dia — feche ou dispense`) : null;
    const colViews = cols.map((c) => this.column(t, c, lists[c.key], grow(c), c.key === "idle" ? oldLine : null));
    const row = (id, items) => h_flex().id(id).flex_1().flex_basis(0).min_w(0).min_h(0).gap(10).items_stretch().children(items);
    const half = Math.ceil(colViews.length / 2);
    const grid = twoRows
      ? v_flex().id("sb-cols").flex_1().min_w(0).h_full().gap(10)
          .child(row("sb-row-1", colViews.slice(0, half)))
          .child(row("sb-row-2", colViews.slice(half)))
      : row("sb-cols", colViews).h_full();
    const body = h_flex().flex_1().min_h(0).gap(10).px(12).pb(12).items_stretch()
      .child(grid)
      .when(ui.showFeed, (el) => el.child(this.feed(t, byId)));

    return v_flex().id("sb-root").size_full().bg(t.background).text_color(t.foreground).text_size(13)
      .track_focus(this.h)
      .on_mouse_down("left", () => this.h.focus())
      .on_key_down((e, cx) => this.onKey(e, cx))
      .child(header)
      .when(projects.length > 1, (el) => el.child(filters))
      .when(projects.length <= 1, (el) => el.child(div().h(10)))
      .when(Boolean(this.error), (el) => el.child(div().px(16).pb(8).text_color(t.error ?? t.blocked).child(`Erro lendo state.json: ${this.error}`)))
      .child(body);
  }
}
