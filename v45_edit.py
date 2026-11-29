# v45_edit.py — line selector inside the player episode sheet (播放器选集抽屉里加线路行).
# User 2026-11-29 20:48 (screenshots: player fullscreen, ep 2, WASM soft-decode,
# episode sheet open with 95-episode grid): "把线路也放进播放器里 这样就不用返回
# 详情页选择". 20:49 clarified position: "直接在选集上面加入" — the line row goes
# directly in the episode sheet, right above the episode grid (sheet top), not in
# the bottom bar, no separate entry, nowhere outside the detail page.
# v44 put the line selector on the generic detail page (#lineTabs,
# currentDetail.genLines/genSort, genSetGenLine/genSetGenSort + genReloadDetail
# re-running the detail rule). v45 reuses all of it inside the player sheet:
# - HTML: new #epSheetLines row between .ep-sheet-head and #epSheetGrid.
# - CSS: .ep-sheet-lines layout only; buttons reuse .line-tab/.on (dark theme already).
# - renderLineButtons(): shared renderer for #lineTabs and #epSheetLines, so both
#   rows always render from the same currentDetail.genLines/genSort state.
# - renderEpSheetLines(): sheet row only for multi-line generic details
#   (genLines.length >= 2; single-line / CMS / 红果 / no-line generic -> hidden).
# - renderEpSheet(playingNum): optional episode-number highlight. After a line
#   switch the playing episode is found by num (not index), so it stays
#   highlighted in the new grid; if the new line has no such num, nothing is
#   highlighted (no crash, no phantom highlight). Plain calls keep index highlight.
# - genReloadDetail(): captures the playing episode's num + whether the sheet was
#   open BEFORE the reload mutates episodes; after renderDetail() it refreshes
#   the open sheet in place (line row + grid). The sheet never closes on a line
#   switch and the playing video never restarts (no playEpisode, no loadToken /
#   player.index change). The detail page's #lineTabs is refreshed by the same
#   renderDetail(), so both rows stay in sync.
# Generic, no source/domain branches. Playback/audio (v40/v41), 红果, P3, the v42
# rule library, hiker://page/ resolution, classification, genNormCard and the v44
# detail-page line row itself are untouched.
import hashlib
import json

P = "plugin/video/video_reader.html"
M = "plugin/video/manifest.json"

s = open(P, encoding="utf-8").read()
orig = s

def rep(old, new, count=1):
    global s
    n = s.count(old)
    assert n == count, "anchor found %d times (want %d): %r" % (n, count, old[:120])
    s = s.replace(old, new)

# ---------- 1. HTML: line row between sheet head and episode grid ----------
rep("""        <div class="ep-sheet-head"><span id="epSheetTitle">选集</span><button type="button" class="pill-btn" id="btnEpSheetClose">关闭</button></div>
        <div class="ep-sheet-grid" id="epSheetGrid"></div>""",
"""        <div class="ep-sheet-head"><span id="epSheetTitle">选集</span><button type="button" class="pill-btn" id="btnEpSheetClose">关闭</button></div>
        <div class="ep-sheet-lines hidden" id="epSheetLines" role="group" aria-label="线路"></div>
        <div class="ep-sheet-grid" id="epSheetGrid"></div>""")

# ---------- 2. CSS: sheet line row layout (buttons reuse .line-tab/.on) ----------
rep(".ep-sheet-grid{display:grid;grid-template-columns:repeat(5,1fr);gap:8px}",
    ".ep-sheet-grid{display:grid;grid-template-columns:repeat(5,1fr);gap:8px}\n.ep-sheet-lines{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 10px}")

# ---------- 3. shared line-button renderer (detail #lineTabs + sheet #epSheetLines) ----------
rep("""function renderGenLines() {
  var d = currentDetail;
  var tabs = $("lineTabs");
  tabs.innerHTML = "";
  var lines = (d && d.genLines) || [];
  lines.forEach(function (ln, i) {
    var b = el("button", "line-tab" + (ln.cur ? " on" : ""), ln.name);
    b.type = "button";
    if (!ln.cur && ln.lazyId) {
      b.addEventListener("click", function () { genSetGenLine(i); });
    } else {
      b.disabled = true; /* 当前线不可点（规则给它 hiker://empty）。 */
    }
    tabs.appendChild(b);
  });
  if (d && d.genSort && d.genSort.lazyId) {
    var s = el("button", "line-tab", d.genSort.name);
    s.type = "button";
    s.addEventListener("click", function () { genSetGenSort(); });
    tabs.appendChild(s);
  }
  tabs.classList.remove("hidden");
}""",
"""/* v45：线路/排序按钮渲染（详情页 #lineTabs 与播放器抽屉 #epSheetLines 共用同一
   份 currentDetail.genLines/genSort 状态，所以两边永远一致）。onLine(i)/onSort()
   由调用方给——两处都走同一个 genSetGenLine/genSetGenSort，重跑详情后抽屉随之
   刷新（见 genReloadDetail）。 */
function renderLineButtons(tabs, d, onLine, onSort) {
  tabs.innerHTML = "";
  var lines = (d && d.genLines) || [];
  lines.forEach(function (ln, i) {
    var b = el("button", "line-tab" + (ln.cur ? " on" : ""), ln.name);
    b.type = "button";
    if (!ln.cur && ln.lazyId) {
      b.addEventListener("click", function () { onLine(i); });
    } else {
      b.disabled = true; /* 当前线不可点（规则给它 hiker://empty）。 */
    }
    tabs.appendChild(b);
  });
  if (d && d.genSort && d.genSort.lazyId) {
    var s = el("button", "line-tab", d.genSort.name);
    s.type = "button";
    s.addEventListener("click", function () { onSort(); });
    tabs.appendChild(s);
  }
}
function renderGenLines() {
  var d = currentDetail;
  var tabs = $("lineTabs");
  renderLineButtons(tabs, d, genSetGenLine, genSetGenSort);
  tabs.classList.remove("hidden");
}
/* v45：抽屉顶部的线路行（集数网格正上方）。只有多线路的通用详情才显示——
   单线无可切的线（不占地方），CMS/红果/无线路的通用详情也不显示，行为不变。 */
function renderEpSheetLines() {
  var row = $("epSheetLines");
  var d = player.detail;
  row.innerHTML = "";
  if (!d || !d.generic || !(d.genLines && d.genLines.length >= 2)) {
    row.classList.add("hidden");
    return;
  }
  renderLineButtons(row, d, genSetGenLine, genSetGenSort);
  row.classList.remove("hidden");
}""")

# ---------- 4. renderEpSheet: num-based highlight + refresh the sheet line row ----------
rep("""function renderEpSheet() {
  var E = playerEls();
  E.sheetGrid.innerHTML = "";
  player.detail.episodes.forEach(function (ep, i) {
    var b = el("button", "ep-sheet-btn" + (i === player.index ? " on" : ""), String(ep.num));""",
"""function renderEpSheet(playingNum) {
  var E = playerEls();
  E.sheetGrid.innerHTML = "";
  player.detail.episodes.forEach(function (ep, i) {
    /* v45：playingNum 有值时按集号高亮正在播的那集（切线后用——下标在新线路
       里可能指到另一集或越界）；平时按下标。新线路没有该集号时不高亮任何
       集，下标越界时也不高亮，不崩。 */
    var on = (typeof playingNum === "number") ? (ep.num === playingNum) : (i === player.index);
    var b = el("button", "ep-sheet-btn" + (on ? " on" : ""), String(ep.num));""")
rep("""  $("epSheetTitle").textContent = "选集（" + player.detail.episodes.length + " 集）";
}""",
"""  $("epSheetTitle").textContent = "选集（" + player.detail.episodes.length + " 集）";
  renderEpSheetLines(); /* v45：抽屉顶部线路行随网格一起刷新。 */
}""")

# ---------- 5. genReloadDetail: refresh the open sheet in place after reload ----------
rep("""function genReloadDetail() {
  var d = currentDetail;
  if (!d || !d.generic || !d.genReload) return Promise.reject(new Error("当前详情不能重载"));
  var src = findSource(d.genSrc);
  if (!src || src.kind !== "generic") return Promise.reject(new Error("源找不到了"));
  var st = genStateFor(src);
  var raw = (src.def && src.def.raw) || {};
  var p;""",
"""function genReloadDetail() {
  var d = currentDetail;
  if (!d || !d.generic || !d.genReload) return Promise.reject(new Error("当前详情不能重载"));
  var src = findSource(d.genSrc);
  if (!src || src.kind !== "generic") return Promise.reject(new Error("源找不到了"));
  var st = genStateFor(src);
  var raw = (src.def && src.def.raw) || {};
  /* v45：正在播那集的集号取 playEpisode 时记下的 player.playingNum——不能在
     这里现取 d.episodes[player.index].num：切排序后列表顺序已变，下标指到的
     不再是正在播的那集（倒序表里 index 4 是 18 号，不是 5 号）；新线路比
     下标短时下标还会越界。sheetWasOpen 只在播的正是这个详情时才取
     （player.detail === d），否则抽屉与这次切换无关。 */
  var playingNum = (player.detail === d && typeof player.playingNum === "number") ? player.playingNum : null;
  var sheetWasOpen = (player.detail === d) && !$("epSheet").classList.contains("hidden");
  var p;""")
rep("""    var lx = genExtractGenLines(value);
    d.genLines = lx.lines;
    d.genSort = lx.sort;
    d.episodes = eps;
    renderDetail();
  });
}""",
"""    var lx = genExtractGenLines(value);
    d.genLines = lx.lines;
    d.genSort = lx.sort;
    d.episodes = eps;
    renderDetail();
    /* v45：抽屉开着时就地刷新——线路行与网格都按新状态重渲染，抽屉不关、
       正在播的视频不重起（不调 playEpisode、不动 loadToken/index）。
       详情页的 #lineTabs 由上面 renderDetail() 刷新，两边共用同一份状态。 */
    if (sheetWasOpen && player.detail === d) {
      renderEpSheetLines();
      renderEpSheet(playingNum);
    }
  });
}""")

# ---------- 5b. playEpisode: record the playing episode's number at play time ----------
# (genReloadDetail must NOT re-derive it from the current list: after a sort
# toggle the list order has changed, so the index points at a different episode.)
rep("""  player.detail = detail;
  player.index = index;""",
"""  player.detail = detail;
  player.index = index;
  player.playingNum = detail.episodes[index].num; /* v45：正在播那集的集号——切线/切排序后按集号找高亮；下标在新列表里可能指到另一集或越界。 */""")

# ---------- 5c. renderBottom: guard the top title when index exceeds the new list ----------
rep("""  E.topTitle.textContent = "第 " + player.detail.episodes[player.index].num + " 集";""",
"""  /* v45：切线到更短的线路后 player.index 可能超出新列表长度（播 20 集切到
     18 集线）——下标守卫住，不抛错；播的那集不在新列表里时按下标显示集号。 */
  var curEp = player.detail.episodes[player.index];
  E.topTitle.textContent = "第 " + (curEp ? curEp.num : player.index + 1) + " 集";""")

# ---------- 6. version bump ----------
rep("var PLUGIN_VERSION = 44;", "var PLUGIN_VERSION = 45;")

assert s != orig, "no changes made"
open(P, "w", encoding="utf-8").write(s)

# ---------- 7. manifest ----------
h = hashlib.sha256(open(P, "rb").read()).hexdigest()
man = json.load(open(M, encoding="utf-8"))
man["reader"]["sha256"] = h
man["version"] = 45
json.dump(man, open(M, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
open(M, "a", encoding="utf-8").write("\n")
print("patched OK; sha256:", h)
print("size:", len(s.encode("utf-8")))
