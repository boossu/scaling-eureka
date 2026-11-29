#!/usr/bin/env python3
# v42_edit.py — video plugin v42: multi-rule import (rule library, not a single slot).
# From v41 (e5ec95c). Run ONCE on a clean v41 tree; do NOT re-run on a patched tree.
# Changes:
#  A. Rule identity: title+author (or real bookSourceUrl) instead of raw.url —
#     the placeholder "hiker://empty##fypage" made two different rules hash to
#     the same IndexedDB id, so pasting a 2nd rule overwrote the 1st.
#  B. ruleStore.remove + migrate: boot migrates legacy single-slot records to
#     the new identity id (with their genItems:<id> preRule data), never drops.
#  C. Delete one imported rule (two-tap confirm on the genBrowse card).
#  D. Engine compatibility for rules like 影视工厂 (WorkBuddy):
#     - request("hiker://page/X") resolves from the rule's pages[] in the Worker.
#     - MY_RULE / MY_KEY exposed to rule JS.
#     - hiker://page/<name> card URLs route to genOpenPage (like $.require).
#     - a text row pointing at bare hiker://empty is not an episode (detail intro).
#  E. Version 41 -> 42 (manifest sha256 is recomputed by the caller after edit).
import io, sys, hashlib, json, os

ROOT = os.path.dirname(os.path.abspath(__file__))
HTML = os.path.join(ROOT, "plugin", "video", "video_reader.html")
MANIFEST = os.path.join(ROOT, "plugin", "video", "manifest.json")

with io.open(HTML, encoding="utf-8") as f:
    s = f.read()

def rep(old, new, count=1):
    global s
    n = s.count(old)
    assert n == count, "anchor count %d != %d for: %r" % (n, count, old[:120])
    s = s.replace(old, new)

# ---- A1. CSS for the delete button (after .rule-badge) ----
rep(
""".rule-badge{flex:none;width:44px;height:44px;display:flex;align-items:center;justify-content:center;border-radius:12px;font-size:20px;font-weight:700;color:#fff;background:var(--fill-xy);box-shadow:inset 0 0 0 1px rgba(255,255,255,.08)}""",
""".rule-badge{flex:none;width:44px;height:44px;display:flex;align-items:center;justify-content:center;border-radius:12px;font-size:20px;font-weight:700;color:#fff;background:var(--fill-xy);box-shadow:inset 0 0 0 1px rgba(255,255,255,.08)}
.rule-del{flex:none;align-self:center;padding:8px 12px;border-radius:9999px;font-size:13px;color:#fca5a5;background:var(--surface);box-shadow:inset 0 0 0 1px var(--accent)}
.rule-del.armed{background:var(--accent-dim);color:#fff;font-weight:600}""")

# ---- A2. Delete button in the genBrowse rule row ----
rep(
"""      </button></div>
      <div class="chips hidden" id="genChips" role="group" aria-label="分类"></div>""",
"""      </button><button type="button" class="rule-del" id="btnDelGenRule">删除此规则</button></div>
      <div class="chips hidden" id="genChips" role="group" aria-label="分类"></div>""")

# ---- B. ruleStore: remove + migrate (replaces the return line) ----
rep(
"""  function list() {
    return init().then(function () {
      if (mode === "idb") return idbAll().catch(function () { mode = "ls"; return lsAll(); });
      return lsAll();
    });
  }
  return { init: init, save: save, list: list, mode: function () { return mode; } };""",
"""  function list() {
    return init().then(function () {
      if (mode === "idb") return idbAll().catch(function () { mode = "ls"; return lsAll(); });
      return lsAll();
    });
  }
  function idbRemove(id) {
    return openDb().then(function (db) {
      return new Promise(function (resolve, reject) {
        var tx, req;
        try { tx = db.transaction(STORE_NAME, "readwrite"); req = tx.objectStore(STORE_NAME).delete(id); }
        catch (e) { reject(e); return; }
        req.onsuccess = function () { resolve(true); };
        req.onerror = function () { reject(req.error || new Error("删除失败")); };
        tx.onerror = function () { reject(tx.error || new Error("删除失败")); };
      });
    });
  }
  function lsRemove(id) {
    var ids = lsIds();
    var i = ids.indexOf(id);
    if (i >= 0) { ids.splice(i, 1); try { localStorage.setItem(LS_INDEX, JSON.stringify(ids)); } catch (e) {} }
    try { localStorage.removeItem(LS_PREFIX + id); } catch (e) {}
    return true;
  }
  function remove(id) {
    return init().then(function () {
      if (mode === "idb") return idbRemove(id).catch(function () { mode = "ls"; return lsRemove(id); });
      return lsRemove(id);
    });
  }
  /* v42：旧单槽迁移——旧版去重键是 raw.url，而绝大多数海阔规则的 url 都是
     占位符 "hiker://empty##fypage"，两条不同规则算出同一个 id，后导的
     put() 把先导的覆盖掉。升级后按新身份（ruleIdentityKey）重算 id；
     id 变了的搬到新 id 下、删掉旧 id，连同该源的 preRule 持久项
     （localStorage 键 genItems:<旧id>）一起搬。撞到同一新身份的旧记录
     只留导入时间更新的那条。迁移失败不致命——原记录不动，照常用。 */
  function moveGenItems(oldId, newId) {
    try {
      if (typeof window.localStorage === "undefined") return;
      var ok = "genItems:" + oldId, nk = "genItems:" + newId;
      if (!localStorage.getItem(nk)) {
        var v = localStorage.getItem(ok);
        if (v != null) { localStorage.setItem(nk, v); localStorage.removeItem(ok); }
      }
    } catch (e) {}
  }
  function migrate(defs) {
    var winners = {}, losers = [];
    (defs || []).forEach(function (def) {
      if (!def || def.kind !== "generic") return;
      var raw = (def.raw && typeof def.raw === "object") ? def.raw : def;
      var nid = "gen_" + hashKey(ruleIdentityKey(raw, { title: def.title || "", author: def.author || "" }));
      var prev = winners[nid];
      if (prev && (def.importedAt || 0) > (prev.importedAt || 0)) { losers.push(prev); winners[nid] = def; }
      else if (prev) { losers.push(def); }
      else winners[nid] = def;
    });
    var out = [], jobs = [];
    Object.keys(winners).forEach(function (nid) {
      var def = winners[nid];
      if (def.id === nid) { out.push(def); return; }
      var moved = { id: nid, kind: "generic",
        dedupKey: ruleIdentityKey((def.raw && typeof def.raw === "object") ? def.raw : def, { title: def.title || "", author: def.author || "" }),
        title: def.title, author: def.author, site: def.site, fileName: def.fileName, badge: def.badge,
        importedAt: def.importedAt || Date.now(), raw: def.raw };
      out.push(moved);
      jobs.push(save(moved).then(function () { return remove(def.id); }).then(function () { moveGenItems(def.id, nid); }).catch(function () {}));
    });
    losers.forEach(function (def) { jobs.push(remove(def.id).catch(function () {})); });
    return Promise.all(jobs).then(function () { return out; });
  }
  return { init: init, save: save, list: list, remove: remove, migrate: migrate, mode: function () { return mode; } };""")

# ---- A3. Rule identity (replaces the old bookSourceUrl/url/title key) ----
rep(
"""   去重：同一条规则（bookSourceUrl / url / title）再导一次是替换，
   不重复加卡。 */""",
"""   去重：同一条规则（真实 bookSourceUrl，或 title + 作者）再导一次是替换，
   不重复加卡。 */""")
rep(
"""function hashKey(s) { var h = 0; for (var i = 0; i < s.length; i++) { h = ((h << 5) - h + s.charCodeAt(i)) | 0; } return "g" + (h >>> 0).toString(36); }
function importVideoRuleFromRaw(raw, fileName) {
  var meta = validateVideoRule(raw, fileName);
  var key = ((typeof raw.bookSourceUrl === "string" && raw.bookSourceUrl.trim())
    || (typeof raw.url === "string" && raw.url.trim()) || meta.title).trim();""",
"""function hashKey(s) { var h = 0; for (var i = 0; i < s.length; i++) { h = ((h << 5) - h + s.charCodeAt(i)) | 0; } return "g" + (h >>> 0).toString(36); }
/* v42：规则身份（去重键）。旧版用 raw.bookSourceUrl || raw.url || title，
   而绝大多数海阔规则的 url 都是占位符 "hiker://empty##fypage"——两条
   不同规则算出同一个 id，IndexedDB put() 直接覆盖，先导的就被后导的
   挤没（用户 2026-11-29 18:19 报）。新身份：有真实 bookSourceUrl
   （非 hiker:// 占位）用它——与旧版同一键，已存的这类记录 id 不变；
   否则用 title + 作者——不同规则必然不同键，同规则再导一次仍是替换。 */
function ruleIdentityKey(raw, meta) {
  var u = (typeof raw.bookSourceUrl === "string" && raw.bookSourceUrl.trim()) || "";
  if (u && u.indexOf("hiker://") !== 0) return u;
  return "title:" + meta.title + "\\nauthor:" + (meta.author || "");
}
function importVideoRuleFromRaw(raw, fileName) {
  var meta = validateVideoRule(raw, fileName);
  var key = ruleIdentityKey(raw, meta);""")

# ---- C1. Delete-one-rule handler (after renderSrcTabs) ----
rep(
"""/* ---------------- v15 P1：通用引擎（Hiker JS 沙箱运行时 v1） ----------------""",
"""/* v42：删一条导入的规则（两步确认，不用原生 confirm，WebView/浏览器都稳）。
   只删这一条：存储记录、源注册、源内状态、该源 preRule 持久项一起清，
   其他规则与内置源不动；删完回到星芽。 */
var delGenArmed = null;
function deleteGenericRule(srcId) {
  var src = findSource(srcId);
  if (!src || src.kind !== "generic") return;
  var btn = $("btnDelGenRule");
  if (delGenArmed !== srcId) {
    delGenArmed = srcId;
    if (btn) { btn.textContent = "再点一次确认删除"; btn.classList.add("armed"); }
    setTimeout(function () {
      if (delGenArmed === srcId) { delGenArmed = null; if (btn) { btn.textContent = "删除此规则"; btn.classList.remove("armed"); } }
    }, 5000);
    return;
  }
  delGenArmed = null;
  if (btn) { btn.textContent = "删除此规则"; btn.classList.remove("armed"); }
  ruleStore.remove(srcId).then(function () {
    var i = SOURCES.indexOf(src);
    if (i >= 0) SOURCES.splice(i, 1);
    delete genStates[srcId];
    if (genCur === srcId) genCur = null;
    try { if (typeof window.localStorage !== "undefined") localStorage.removeItem("genItems:" + srcId); } catch (e) {}
    renderSrcTabs();
    cmsShowView("xy");
    showToast("已删除“" + src.title + "”，其他规则不受影响");
  }).catch(function (e) {
    showToast("删除失败：" + (e && e.message || String(e)));
  });
}
/* ---------------- v15 P1：通用引擎（Hiker JS 沙箱运行时 v1） ----------------""")

# ---- C2. Bind the delete button in bindGenStatic ----
rep(
"""function bindGenStatic() {
  var sf = $("genSearchForm");""",
"""function bindGenStatic() {
  var dg = $("btnDelGenRule");
  if (dg) dg.addEventListener("click", function () { if (genCur) deleteGenericRule(genCur); });
  var sf = $("genSearchForm");""")

# ---- D1. genIsEpisodeItem: bare hiker://empty text rows are not episodes ----
rep(
"""  var m = genMarkerOf(url);
  if (m && String(m.base || "").trim() !== "") return true;
  if (genIsDirectUrl(url)) return true;""",
"""  var m = genMarkerOf(url);
  if (m && String(m.base || "").trim() !== "") return true;
  if (genIsDirectUrl(url)) return true;
  if (url.split("#")[0] === "hiker://empty") return false; /* v42：指向占位空地址的文本行（如详情里的简介行）播不了，不算集。 */""")

# ---- D2. genOpenCard: hiker://page/<name> card URLs route to genOpenPage ----
rep(
"""  var req = genRequireOf(card.ref || ""); /* v36 P3：@rule=js:$.require("NAME") 走 pages 子页（如 erji 详情）。 */""",
"""  var pgm = (card.ref || "").match(/^hiker:\\/\\/page\\/([A-Za-z0-9_\\-]+)/); /* v42：卡地址本身就是 hiker://page/<页>（如影视工厂的详情卡）——直接走 pages 子页。 */
  if (pgm) { genOpenPage(src, st, card, pgm[1]); return; }
  var req = genRequireOf(card.ref || ""); /* v36 P3：@rule=js:$.require("NAME") 走 pages 子页（如 erji 详情）。 */""")

# ---- D3. Rule ctx helper (MY_RULE + pages) before genRunPreRule ----
rep(
"""/* v36 P3：跑 preRule（每源每页加载一次）。preRule 不调 setResult、不返回列表，""",
"""/* v42：规则上下文——MY_RULE（规则自己的 title/author/version，供规则里
   MY_RULE.title 这类写法）与 pages（供 Worker 里 request("hiker://page/X") 解析子页）。 */
function genRuleCtx(st) {
  var raw = (st && st.src && st.src.def && st.src.def.raw) || {};
  return { MY_RULE: { title: raw.title || "", author: raw.author || "", version: raw.version || "" }, pages: raw.pages || null };
}
/* v36 P3：跑 preRule（每源每页加载一次）。preRule 不调 setResult、不返回列表，""")

# ---- D4. genRunPreRule: pass MY_RULE + pages ----
rep(
"""function genRunPreRule(st, code) {
  return HikerSandbox.run(code, st.vars, 30000, {
    MY_URL: "", MY_PAGE: 1, KEY: "", resCode: "",
    items: st.items || {}, params: {}
  }).then(function () {""",
"""function genRunPreRule(st, code) {
  var rc = genRuleCtx(st);
  return HikerSandbox.run(code, st.vars, 30000, {
    MY_URL: "", MY_PAGE: 1, KEY: "", resCode: "", MY_RULE: rc.MY_RULE, MY_KEY: "", pages: rc.pages,
    items: st.items || {}, params: {}
  }).then(function () {""")

# ---- D5. genRunJs: pass MY_RULE + MY_KEY + pages ----
rep(
"""function genRunJs(st, code, ctx) {
  var url = ctx.url || "";
  var resCode = "";
  var fetchErr = null;""",
"""function genRunJs(st, code, ctx) {
  var url = ctx.url || "";
  var resCode = "";
  var fetchErr = null;
  var rc = genRuleCtx(st);""")
rep(
"""    return HikerSandbox.run(code, st.vars, 30000, {
      MY_URL: url, MY_PAGE: ctx.page || 1, KEY: ctx.key || "", resCode: resCode,
      items: st.items || {}, params: ctx.params || {}
    });""",
"""    return HikerSandbox.run(code, st.vars, 30000, {
      MY_URL: url, MY_PAGE: ctx.page || 1, KEY: ctx.key || "", resCode: resCode,
      MY_RULE: rc.MY_RULE, MY_KEY: ctx.key || "", pages: rc.pages,
      items: st.items || {}, params: ctx.params || {}
    });""")

# ---- D6. genRunLazy: pass MY_RULE + MY_KEY + pages (both branches) ----
rep(
"""function genRunLazy(st, cap, baseUrl) {
  var fetchErr = null;""",
"""function genRunLazy(st, cap, baseUrl) {
  var fetchErr = null;
  var rc = genRuleCtx(st);""")
rep(
"""    return HikerSandbox.run(genInvokeCapSrc(cap), st.vars, 30000, {
      MY_URL: "", MY_PAGE: 1, KEY: "", input: "", resCode: "", syncFetch: {},
      items: st.items || {}, params: {}
    }).then(function (value) {""",
"""    return HikerSandbox.run(genInvokeCapSrc(cap), st.vars, 30000, {
      MY_URL: "", MY_PAGE: 1, KEY: "", input: "", resCode: "", syncFetch: {},
      MY_RULE: rc.MY_RULE, MY_KEY: "", pages: rc.pages,
      items: st.items || {}, params: {}
    }).then(function (value) {""")
rep(
"""    return HikerSandbox.run(genInvokeCapSrc(cap), st.vars, 30000, {
      MY_URL: baseUrl, MY_PAGE: 1, KEY: "", input: baseUrl, resCode: pre.text, syncFetch: syncFetch,
      items: st.items || {}, params: genParamsOf(baseUrl)
    }).then(function (value) {""",
"""    return HikerSandbox.run(genInvokeCapSrc(cap), st.vars, 30000, {
      MY_URL: baseUrl, MY_PAGE: 1, KEY: "", input: baseUrl, resCode: pre.text, syncFetch: syncFetch,
      MY_RULE: rc.MY_RULE, MY_KEY: "", pages: rc.pages,
      items: st.items || {}, params: genParamsOf(baseUrl)
    }).then(function (value) {""")

# ---- D7. Worker prelude: __pages + __pageOf (after __syncFetch decl) ----
rep(
"""    "var __syncFetch = {}; /* v20 P2：lazyRule 执行时预取文本的同步返回表（见 run 里 __syncFetch 赋值与 fetchText）。 */",""",
"""    "var __syncFetch = {}; /* v20 P2：lazyRule 执行时预取文本的同步返回表（见 run 里 __syncFetch 赋值与 fetchText）。 */",
    "var __pages = null; /* v42：规则的 pages（供 request(\\"hiker://page/X\\") 解析子页）。 */",
    "function __pageOf(name) { /* v42：按 name/path 找一页，返回去 js: 前缀的代码。 */",
    "  var pages = __pages;",
    "  if (typeof pages === \\"string\\") { try { pages = JSON.parse(pages); } catch (e) { throw new Error(\\"规则的 pages 解析失败\\"); } }",
    "  if (!Array.isArray(pages)) throw new Error(\\"规则没有 pages\\");",
    "  for (var i = 0; i < pages.length; i++) {",
    "    var p = pages[i];",
    "    if (p && (p.name === name || p.path === name)) {",
    "      var s = p.rule;",
    "      if (typeof s !== \\"string\\" || !s.trim()) throw new Error(\\"页面 \\" + name + \\" 没有 rule\\");",
    "      if (s.slice(0, 3) !== \\"js:\\") throw new Error(\\"页面 \\" + name + \\" 不是 js: 规则\\");",
    "      return s.slice(3);",
    "    }",
    "  }",
    "  throw new Error(\\"规则里没有名为 \\" + name + \\" 的页面\\");",
    "}",""")

# ---- D8. Worker fetchText: intercept hiker://page/ ----
rep(
"""    "function fetchText(url, opts) { /* v36 P3：同步取数（Hiker 的 request() 是同步的）。先查 __syncFetch 预取表，再同步 XHR；返回 thenable 字符串。 */",
    "  var u = String(url);",
    "  if (u in __syncFetch) return __syncThenable(__syncFetch[u]);",""",
"""    "function fetchText(url, opts) { /* v36 P3：同步取数（Hiker 的 request() 是同步的）。先查 __syncFetch 预取表，再同步 XHR；返回 thenable 字符串。 */",
    "  var u = String(url);",
    "  if (u.indexOf(\\"hiker://page/\\") === 0) { /* v42：子页请求——把 pages 里那页的 js 源码包成 {rule} 返回（规则里 eval(JSON.parse(request(\\"hiker://page/X\\")).rule) 的写法靠它）。 */",
    "    var pgName = u.slice(\\"hiker://page/\\".length).split(/[?#]/)[0];",
    "    return __syncThenable(JSON.stringify({ rule: __pageOf(pgName) }));",
    "  }",
    "  if (u in __syncFetch) return __syncThenable(__syncFetch[u]);",""")

# ---- D9. Worker run handler: set __pages from ctx ----
rep(
"""    "  __syncFetch = (m.ctx && m.ctx.syncFetch) || {};",""",
"""    "  __syncFetch = (m.ctx && m.ctx.syncFetch) || {};",
    "  __pages = (m.ctx && m.ctx.pages) || null; /* v42 */",""")

# ---- D10. Worker: MY_RULE + MY_KEY params ----
rep(
"""    "    var fn = new Function(\\"fetchText\\", \\"request\\", \\"post\\", \\"fetch\\", \\"getVar\\", \\"putVar\\", \\"setVar\\", \\"setResult\\", \\"getResCode\\", \\"MY_URL\\", \\"MY_PAGE\\", \\"KEY\\", \\"$\\", \\"input\\", \\"getItem\\", \\"setItem\\", \\"getMyVar\\", \\"putMyVar\\", \\"getParam\\", \\"MY_PARAMS\\", \\"storage0\\", \\"refreshPage\\", m.code);",""",
"""    "    var fn = new Function(\\"fetchText\\", \\"request\\", \\"post\\", \\"fetch\\", \\"getVar\\", \\"putVar\\", \\"setVar\\", \\"setResult\\", \\"getResCode\\", \\"MY_URL\\", \\"MY_PAGE\\", \\"KEY\\", \\"$\\", \\"input\\", \\"getItem\\", \\"setItem\\", \\"getMyVar\\", \\"putMyVar\\", \\"getParam\\", \\"MY_PARAMS\\", \\"storage0\\", \\"refreshPage\\", \\"MY_RULE\\", \\"MY_KEY\\", m.code);",""")
rep(
"""    "    var r = fn(fetchText, request, post, fetch, getVar, putVar, setVar, setResult, getResCode, __ctx.MY_URL || \\"\\", __ctx.MY_PAGE || 1, __ctx.KEY || \\"\\", $, __ctx.input || \\"\\", getItem, setItem, getMyVar, putMyVar, getParam, __params, storage0, refreshPage); /* v20 P2：input = lazyRule 的取址对象地址（Hiker 语义）。v36 P3：getItem/setItem/getMyVar/putMyVar/getParam/MY_PARAMS/storage0/refreshPage。 */",""",
"""    "    var r = fn(fetchText, request, post, fetch, getVar, putVar, setVar, setResult, getResCode, __ctx.MY_URL || \\"\\", __ctx.MY_PAGE || 1, __ctx.KEY || \\"\\", $, __ctx.input || \\"\\", getItem, setItem, getMyVar, putMyVar, getParam, __params, storage0, refreshPage, __ctx.MY_RULE || {}, __ctx.KEY || \\"\\"); /* v20 P2：input = lazyRule 的取址对象地址（Hiker 语义）。v36 P3：getItem/setItem/getMyVar/putMyVar/getParam/MY_PARAMS/storage0/refreshPage。v42：MY_RULE/MY_KEY。 */",""")

# ---- E. Boot: run migration after list() ----
rep(
"""  ruleStore.init().then(function () { return ruleStore.list(); }).then(function (defs) {
    defs.forEach(function (def) {""",
"""  ruleStore.init().then(function () { return ruleStore.list(); }).then(function (defs) {
    return ruleStore.migrate(defs); /* v42：旧单槽记录搬到新身份 id 下（不丢已存规则） */
  }).then(function (defs) {
    defs.forEach(function (def) {""")

# ---- F. Version 41 -> 42 ----
rep("PLUGIN_VERSION = 41", "PLUGIN_VERSION = 42")
assert s.count("PLUGIN_VERSION = 42") == 1, "version bump count wrong"

with io.open(HTML, "w", encoding="utf-8") as f:
    f.write(s)

sha = hashlib.sha256(s.encode("utf-8")).hexdigest()
with io.open(MANIFEST, encoding="utf-8") as f:
    m = json.load(f)
assert m.get("version") == 41, "manifest version is %r, expected 41" % (m.get("version"),)
m["version"] = 42
m["reader"]["sha256"] = sha
with io.open(MANIFEST, "w", encoding="utf-8") as f:
    json.dump(m, f, ensure_ascii=False, indent=2)
    f.write("\n")
print("v42 applied. html bytes=%d sha256=%s" % (len(s.encode("utf-8")), sha))
