# v46_edit.py — video source selector becomes manga-style rule cards.
# Root cause (user 2026-11-29 20:53, screenshots): #srcTabs was a row of
# .src-tab pills (display:flex, no wrap) — with 4 builtins + imported rules
# the pills squeezed and titles wrapped vertically, ugly.
# Fix (generic, no source/domain branches): render ALL sources (builtins +
# imported generics) from SOURCES through one renderSrcTabs() as manga
# #ruleRow .rule-card clones — colored icon square (title first char, six
# tones rotating by index) + title + author·site + file; selected card gets
# its tone border + dim bg + dot (manga .rule-card.active-<tone> look).
# Behavior unchanged: clicking a card runs the same per-source entry as the
# old pill (builtins: cmsShowTabXy/cmsShowTabCms/kwShowTab/hgShowTab;
# generics: showView("browse") + cmsShowView(id)); cmsShowView() still
# toggles "on" on the card by s.tab id; import/paste buttons and the note
# below are untouched. Static pills are removed from HTML; cmsBoot now calls
# renderSrcTabs() so builtin cards exist even if the rule store fails.
# Palette copies the manga tokens' hex values as literals (the video theme
# has no --fill-gs etc. variables — do NOT reference manga variable names).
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

# ---------- 1. CSS: pills -> manga-style source cards ----------
rep("""/* ---------- 来源切换 ---------- */
.src-tabs{display:flex;gap:6px;padding-top:16px}
.src-tab{border-radius:9999px;padding:6px 14px;font-size:14px;background:var(--surface);color:var(--dim);box-shadow:inset 0 0 0 1px var(--border)}
.src-tab:active{transform:scale(.95)}
.src-tab.on{background:var(--accent-dim);color:#fca5a5;font-weight:600;box-shadow:inset 0 0 0 1px var(--accent)}""",
"""/* ---------- 来源切换（v46：漫画同款卡片） ---------- */
/* 漫画 #ruleRow 的 .rule-card 原样：两列宽卡、彩色图标方块（标题首字）+ 标题/作者/文件名，选中卡按配色高亮边框 + 淡底 + 圆点。配色照漫画的六档（绿/橙/蓝/粉/紫/青），按下标准六档轮换；色值写死（视频主题里没有这些变量，别引漫画的变量名）。 */
.src-tabs{display:flex;flex-wrap:wrap;gap:10px;padding-top:16px}
.src-card{flex:1;min-width:160px;display:flex;align-items:center;gap:12px;padding:12px;border-radius:16px;border:1px solid var(--border);background:var(--surface);box-shadow:0 2px 8px rgba(0,0,0,.25);text-align:left;transition:all .15s}
.src-card:active{transform:scale(.98)}
.src-card.on{box-shadow:0 8px 24px rgba(0,0,0,.4)}
.src-card.on.t0{border-color:#3dd68c;background:#123325}
.src-card.on.t1{border-color:#f2a93b;background:#38280e}
.src-card.on.t2{border-color:#4f6fd8;background:#16233d}
.src-card.on.t3{border-color:#d6336c;background:#33101f}
.src-card.on.t4{border-color:#7c3aed;background:#221040}
.src-card.on.t5{border-color:#0891b2;background:#0b2b33}
.src-badge{flex:none;width:44px;height:44px;display:flex;align-items:center;justify-content:center;border-radius:12px;font-size:20px;font-weight:700;color:#fff;box-shadow:inset 0 0 0 1px rgba(255,255,255,.08)}
.src-badge.t0{background:#0e9f6e}
.src-badge.t1{background:#d97c16}
.src-badge.t2{background:#4f6fd8}
.src-badge.t3{background:#d6336c}
.src-badge.t4{background:#7c3aed}
.src-badge.t5{background:#0891b2}
.src-meta{min-width:0;flex:1}
.src-name{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:14px;font-weight:600;color:#fff}
.src-author{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:11px;color:var(--dim)}
.src-file{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:10px;color:var(--faint);font-family:ui-monospace,Menlo,Consolas,monospace}
.src-dot{flex:none;width:8px;height:8px;border-radius:50%;margin-left:auto;display:none}
.src-card.on .src-dot{display:block}
.src-dot.t0{background:#3dd68c}
.src-dot.t1{background:#f2a93b}
.src-dot.t2{background:#4f6fd8}
.src-dot.t3{background:#d6336c}
.src-dot.t4{background:#7c3aed}
.src-dot.t5{background:#0891b2}""")

# ---------- 2. HTML: drop the four static pills; cards are JS-rendered ----------
rep("""    <div class="src-tabs" id="srcTabs" role="group" aria-label="来源">
      <button type="button" class="src-tab on" id="tabXy">星芽短剧</button>
      <button type="button" class="src-tab" id="tabCms">CMS采集</button>
      <button type="button" class="src-tab" id="tabKw">酷短剧</button>
      <button type="button" class="src-tab" id="tabHg">红果短剧</button>
    </div>""",
"""    <div class="src-tabs" id="srcTabs" role="group" aria-label="来源">
      <!-- v46：来源卡片由 renderSrcTabs() 按 SOURCES 统一渲染（内置四源 + 导入规则同款卡片），不再写死 pills。 -->
    </div>""")

# ---------- 3. JS: one render path for all sources ----------
rep("""/* 通用源的标签只追加、不重建内置四 tab（内置 tab 的绑定在 cmsBoot 里一次绑好）。 */
function renderSrcTabs() {
  var bar = $("srcTabs");
  if (!bar) return;
  var olds = bar.querySelectorAll(".src-tab[data-gen]");
  for (var i = olds.length - 1; i >= 0; i--) olds[i].remove();
  for (var j = 0; j < SOURCES.length; j++) {
    var s = SOURCES[j];
    if (s.kind !== "generic") continue;
    var b = el("button", "src-tab", s.title);
    b.type = "button"; b.id = s.tab; b.setAttribute("data-gen", "1");
    b.addEventListener("click", (function (src) { return function () { showView("browse"); cmsShowView(src.id); }; })(s));
    bar.appendChild(b);
  }
}""",
"""/* v46：来源选择器改成漫画同款卡片。内置四源与导入规则同一套渲染：
   彩色图标方块（标题首字，配色按下标准六档轮换）+ 标题 + 作者·站点 + 文件名；
   选中卡按本卡配色高亮边框 + 淡底 + 圆点（照漫画 .rule-card.active-<tone>）。
   cmsShowView() 本就按 s.tab 的 id 统一 toggle "on"，这里只负责把卡建出来；
   点击走各源原有的入口（内置四源即 cmsBoot 原来绑的那四个函数，通用源即
   showView("browse") + cmsShowView(id)），行为一字不动。 */
function srcTone(i) { return "t" + (i % 6); }
function srcTabClick(s) {
  if (s.id === "xy") { cmsShowTabXy(); return; }
  if (s.id === "cms") { cmsShowTabCms(); return; }
  if (s.id === "kuwo") { kwShowTab(); return; }
  if (s.id === "hongguo") { hgShowTab(); return; }
  showView("browse"); cmsShowView(s.id);
}
function renderSrcTabs() {
  var bar = $("srcTabs");
  if (!bar) return;
  var activeId = (cms.view === "registry" || cms.view === "source") ? "cms" : (cms.view || "xy");
  bar.innerHTML = "";
  for (var j = 0; j < SOURCES.length; j++) {
    var s = SOURCES[j];
    var tone = srcTone(j);
    var b = el("button", "src-card " + tone + (s.id === activeId ? " on" : ""), "");
    b.type = "button"; b.id = s.tab;
    if (s.kind === "generic") b.setAttribute("data-gen", "1");
    b.appendChild(el("span", "src-badge " + tone, s.badge || (s.title || "?").charAt(0)));
    var meta = el("span", "src-meta", "");
    meta.appendChild(el("span", "src-name", s.title));
    meta.appendChild(el("span", "src-author", (s.author || "") + (s.site ? " · " + s.site : "")));
    meta.appendChild(el("span", "src-file", s.file || ""));
    b.appendChild(meta);
    b.appendChild(el("span", "src-dot " + tone, ""));
    b.addEventListener("click", (function (src) { return function () { srcTabClick(src); }; })(s));
    bar.appendChild(b);
  }
}""")

# ---------- 4. cmsBoot: cards are built (with clicks) by renderSrcTabs ----------
rep("""function cmsBoot() {
  renderLog();
  var tabXy = $("tabXy"), tabCms = $("tabCms");
  if (tabXy) tabXy.addEventListener("click", cmsShowTabXy);
  if (tabCms) tabCms.addEventListener("click", cmsShowTabCms);
  var tabKw = $("tabKw");
  if (tabKw) tabKw.addEventListener("click", kwShowTab);
  var tabHg = $("tabHg");
  if (tabHg) tabHg.addEventListener("click", hgShowTab);""",
"""function cmsBoot() {
  renderLog();
  /* v46：来源卡片由 renderSrcTabs() 统一建（含点击绑定），静态 pills 已删，这里不再单独绑四个 tab；存储不可用时内置四卡照常出现（renderSrcTabs 不依赖 ruleStore）。 */
  renderSrcTabs();""")

# ---------- 5. version bump ----------
rep("var PLUGIN_VERSION = 44;", "var PLUGIN_VERSION = 46;")

assert s != orig, "no changes made"
open(P, "w", encoding="utf-8").write(s)

# ---------- 6. manifest ----------
h = hashlib.sha256(open(P, "rb").read()).hexdigest()
man = json.load(open(M, encoding="utf-8"))
man["reader"]["sha256"] = h
man["version"] = 46
json.dump(man, open(M, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
open(M, "a", encoding="utf-8").write("\n")
print("patched OK; sha256:", h)
print("size:", len(s.encode("utf-8")))
