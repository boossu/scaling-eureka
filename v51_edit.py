# -*- coding: utf-8 -*-
# v51_edit.py — 视频插件 v51：修 v50 验证钉死的两个真问题 + 用户点的日志问题 + T8 搜索退出
# 基底：v50 (2d71ae0)。只本地改文件、不提交、不推送。
# 真问题① 醉色空列表：站方只认 Referer，Worker XHR 发不出 Referer。
#   修法（通用）：genRunJs/genRunLazy 主线程预取时按 config.host 把 hiker://empty##
#   解析成真实地址再取，并把预取表 syncFetch 传进 Worker（规则的 fetch 先读表）。
# 真问题② 虎牙点播 v50 回归：genAbsUrl 对空 core 未短路，new URL("", base) 凭空造出
#   hiker://empty，翻转 genRunLazy 分支。修法（一行通用）：core 为空直接返回原串。
# 日志：Worker 取数也记日志（__fetched 随 result 回主线程）；条目带源字段；
#   界面默认按当前选中源过滤（+“全部”切换）；默认标签不再冒充“星芽·请求”。
# T8：搜完点来源卡回默认列表（点卡时若在搜索态，清 isSearch 并重载默认列表）。
import hashlib
import json
import re
import sys

HTML = "/home/hatch/workspace/scaling-eureka/plugin/video/video_reader.html"
MANIFEST = "/home/hatch/workspace/scaling-eureka/plugin/video/manifest.json"


def replace_once(html, old, new, label):
    n = html.count(old)
    if n != 1:
        raise SystemExit("v51 patch FAIL [%s]: anchor count=%d (want 1)" % (label, n))
    return html.replace(old, new, 1)


def main():
    html = open(HTML, encoding="utf-8").read()

    # ---- E1: genAbsUrl 空 core 短路（虎牙 v50 回归） ----
    html = replace_once(html,
"""function genAbsUrl(ref, base) {
  var u = String(ref || "");
  if (!u || !base) return u;
  var mk = genMarkerOf(u);
  var core = mk ? mk.base : u;""",
"""function genAbsUrl(ref, base) {
  var u = String(ref || "");
  if (!u || !base) return u;
  var mk = genMarkerOf(u);
  var core = mk ? mk.base : u;
  if (!core) return u; /* v51：裸 [LAZY:n]/[RULE:n] 标记（core 为空）无基地址可补，原样保留——new URL("", base) 会凭空造出 base 串，翻转 genRunLazy 的分支（v50 虎牙回归：卡 ref 被改成 hiker://empty[LAZY:1]，genRunLazy 走预取分支、input 被置成假基地址）。 */""",
        "E1 genAbsUrl empty core")

    # ---- E2: genResolveHikerHost 辅助（占位主机位按 config.host 解析） ----
    html = replace_once(html,
"""/* 在沙箱里跑一段规则 js。ctx: {url, page, key}。 */
function genRunJs(st, code, ctx) {""",
"""/* v51：hiker://empty## 是海阔规则的占位主机位（规则常在 find 里 MY_URL.replace("hiker://empty##", host) 拼真实地址，如醉色）；
   引擎预取时按 config.host（preRule 的 initConfig 写入）先解析成真实地址再取——否则主线程 fetch 占位地址必然失败（Failed to fetch），
   Worker 只能自己发 XHR（发不出 Referer，站方回门页、列表恒 0 卡）。解析与规则同款字面替换，不做斜杠归一化，保证预取表键与规则实际取的地址逐字相同；
   host 为空时不解析、原样走。 */
function genResolveHikerHost(st, url) {
  var u = String(url || "");
  if (u.indexOf("hiker://empty##") !== 0) return u;
  var host = (st && st.config && st.config.host) || "";
  if (!host) return u;
  return String(host) + u.slice("hiker://empty##".length);
}
/* 在沙箱里跑一段规则 js。ctx: {url, page, key}。 */
function genRunJs(st, code, ctx) {""",
        "E2 genResolveHikerHost")

    # ---- E3: genRunJs 预取进 syncFetch + _logSrc ----
    html = replace_once(html,
"""  var preP = url
    ? sandboxFetchText(url, { timeoutMs: 25000 }).then(function (t) { resCode = t; }).catch(function (e) { fetchErr = e; })
    : Promise.resolve();
  return preP.then(function () {
    return HikerSandbox.run(code, st.vars, 30000, {
      MY_URL: url, MY_PAGE: ctx.page || 1, KEY: ctx.key || "", resCode: resCode,""",
"""  var preUrl = genResolveHikerHost(st, url); /* v51：占位主机位先按 config.host 解析成真实地址再预取（见 genResolveHikerHost）。 */
  var preP = preUrl
    ? sandboxFetchText(preUrl, { timeoutMs: 25000, logSrc: st.src.id }).then(function (t) { resCode = t; }).catch(function (e) { fetchErr = e; })
    : Promise.resolve();
  return preP.then(function () {
    var syncFetch = {}; /* v51：预取表进 Worker——规则的 fetch(MY_URL) 先读表（主线程取数带页面 Referer），不命中才自己发 XHR；键同时挂原串与解析后地址（规则可能取任一形态）。 */
    if (resCode) {
      syncFetch[url] = resCode;
      if (preUrl !== url) syncFetch[preUrl] = resCode;
    }
    return HikerSandbox.run(code, st.vars, 30000, {
      MY_URL: url, MY_PAGE: ctx.page || 1, KEY: ctx.key || "", resCode: resCode, syncFetch: syncFetch, _logSrc: st.src.id,""",
        "E3 genRunJs prefetch+syncFetch")

    # ---- E4: genRunPreRule _logSrc ----
    html = replace_once(html,
"""    MY_URL: "", MY_PAGE: 1, KEY: "", resCode: "", MY_RULE: rc.MY_RULE, MY_KEY: "", pages: rc.pages,""",
"""    MY_URL: "", MY_PAGE: 1, KEY: "", resCode: "", MY_RULE: rc.MY_RULE, MY_KEY: "", pages: rc.pages, _logSrc: st.src.id, /* v51：本次 run 的源（Worker 取数记日志用）。 */""",
        "E4 genRunPreRule _logSrc")

    # ---- E5: genRunLazy 无基地址分支 _logSrc ----
    html = replace_once(html,
"""      MY_URL: "", MY_PAGE: 1, KEY: "", input: (cap && cap.sel) || "", resCode: "", syncFetch: {}, /* v47：$(x).lazyRule 的 input 就是 x（Hiker 语义），裸 [LAZY:n] 卡靠它取房间号；有基地址的集数路不受影响（另分支）。 */""",
"""      MY_URL: "", MY_PAGE: 1, KEY: "", input: (cap && cap.sel) || "", resCode: "", syncFetch: {}, _logSrc: st.src.id, /* v47：$(x).lazyRule 的 input 就是 x（Hiker 语义），裸 [LAZY:n] 卡靠它取房间号；有基地址的集数路不受影响（另分支）。 */""",
        "E5 genRunLazy no-base _logSrc")

    # ---- E6: genRunLazy 预取分支：解析 + 双键 + logSrc ----
    html = replace_once(html,
"""  return sandboxFetchText(baseUrl, { timeoutMs: 25000 }).then(function (text) {
    return { text: text };
  }).catch(function (e) {
    fetchErr = e;
    return { text: "" };
  }).then(function (pre) {
    var syncFetch = {};
    if (pre.text) syncFetch[baseUrl] = pre.text;
    return HikerSandbox.run(genInvokeCapSrc(cap), st.vars, 30000, {
      MY_URL: baseUrl, MY_PAGE: 1, KEY: "", input: baseUrl, resCode: pre.text, syncFetch: syncFetch,""",
"""  var preUrl = genResolveHikerHost(st, baseUrl); /* v51：同 genRunJs（占位主机位先解析）。 */
  return sandboxFetchText(preUrl, { timeoutMs: 25000, logSrc: st.src.id }).then(function (text) {
    return { text: text };
  }).catch(function (e) {
    fetchErr = e;
    return { text: "" };
  }).then(function (pre) {
    var syncFetch = {};
    if (pre.text) { syncFetch[baseUrl] = pre.text; if (preUrl !== baseUrl) syncFetch[preUrl] = pre.text; } /* v51：键同时挂原串与解析后地址。 */
    return HikerSandbox.run(genInvokeCapSrc(cap), st.vars, 30000, {
      MY_URL: baseUrl, MY_PAGE: 1, KEY: "", input: baseUrl, resCode: pre.text, syncFetch: syncFetch, _logSrc: st.src.id,""",
        "E6 genRunLazy prefetch")

    # ---- E7: 内联 lazyRule 分支 _logSrc ----
    html = replace_once(html,
"""        MY_URL: "", MY_PAGE: 1, KEY: "", input: "", resCode: "", syncFetch: {},""",
"""        MY_URL: "", MY_PAGE: 1, KEY: "", input: "", resCode: "", syncFetch: {}, _logSrc: st.src.id,""",
        "E7 inline lazy _logSrc")

    # ---- E8: sandboxFetchText 透传 logSrc ----
    html = replace_once(html,
"""  return fetchText(parsed.url, { method: method, headers: headers, body: bodyText, signal: ctrl ? ctrl.signal : undefined }).then(function (t) {""",
"""  return fetchText(parsed.url, { method: method, headers: headers, body: bodyText, signal: ctrl ? ctrl.signal : undefined, logSrc: opts.logSrc }).then(function (t) { /* v51：logSrc 透传给 fetchText 包装层（日志源字段用）。 */""",
        "E8 sandboxFetchText logSrc")

    # ---- E9: Worker __fetched 声明 ----
    html = replace_once(html,
"""    "var __syncFetch = {}; /* v20 P2：lazyRule 执行时预取文本的同步返回表（见 run 里 __syncFetch 赋值与 fetchText）。 */",""",
"""    "var __syncFetch = {}; /* v20 P2：lazyRule 执行时预取文本的同步返回表（见 run 里 __syncFetch 赋值与 fetchText）。 */",
    "var __fetched = []; /* v51：Worker 取数记录（每条真实 __syncXhr：url/ok/ms/bytes/status；预取表命中与 hiker://page/ 子页不记，主线程预取已记过）。 */",""",
        "E9 __fetched decl")

    # ---- E10: Worker __fetched 每 run 重置 ----
    html = replace_once(html,
"""    "  __captured = {};",
    "  __required = {}; /* v49：$.require 模块缓存随 run 重置（跨规则不串页）。 */",""",
"""    "  __captured = {};",
    "  __fetched = []; /* v51：取数记录随 run 重置。 */",
    "  __required = {}; /* v49：$.require 模块缓存随 run 重置（跨规则不串页）。 */",""",
        "E10 __fetched reset")

    # ---- E11a: __syncXhr 返回 status ----
    html = replace_once(html,
"""    "  return { text: xhr.responseText, url: xhr.responseURL || url, headers: hdrs };",""",
"""    "  return { text: xhr.responseText, url: xhr.responseURL || url, headers: hdrs, status: xhr.status }; /* v51：带状态码（日志详情用）。 */",""",
        "E11a __syncXhr status")

    # ---- E11b: Worker fetchText 记录每条真实 XHR ----
    html = replace_once(html,
"""    "  var xr = __syncXhr(method, p.url, headers, body);",""",
"""    "  var xr; var __ft0 = Date.now(); /* v51：记一条 Worker 取数（见 __fetched）。 */",
    "  try { xr = __syncXhr(method, p.url, headers, body); __fetched.push({ url: p.url, ok: true, ms: Date.now() - __ft0, bytes: (xr.text || \\"\\").length, status: xr.status || 0 }); }",
    "  catch (__fe) { __fetched.push({ url: p.url, ok: false, ms: Date.now() - __ft0, err: String((__fe && __fe.message) || __fe) }); throw __fe; }",""",
        "E11b fetchText record")

    # ---- E12: result 消息带 fetched（三处） ----
    html = replace_once(html,
"""    "  self.postMessage({ type: \\"result\\", id: __runId, ok: true, value: (v === undefined ? null : v), captured: __captured, vars: __vars, items: __items, config: __config, refresh: __refresh });",""",
"""    "  self.postMessage({ type: \\"result\\", id: __runId, ok: true, value: (v === undefined ? null : v), captured: __captured, vars: __vars, items: __items, config: __config, refresh: __refresh, fetched: __fetched }); /* v51 */",""",
        "E12a setResult fetched")
    html = replace_once(html,
"""    "      self.postMessage({ type: \\"result\\", id: m.id, ok: true, value: (r === undefined ? null : r), captured: __captured, vars: __vars, items: __items, config: __config, refresh: __refresh });",""",
"""    "      self.postMessage({ type: \\"result\\", id: m.id, ok: true, value: (r === undefined ? null : r), captured: __captured, vars: __vars, items: __items, config: __config, refresh: __refresh, fetched: __fetched }); /* v51 */",""",
        "E12b promise-return fetched")
    html = replace_once(html,
"""    "    self.postMessage({ type: \\"result\\", id: m.id, ok: false, error: String((err && err.message) || err) });",""",
"""    "    self.postMessage({ type: \\"result\\", id: m.id, ok: false, error: String((err && err.message) || err), fetched: __fetched }); /* v51 */",""",
        "E12c catch fetched")

    # ---- E13a: lastFetched 声明 ----
    html = replace_once(html,
"""  var lastCaptured = {}, lastVars = null, lastItems = null, lastRefresh = false, lastConfig = null; /* v36 P3 */""",
"""  var lastCaptured = {}, lastVars = null, lastItems = null, lastRefresh = false, lastConfig = null, lastFetched = null; /* v36 P3；v51：lastFetched（Worker 取数记录）。 */""",
        "E13a lastFetched decl")

    # ---- E13b: run() 起始清 lastFetched ----
    html = replace_once(html,
"""    lastCaptured = {}; lastVars = null; lastItems = null; lastRefresh = false; lastConfig = null;""",
"""    lastCaptured = {}; lastVars = null; lastItems = null; lastRefresh = false; lastConfig = null; lastFetched = null;""",
        "E13b run reset lastFetched")

    # ---- E13c: pending 带 logSrc（run 专属锚：后跟 run 的 postMessage） ----
    html = replace_once(html,
"""        pending[id] = { resolve: resolve, reject: reject, timer: timer };
        worker.postMessage({ type: "run", id: id, code: code, vars: vars || {}, ctx: ctx || {} });""",
"""        pending[id] = { resolve: resolve, reject: reject, timer: timer, logSrc: (ctx && ctx._logSrc) || "" }; /* v51：本次 run 的源（Worker 取数记日志用）。 */
        worker.postMessage({ type: "run", id: id, code: code, vars: vars || {}, ctx: ctx || {} });""",
        "E13c pending logSrc")

    # ---- E13d: result 处理：收 fetched 并记日志 ----
    html = replace_once(html,
"""        if (m.ok) { lastCaptured = m.captured || {}; lastVars = m.vars || null; lastItems = m.items || null; lastRefresh = !!m.refresh; lastConfig = m.config || null; }
        if (m.ok) pr.resolve(m.value); else pr.reject(new Error(m.error || "沙箱执行失败"));""",
"""        if (m.ok) { lastCaptured = m.captured || {}; lastVars = m.vars || null; lastItems = m.items || null; lastRefresh = !!m.refresh; lastConfig = m.config || null; }
        lastFetched = Array.isArray(m.fetched) ? m.fetched : null;
        if (lastFetched && pr.logSrc) genLogWorkerFetched(pr.logSrc, lastFetched); /* v51：Worker 取数进日志（源字段 = 本次 run 的源）。 */
        if (m.ok) pr.resolve(m.value); else pr.reject(new Error(m.error || "沙箱执行失败"));""",
        "E13d result fetched log")

    # ---- E13e: lastFetched 访问器 ----
    html = replace_once(html,
"""    lastConfig: function () { return lastConfig; } };""",
"""    lastConfig: function () { return lastConfig; },
    lastFetched: function () { return lastFetched; } }; /* v51 */""",
        "E13e lastFetched accessor")

    # ---- E14: pushLog 存源字段 ----
    html = replace_once(html,
"""  cmsLogState.logs.unshift({ id: logId, time: nowTime(), label: e.label, url: e.url, ok: e.ok, detail: e.detail, ms: e.ms || 0 });""",
"""  cmsLogState.logs.unshift({ id: logId, time: nowTime(), label: e.label, url: e.url, ok: e.ok, detail: e.detail, ms: e.ms || 0, src: e.src || "" }); /* v51：条目带源字段（过滤用）。 */""",
        "E14 pushLog src")

    # ---- E15: genLogWorkerFetched + genLogCurSrc（插在 renderLog 之前） ----
    html = replace_once(html,
"""function renderLog() {""",
"""/* v51：Worker 取数记日志——Worker 里 __syncXhr 的每条真实请求（预取表命中、hiker://page/ 子页不记，主线程预取已记过）。
   标签用源标题 + “·请求”，条目带源字段，与主线程 fetchText 包装层同一套。 */
function genLogWorkerFetched(srcId, list) {
  var src = null;
  try { src = findSource(srcId); } catch (e) {}
  var label = (src && src.title) ? (src.title + "·请求") : "请求";
  for (var i = 0; i < list.length; i++) {
    var f = list[i] || {};
    pushLog({ src: srcId, label: label, url: f.url || "", ok: !!f.ok,
      detail: f.ok ? ("HTTP " + (f.status || 200) + " · " + (f.bytes || 0) + " 字符") : (f.err || "取数失败"),
      ms: f.ms || 0 });
  }
}
/* v51：当前选中的源 id——cms.view 是最后一次切换的视图（通用源为源 id，内置为 xy/kuwo/hongguo，CMS 注册/详情页为 cms）。 */
function genLogCurSrc() {
  var v = (typeof cms !== "undefined" && cms.view) || "";
  if (v === "registry" || v === "source") return "cms";
  return v || "xy";
}
function renderLog() {""",
        "E15 log helpers")

    # ---- E16a: fetchText 包装层——默认标签 + 源字段 ----
    html = replace_once(html,
"""    : /hongguo\\.json/.test(url) ? "规则·红果" : "星芽·请求";""",
"""    : /hongguo\\.json/.test(url) ? "规则·红果" : "请求"; /* v51：默认标签不再冒充“星芽·请求”——未匹配的请求就是“请求”。 */
  var o = opts || {}; /* v51：opts.logSrc（通用引擎主线程预取传进来的源 id）。 */
  var src = "";
  if (/account\\/login|theater\\/|v3\\/search|xingya\\.json/.test(url)) src = "xy";
  else if (/shortplay\\/|mobi\\.s|kuwo\\.json/.test(url)) src = "kuwo";
  else if (/hongguoduanju\\.com|hongguo\\.json/.test(url)) src = "hongguo";
  else if (o.logSrc) { src = o.logSrc; var _gs = null; try { _gs = findSource(src); } catch (e) {} if (_gs && _gs.title) label = _gs.title + "·请求"; } /* v51：通用引擎主线程预取——源字段与标签按调用方给的 logSrc 定。 */""",
        "E16a wrapper src+label")

    # ---- E16b: 包装层两条 pushLog 带 src ----
    html = replace_once(html,
"""  return _origFetchText(url, opts).then(function (text) {
    pushLog({ label: label, url: url, ok: true, detail: "HTTP 200 · " + text.length + " 字符", ms: Date.now() - t0 });
    return text;
  }).catch(function (e) {
    pushLog({ label: label, url: url, ok: false, detail: (e && e.message ? e.message : String(e)), ms: Date.now() - t0 });
    throw e;
  });""",
"""  return _origFetchText(url, opts).then(function (text) {
    pushLog({ src: src, label: label, url: url, ok: true, detail: "HTTP 200 · " + text.length + " 字符", ms: Date.now() - t0 });
    return text;
  }).catch(function (e) {
    pushLog({ src: src, label: label, url: url, ok: false, detail: (e && e.message ? e.message : String(e)), ms: Date.now() - t0 });
    throw e;
  });""",
        "E16b wrapper pushLog src")

    # ---- E17: cmsFetchText 带 src "cms" ----
    html = replace_once(html,
"""function cmsFetchText(label, url, summarize) {
  var t0 = Date.now();
  return _origFetchText(url).then(function (text) {
    var extra = "";
    if (summarize) { try { extra = summarize(text) || ""; } catch (e) { extra = ""; } }
    pushLog({ label: label, url: url, ok: true, detail: "HTTP 200 · " + text.length + " 字符" + (extra ? " · " + extra : ""), ms: Date.now() - t0 });
    return text;
  }).catch(function (e) {
    pushLog({ label: label, url: url, ok: false, detail: (e && e.message ? e.message : String(e)), ms: Date.now() - t0 });
    throw e;
  });
}""",
"""function cmsFetchText(label, url, summarize) {
  var t0 = Date.now();
  return _origFetchText(url).then(function (text) {
    var extra = "";
    if (summarize) { try { extra = summarize(text) || ""; } catch (e) { extra = ""; } }
    pushLog({ src: "cms", label: label, url: url, ok: true, detail: "HTTP 200 · " + text.length + " 字符" + (extra ? " · " + extra : ""), ms: Date.now() - t0 });
    return text;
  }).catch(function (e) {
    pushLog({ src: "cms", label: label, url: url, ok: false, detail: (e && e.message ? e.message : String(e)), ms: Date.now() - t0 });
    throw e;
  });
}""",
        "E17 cmsFetchText src")

    # ---- E18a: cmsLogState 加 logFilter ----
    html = replace_once(html,
"""var cmsLogState = { logs: [], logOpen: true };""",
"""var cmsLogState = { logs: [], logOpen: true, logFilter: "cur" }; /* v51：日志默认按当前源过滤（"cur"）；"all" 看全部。 */""",
        "E18a logFilter state")

    # ---- E18b: renderLog 按当前源过滤 ----
    html = replace_once(html,
"""function renderLog() {
  var ol = $("logList");
  if (!ol) return;
  $("logCount").textContent = cmsLogState.logs.length + " 条";
  if (!cmsLogState.logOpen) { ol.classList.add("hidden"); $("logToggle").textContent = "展开"; return; }
  ol.classList.remove("hidden");
  $("logToggle").textContent = "收起";
  if (!cmsLogState.logs.length) { ol.innerHTML = '<li class="none">还没有请求。点任意分类或卡片，这里就会多一条。</li>'; return; }
  var html = "";
  for (var i = 0; i < cmsLogState.logs.length; i++) {
    var l = cmsLogState.logs[i];""",
"""function renderLog() {
  var ol = $("logList");
  if (!ol) return;
  /* v51：默认只显示当前选中源的请求（用户原话：用哪个网站请求 就显示哪个网站的日志）；
     logFilter "all" 时显示全部；无源字段的旧条目只在“全部”里出现。 */
  var curSrc = genLogCurSrc();
  var showAll = cmsLogState.logFilter === "all";
  var shown = cmsLogState.logs.filter(function (l) { return showAll || (l.src && l.src === curSrc); });
  var fl = $("logFilterLabel");
  if (fl) { var _fs = null; try { _fs = findSource(curSrc); } catch (e) {} fl.textContent = showAll ? "· 全部" : "· " + ((_fs && _fs.title) || curSrc); }
  var fb = $("logFilterBtn");
  if (fb) fb.textContent = showAll ? "当前源" : "全部";
  $("logCount").textContent = shown.length + " 条";
  if (!cmsLogState.logOpen) { ol.classList.add("hidden"); $("logToggle").textContent = "展开"; return; }
  ol.classList.remove("hidden");
  $("logToggle").textContent = "收起";
  if (!shown.length) { ol.innerHTML = '<li class="none">当前源还没有请求。点任意分类或卡片，这里就会多一条。</li>'; return; }
  var html = "";
  for (var i = 0; i < shown.length; i++) {
    var l = shown[i];""",
        "E18b renderLog filter")

    # ---- E18c: 日志头加过滤标签与切换按钮 ----
    html = replace_once(html,
"""    <div class="lh"><h2>请求日志 <span id="logCount">0 条</span></h2><div class="btns"><button type="button" id="logToggle">收起</button><button type="button" id="logClear">清空</button></div></div>""",
"""    <div class="lh"><h2>请求日志 <span id="logFilterLabel"></span> <span id="logCount">0 条</span></h2><div class="btns"><button type="button" id="logFilterBtn">全部</button><button type="button" id="logToggle">收起</button><button type="button" id="logClear">清空</button></div></div>""",
        "E18c log header")

    # ---- E18d: 过滤切换按钮绑定 ----
    html = replace_once(html,
"""  var lt = $("logToggle");
  if (lt) lt.addEventListener("click", function () { cmsLogState.logOpen = !cmsLogState.logOpen; renderLog(); });""",
"""  var lt = $("logToggle");
  if (lt) lt.addEventListener("click", function () { cmsLogState.logOpen = !cmsLogState.logOpen; renderLog(); });
  var lf = $("logFilterBtn"); /* v51：日志过滤切换（当前源/全部）。 */
  if (lf) lf.addEventListener("click", function () { cmsLogState.logFilter = cmsLogState.logFilter === "all" ? "cur" : "all"; renderLog(); });""",
        "E18d logFilterBtn bind")

    # ---- E18e: 切源后日志按新当前源重过滤 ----
    html = replace_once(html,
"""    if (active.kind === "generic") renderGenBrowse(active);
  }
}""",
"""    if (active.kind === "generic") renderGenBrowse(active);
  }
  renderLog(); /* v51：切源后日志按新当前源重过滤。 */
}""",
        "E18e renderLog on switch")

    # ---- E19: T8 搜完点来源卡回默认列表 ----
    html = replace_once(html,
"""  if (s.id === "hongguo") { hgShowTab(); return; }
  showView("browse"); cmsShowView(s.id);
}""",
"""  if (s.id === "hongguo") { hgShowTab(); return; }
  showView("browse"); cmsShowView(s.id);
  var st8 = null; try { st8 = genStateFor(s); } catch (e) {} /* v51 T8：搜完点来源卡回默认列表——浏览态只重渲染，isSearch 不清、搜索结果一直留着；点卡时若在搜索态，清掉并重载默认列表（非搜索态不重取，保留已加载的列表）。 */
  if (st8 && st8.isSearch) genLoadCategory(s.id, (st8.cats && st8.cats[0] && st8.cats[0].k) || "", 1, false);
}""",
        "E19 T8 srcTabClick")

    # ---- E20: 版本号 50 -> 51 ----
    m = re.search(r"PLUGIN_VERSION = \d+", html)
    if not m:
        raise SystemExit("v51 patch FAIL [E20 version]: PLUGIN_VERSION not found")
    if m.group(0) != "PLUGIN_VERSION = 50":
        raise SystemExit("v51 patch FAIL [E20 version]: base is not 50 (%s)" % m.group(0))
    html = html.replace(m.group(0), "PLUGIN_VERSION = 51", 1)

    open(HTML, "w", encoding="utf-8").write(html)

    # ---- E21: manifest sha256 + version ----
    data = open(HTML, "rb").read()
    sha = hashlib.sha256(data).hexdigest()
    man = json.load(open(MANIFEST, encoding="utf-8"))
    man["reader"]["sha256"] = sha
    man["version"] = 51
    json.dump(man, open(MANIFEST, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("v51 patched OK; sha256=%s size=%d" % (sha, len(data)))
    print("manifest version=%s sha256=%s" % (man.get("version"), man["reader"]["sha256"]))


if __name__ == "__main__":
    main()
