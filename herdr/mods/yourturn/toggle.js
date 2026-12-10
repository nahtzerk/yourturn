// Open / toggle the yourturn. Shared by the board (sidebar entry) and the
// ⌘⇧S overlay (mod.open yourturn), which works in any layout.
import { run, spaces, panes, shared, setShared } from "herdr";

export function boardPane() { return panes().find((p) => p.mod === "yourturn"); }

// Show a tab by space id + tab id. Selecting by position is the path verified to switch.
export function showTab(spaceId, tabId) {
  const space = spaces().find((sp) => sp.id === spaceId);
  const tab = space?.tabs.find((tb) => tb.id === tabId);
  if (!space || !tab) return false;
  if (!space.active) run("space.select", { id: space.id });
  run("tab.select", { index: tab.index });
  return true;
}

export function boardShown() {
  const pane = boardPane();
  const space = spaces().find((sp) => sp.active);
  return Boolean(pane && space?.tabs.some((tb) => tb.id === pane.tab && tb.active));
}

export function openBoard() {
  const cur = spaces().find((sp) => sp.active);
  const curTab = cur?.tabs.find((tb) => tb.active);
  if (cur && curTab) setShared("yourturn.back", { space: cur.id, tab: curTab.id });
  const pane = boardPane();
  if (!pane) { run("tab.new", { name: "Sessions", mod: "yourturn" }); return; }
  const space = spaces().find((sp) => sp.tabs.some((tb) => tb.id === pane.tab));
  if (space) showTab(space.id, pane.tab);
  // Give the board pane the keyboard, so its shortcuts (j/k, ↵, n…) work without a click.
  run("pane.focus", { pane: pane.pane });
}

// Open the board; pressed again while it shows, go back to where you were.
export function toggleBoard() {
  if (boardShown()) {
    const back = shared("yourturn.back");
    if (back && showTab(back.space, back.tab)) return;
  }
  openBoard();
}
