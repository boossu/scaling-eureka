# v44_edit.py — generic detail line selector (通用详情页线路选择器).
# Root cause: rule detail pages return scroll_button line controls
# ("线路" label, "线路N [M集]" per line, 正序/倒序 toggle), but genOpenPage /
# genOpenCard only kept genIsEpisodeItem() items and renderDetail() hid #lineTabs
# for non-CMS / non-红果 details, so generic details showed no lines at all.
# Fix (generic, no source/domain branches): extract scroll_button line controls
# from the detail result before filtering episodes, store them on currentDetail,
# render them with the existing #lineTabs + .line-tab/.on styles (single line
# also shown); tapping a non-current line runs its [LAZY:n] (putMyVar +
# refreshPage side effect) then re-runs the detail rule with the new var;
# the same currentDetail object is kept so maybeAutoPlayFirst does not
# re-trigger auto-play of episode 1.
import hashlib
import json
import re

P = "plugin/video/video_reader.html"
M = "plugin/video/manifest.json"

s = open(P, encoding="utf-8").read()
orig = s

def rep(old, new, count=1):
    global s
    n = s.count(old)
    assert n == count, "anchor found %d times (want %d): %r" % (n, count, old[:120])
    s = s.replace(old, new)

# ---------- 1. helper block before genOpenPage ----------
HELPERS = r'''/* v44：通用详情的线路选择器。规则 detail 返回里常带 scroll_button：
   “线路”标签（只作标题，不可点）、每条线一个“线路N [M集]”（当前线
   url 是 hiker://empty、蓝底 #00B7FF；非当前线 url 是 [LAZY:n]，跑它
   即 putMyVar('iys_line_<vid>', ...) + refreshPage()）、正序/倒序切换钮
   （同样 [LAZY:n]，putMyVar('iys_order_<vid>', ...) + refreshPage()）。
   旧版 genOpenPage/genOpenCard 只留 genIsEpisodeItem() 的项，线路按钮
   全被滤掉，renderDetail() 又把 #lineTabs 藏掉——详情页看不到线路。
   这里在滤集数之前把 scroll_button 抽出来存进 currentDetail，用现成
   的 #lineTabs + .line-tab/.on 渲染；单条线也显示（至少让用户看到
   “线路1 [N集]”存在）。匹配只认标题形状（线路N [M集] / 正序 / 倒序），
   不写源名/域名分支。 */
function genExtractGenLines(value) {
  var lines = [], sort = null;
  if (!Array.isArray(value)) return { lines: lines, sort: sort };
  for (var j = 0; j < value.length; j++) {
    var o = value[j];
    if (!o || typeof o !== "object" || o.col_type !== "scroll_button") continue;
    var t = genStripHtml(typeof o.title === "string" ? o.title : "");
    if (!t) continue;
    var m = t.match(/^线路\s*(\d+)\s*\[\s*(\d+)\s*集\]$/);
    if (m) {
      var url = typeof o.url === "string" ? o.url : "";
      var mk = genMarkerOf(url);
      var cur = !mk; /* 无 [LAZY:n] 标记即当前线（规则给它 hiker://empty）；有标记即可点。 */
      lines.push({ name: t, cur: cur, lazyId: (mk && mk.kind === "LAZY") ? mk.id : null });
      continue;
    }
    if (t === "正序" || t === "倒序") {
      var mk2 = genMarkerOf(typeof o.url === "string" ? o.url : "");
      if (mk2 && mk2.kind === "LAZY") sort = { name: t, lazyId: mk2.id };
      continue;
    }
    /* “线路”标签与其他 scroll_button：只作展示/未知控件，不进线路行。 */
  }
  return { lines: lines, sort: sort };
}
function renderGenLines() {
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
}
/* v44：跑一条线路/排序 lazy（只为副作用：putMyVar 写线/序 + refreshPage）。
   lazy 返回 'hiker://empty' 之类非播址字符串是正常的；返回空也不拦——
   putMyVar 的写回在 genRunLazy 判空之前已落进 st.vars。 */
function genRunLineLazy(st, cap) {
  return genRunLazy(st, cap, "").catch(function (e) {
    var msg = e instanceof Error ? e.message : String(e);
    if (/没有算出播址/.test(msg)) return "";
    throw e;
  });
}
function genSetGenLine(i) {
  var d = currentDetail;
  if (!d || !d.generic) return;
  var ln = (d.genLines || [])[i];
  if (!ln || ln.cur || !ln.lazyId) return;
  var src = findSource(d.genSrc);
  if (!src || src.kind !== "generic") { showToast("源找不到了"); return; }
  var st = genStateFor(src);
  var cap = (st.captured || {})["LAZY:" + ln.lazyId];
  if (!cap || !cap.src) { showToast("该线路的切换找不到了，请重新打开详情再点"); return; }
  $("detailMeta").textContent = "正在切换线路…";
  genRunLineLazy(st, cap).then(function () {
    /* 规则的 lazy 调了 refreshPage()（HikerSandbox.lastRefresh()）；详情页
       的“重载当前页”就是重跑详情规则——genRunLazy 已把 putMyVar 的值写回
       st.vars，重跑时 getMyVar 读到新线/新序，集数随之换。 */
    return genReloadDetail();
  }).catch(function (e) {
    showToast("切换线路失败：" + (e instanceof Error ? e.message : String(e)));
    renderDetail();
  });
}
function genSetGenSort() {
  var d = currentDetail;
  if (!d || !d.generic || !d.genSort || !d.genSort.lazyId) return;
  var src = findSource(d.genSrc);
  if (!src || src.kind !== "generic") { showToast("源找不到了"); return; }
  var st = genStateFor(src);
  var cap = (st.captured || {})["LAZY:" + d.genSort.lazyId];
  if (!cap || !cap.src) { showToast("排序切换找不到了，请重新打开详情再点"); return; }
  $("detailMeta").textContent = "正在切换排序…";
  genRunLineLazy(st, cap).then(function () {
    return genReloadDetail();
  }).catch(function (e) {
    showToast("切换排序失败：" + (e instanceof Error ? e.message : String(e)));
    renderDetail();
  });
}
/* v44：重跑当前通用详情（切线/切排序后刷新集数）。只改同一个
   currentDetail 对象的 episodes/genLines/genSort，不建新对象——
   maybeAutoPlayFirst 靠对象身份去重，切线不重触发自动播第 1 集。
   用户已离开详情页时不碰界面。 */
function genReloadDetail() {
  var d = currentDetail;
  if (!d || !d.generic || !d.genReload) return Promise.reject(new Error("当前详情不能重载"));
  var src = findSource(d.genSrc);
  if (!src || src.kind !== "generic") return Promise.reject(new Error("源找不到了"));
  var st = genStateFor(src);
  var raw = (src.def && src.def.raw) || {};
  var p;
  if (d.genReload.kind === "page") {
    var pg = genPageOf(raw, d.genReload.pageName);
    if (pg.err) return Promise.reject(new Error(pg.err));
    p = genRunJs(st, pg.code, { url: d.genRef, page: 1, key: "", params: genParamsOf(d.genRef) });
  } else if (d.genReload.kind === "js") {
    p = genRunJs(st, d.genReload.code, { url: d.genRef, page: 1, key: "" });
  } else {
    var cap = (st.captured || {})[d.genReload.capKey];
    if (!cap || !cap.src) return Promise.reject(new Error("rule() 取数找不到了"));
    p = genRunJs(st, genInvokeCapSrc(cap), { url: d.genReload.base, page: 1, key: "" });
  }
  return p.then(function (value) {
    if (!currentDetail || currentDetail !== d) return; /* 已离开这个详情页 */
    var eps = [];
    for (var j = 0; j < value.length; j++) { if (!genIsEpisodeItem(value[j])) continue; var ep = genNormEp(value[j], eps.length); if (ep) eps.push(ep); }
    if (eps.length === 0) { showToast("该线路没有取到集数"); return; }
    var lx = genExtractGenLines(value);
    d.genLines = lx.lines;
    d.genSort = lx.sort;
    d.episodes = eps;
    renderDetail();
  });
}
'''
rep("function genOpenPage(src, st, card, pageName) {",
    HELPERS + "function genOpenPage(src, st, card, pageName) {")

# ---------- 2. renderDetail: render generic lines instead of hiding ----------
rep("""  /* 非 CMS 详情（星芽/酷短剧）没有线路：把 CMS 详情留下的线路 tabs 藏掉，
     否则切源后详情页还挂着上一条 CMS 线路。红果有画质线路（720p/1080p）。 */
  if (d.hongguo) renderHgLines();
  else { $("lineTabs").classList.add("hidden"); $("lineTabs").innerHTML = ""; }""",
"""  /* v44：通用详情的线路（规则 detail 返回的 scroll_button）走 renderGenLines()；
     没有线路的通用详情（星芽/酷短剧）仍把 CMS 详情留下的线路 tabs 藏掉，
     否则切源后详情页还挂着上一条 CMS 线路。红果有画质线路（720p/1080p）。 */
  if (d.hongguo) renderHgLines();
  else if (d.generic && ((d.genLines && d.genLines.length) || d.genSort)) renderGenLines();
  else { $("lineTabs").classList.add("hidden"); $("lineTabs").innerHTML = ""; }""")

# ---------- 3a. genOpenRuleCard: reload context + extract lines ----------
rep("""  var raw = (src.def && src.def.raw) || {};
  currentDetail = { title: card.title, cover: card.cover, intro: card.desc, episodes: [], generic: true, genSrc: src.id, genRef: card.ref };
  renderDetail();
  showView("detail");
  genEnsurePreRule(src).then(function () { /* v36 P3：先跑 preRule，再跑 rule() 子页。 */""",
"""  var raw = (src.def && src.def.raw) || {};
  currentDetail = { title: card.title, cover: card.cover, intro: card.desc, episodes: [], generic: true, genSrc: src.id, genRef: card.ref, genReload: { kind: "rule", capKey: marker.kind + ":" + marker.id, base: marker.base } };
  renderDetail();
  showView("detail");
  genEnsurePreRule(src).then(function () { /* v36 P3：先跑 preRule，再跑 rule() 子页。 */""")
rep("""  }).then(function (value) {
    var eps = [];
    for (var j = 0; j < value.length; j++) { if (!genIsEpisodeItem(value[j])) continue; var ep = genNormEp(value[j], eps.length); if (ep) eps.push(ep); }
    if (eps.length === 0) {
      showToast("详情没有取到集数（rule() 返回空）");""",
"""  }).then(function (value) {
    var lx = genExtractGenLines(value); /* v44：先抽线路/排序钮，再滤集数。 */
    if (!currentDetail || !currentDetail.generic || currentDetail.genRef !== card.ref) return;
    currentDetail.genLines = lx.lines;
    currentDetail.genSort = lx.sort;
    var eps = [];
    for (var j = 0; j < value.length; j++) { if (!genIsEpisodeItem(value[j])) continue; var ep = genNormEp(value[j], eps.length); if (ep) eps.push(ep); }
    if (eps.length === 0) {
      showToast("详情没有取到集数（rule() 返回空）");""")

# ---------- 3b. genOpenPage: reload context + extract lines ----------
rep("""  currentDetail = { title: card.title, cover: card.cover, intro: card.desc, episodes: [], generic: true, genSrc: src.id, genRef: card.ref };
  renderDetail();
  showView("detail");
  var params = genParamsOf(card.ref);""",
"""  currentDetail = { title: card.title, cover: card.cover, intro: card.desc, episodes: [], generic: true, genSrc: src.id, genRef: card.ref, genReload: { kind: "page", pageName: pageName } };
  renderDetail();
  showView("detail");
  var params = genParamsOf(card.ref);""")
rep("""  }).then(function (value) {
    var eps = [];
    for (var j = 0; j < value.length; j++) { if (!genIsEpisodeItem(value[j])) continue; var ep = genNormEp(value[j], eps.length); if (ep) eps.push(ep); }
    if (eps.length === 0) {
      /* v43：过期详情回调不踢人——已不在这个详情页时不回列表。 */""",
"""  }).then(function (value) {
    var lx = genExtractGenLines(value); /* v44：先抽线路/排序钮，再滤集数。 */
    if (!currentDetail || !currentDetail.generic || currentDetail.genRef !== card.ref) return;
    currentDetail.genLines = lx.lines;
    currentDetail.genSort = lx.sort;
    var eps = [];
    for (var j = 0; j < value.length; j++) { if (!genIsEpisodeItem(value[j])) continue; var ep = genNormEp(value[j], eps.length); if (ep) eps.push(ep); }
    if (eps.length === 0) {
      /* v43：过期详情回调不踢人——已不在这个详情页时不回列表。 */""")

# ---------- 3c. genOpenCard detail_find_rule: reload context + extract lines ----------
rep("""  currentDetail = { title: card.title, cover: card.cover, intro: card.desc, episodes: [], generic: true, genSrc: srcId, genRef: card.ref };
  renderDetail();
  showView("detail");
  genEnsurePreRule(src).then(function () { /* v36 P3：先跑 preRule，再跑 detail_find_rule。 */""",
"""  currentDetail = { title: card.title, cover: card.cover, intro: card.desc, episodes: [], generic: true, genSrc: srcId, genRef: card.ref, genReload: { kind: "js", code: js.code } };
  renderDetail();
  showView("detail");
  genEnsurePreRule(src).then(function () { /* v36 P3：先跑 preRule，再跑 detail_find_rule。 */""")
rep("""  }).then(function (value) {
    var eps = [];
    for (var j = 0; j < value.length; j++) { if (!genIsEpisodeItem(value[j])) continue; var ep = genNormEp(value[j], eps.length); if (ep) eps.push(ep); }
    if (eps.length === 0) {
      showToast("详情没有取到集数（规则返回空）");""",
"""  }).then(function (value) {
    var lx = genExtractGenLines(value); /* v44：先抽线路/排序钮，再滤集数。 */
    if (!currentDetail || !currentDetail.generic || currentDetail.genRef !== card.ref) return;
    currentDetail.genLines = lx.lines;
    currentDetail.genSort = lx.sort;
    var eps = [];
    for (var j = 0; j < value.length; j++) { if (!genIsEpisodeItem(value[j])) continue; var ep = genNormEp(value[j], eps.length); if (ep) eps.push(ep); }
    if (eps.length === 0) {
      showToast("详情没有取到集数（规则返回空）");""")

# ---------- 4. version bump ----------
rep("var PLUGIN_VERSION = 43;", "var PLUGIN_VERSION = 44;")

assert s != orig, "no changes made"
open(P, "w", encoding="utf-8").write(s)

# ---------- 5. manifest ----------
h = hashlib.sha256(open(P, "rb").read()).hexdigest()
man = json.load(open(M, encoding="utf-8"))
man["reader"]["sha256"] = h
man["version"] = 44
json.dump(man, open(M, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
open(M, "a", encoding="utf-8").write("\n")
print("patched OK; sha256:", h)
print("size:", len(s.encode("utf-8")))
