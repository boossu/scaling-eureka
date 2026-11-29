# -*- coding: utf-8 -*-
# v50_edit.py — 视频插件 v50：兼容醉色规则（通用引擎能力补齐）
# 基底：v49 (f1ccc9b)。只本地改文件、不提交、不推送。
# 缺口（均已在浏览器里对 v49 复现，见 ~/workspace/browser-test/v50_shims_test.mjs）：
#   G1 config 未定义 / G2 initConfig 未定义 / G3 pdfa/pdfh/pd 未定义
#   G4 :has() 返回 [""]（值错）/ G5 $.toString 语义错（返回 $ 函数源码、丢实参）
#   G6 confirm 未定义 / G7 unescape 存在（不动）/ G8 fetch 存在（不动）
#   另：主线程无 config 持久化；规则自带 input 搜索项会渲染成坏卡；
#       列表 href 是根相对地址（/video/123），不补成绝对地址则 lazyRule 取址失败。
import hashlib
import json
import re
import sys

HTML = "/home/hatch/workspace/scaling-eureka/plugin/video/video_reader.html"
MANIFEST = "/home/hatch/workspace/scaling-eureka/plugin/video/manifest.json"


def replace_once(html, old, new, label):
    n = html.count(old)
    if n != 1:
        raise SystemExit("v50 patch FAIL [%s]: anchor count=%d (want 1)" % (label, n))
    return html.replace(old, new, 1)


def replace_all(html, old, new, label, want):
    n = html.count(old)
    if n != want:
        raise SystemExit("v50 patch FAIL [%s]: anchor count=%d (want %d)" % (label, n, want))
    return html.replace(old, new)


def replace_first(html, old, new, label):
    # v49 把同一行写了两遍（$.require 行重复）；这里只替第一处。
    n = html.count(old)
    if n < 1:
        raise SystemExit("v50 patch FAIL [%s]: anchor count=%d (want >=1)" % (label, n))
    return html.replace(old, new, 1)


def main():
    html = open(HTML, encoding="utf-8").read()

    # ---- D1: __v47DomShim matchStep 支持 :has(inner) ----
    old_match = """  function matchStep(node, step) {
    if (!node.tag || node.tag === "#root") return false;
    var s = step;
    if (s === "*") return true;
    var br = s.match(/^\\[([^\\]=]+)(?:=([^\\]]+))?\\]$/);
    if (br) {
      var av = node.attrs[br[1].toLowerCase()];
      if (av === undefined) return false;
      if (br[2] !== undefined) return av === br[2].replace(/^['"]|['"]$/g, "");
      return true;
    }
    var hash = s.indexOf("#");
    var dot = s.indexOf(".");
    var cut = s.length;
    if (hash >= 0) cut = Math.min(cut, hash);
    if (dot >= 0) cut = Math.min(cut, dot);
    var tag = s.slice(0, cut);
    var id = null, cls = null;
    if (hash >= 0) id = s.slice(hash + 1).split(".")[0].split("[")[0];
    if (dot >= 0) cls = s.slice(dot + 1).split("#")[0].split("[")[0];
    if (tag && tag !== "*" && node.tag !== tag.toLowerCase()) return false;
    if (id !== null && node.attrs.id !== id) return false;
    if (cls !== null) {
      var cl = (node.attrs["class"] || "").split(/\\s+/);
      if (cl.indexOf(cls) < 0) return false;
    }
    return true;
  }"""
    new_match = """  function matchStep(node, step) {
    if (!node.tag || node.tag === "#root") return false;
    var s = step;
    /* v50：:has(inner) 伪类——先剥掉它按基选择器匹配，再要求某后代匹配 inner（如 li:has(a) 只留含 <a> 的 li）。 */
    var hasM = s.match(/:has\\(([^()]*)\\)\\s*$/);
    var hasSel = null;
    if (hasM) { hasSel = hasM[1].trim(); s = s.slice(0, hasM.index).trim(); if (!s) s = "*"; }
    var ok = false;
    if (s === "*") ok = true;
    else {
      var br = s.match(/^\\[([^\\]=]+)(?:=([^\\]]+))?\\]$/);
      if (br) {
        var av = node.attrs[br[1].toLowerCase()];
        if (av === undefined) return false;
        ok = (br[2] === undefined) ? true : (av === br[2].replace(/^['"]|['"]$/g, ""));
      } else {
        var hash = s.indexOf("#");
        var dot = s.indexOf(".");
        var cut = s.length;
        if (hash >= 0) cut = Math.min(cut, hash);
        if (dot >= 0) cut = Math.min(cut, dot);
        var tag = s.slice(0, cut);
        var id = null, cls = null;
        if (hash >= 0) id = s.slice(hash + 1).split(".")[0].split("[")[0];
        if (dot >= 0) cls = s.slice(dot + 1).split("#")[0].split("[")[0];
        if (tag && tag !== "*" && node.tag !== tag.toLowerCase()) return false;
        if (id !== null && node.attrs.id !== id) return false;
        if (cls !== null) {
          var cl = (node.attrs["class"] || "").split(/\\s+/);
          if (cl.indexOf(cls) < 0) return false;
        }
        ok = true;
      }
    }
    if (!ok) return false;
    if (hasSel) {
      var ds = descendants(node, []);
      for (var hi = 0; hi < ds.length; hi++) if (matchStep(ds[hi], hasSel)) return true;
      return false;
    }
    return true;
  }"""
    html = replace_once(html, old_match, new_match, "D1 matchStep :has")

    # ---- D2: isTerminal 里 :has() 步是匹配步，不是裸词终点 ----
    old_term = """  function isTerminal(step) {
    if (step === "Text") return "text";"""
    new_term = """  function isTerminal(step) {
    if (step === "Text") return "text";
    if (step.indexOf(":has(") >= 0) return null; /* v50：带 :has() 的步是匹配步，不是裸词终点（否则 runChain 会把它当属性名）。 */"""
    html = replace_once(html, old_term, new_term, "D2 isTerminal :has")

    # ---- D3: Worker 里加 __config 声明 ----
    old_vars = '    "var __vars = {};",'
    new_vars = ('    "var __vars = {};",\n'
                '    "var __config = {}; /* v50：Hiker config（initConfig 写入，规则读 config.host 等；主线程按源隔离持久化）。 */",')
    html = replace_once(html, old_vars, new_vars, "D3 __config decl")

    # ---- D4: Worker 里加 initConfig / config / confirm ----
    old_setvar = '    "function setVar(k, v) { __vars[k] = v; }",'
    new_setvar = ('    "function setVar(k, v) { __vars[k] = v; }",\n'
                  '    "function initConfig(o) { /* v50：Hiker initConfig——对象合并进 __config（config 与 __config 是同一对象，规则随后读 config.host 即最新值）。 */",\n'
                  '    "  if (o && typeof o === \\"object\\") { for (var k in o) { try { __config[k] = o[k]; } catch (e) {} } }",\n'
                  '    "}",\n'
                  '    "var config = __config; /* v50：Hiker config 全局。 */",\n'
                  '    "function confirm(o) { /* v50：Hiker confirm——Worker 里无界面，只记控制台、不阻塞规则继续跑；confirm/cancel 回调（$.toString 串）不执行。 */",\n'
                  '    "  try { console.log(\\"[rule confirm]\\", (o && o.title ? String(o.title) : \\"\\"), (o && o.content ? String(o.content) : \\"\\")); } catch (e) {}",\n'
                  '    "}",')
    html = replace_once(html, old_setvar, new_setvar, "D4 initConfig/config/confirm")

    # ---- D5: onmessage 里 config 随 run 重置（清键+拷贝，保持同一对象） ----
    old_onmsg = '    "  __vars = m.vars || {};",'
    new_onmsg = ('    "  __vars = m.vars || {};",\n'
                 '    "  for (var __ck in __config) delete __config[__ck]; /* v50：config 随 run 重置（与 __vars 同款，主线程经 ctx.config 传入）；不清会串源。对象本身不换，config 仍指向它。 */",\n'
                 '    "  var __cfg0 = (m.ctx && m.ctx.config) || {}; for (var __ck2 in __cfg0) { try { __config[__ck2] = __cfg0[__ck2]; } catch (e) {} }",')
    html = replace_once(html, old_onmsg, new_onmsg, "D5 onmessage config reset")

    # ---- D6: 三处成功 result 带上 config ----
    old_sr1 = '    "  self.postMessage({ type: \\"result\\", id: __runId, ok: true, value: (v === undefined ? null : v), captured: __captured, vars: __vars, items: __items, refresh: __refresh });",'
    new_sr1 = '    "  self.postMessage({ type: \\"result\\", id: __runId, ok: true, value: (v === undefined ? null : v), captured: __captured, vars: __vars, items: __items, config: __config, refresh: __refresh });",'
    html = replace_once(html, old_sr1, new_sr1, "D6a setResult config")
    old_sr2 = '    "        self.postMessage({ type: \\"result\\", id: m.id, ok: true, value: (v === undefined ? null : v), captured: __captured, vars: __vars, items: __items, refresh: __refresh });",'
    new_sr2 = '    "        self.postMessage({ type: \\"result\\", id: m.id, ok: true, value: (v === undefined ? null : v), captured: __captured, vars: __vars, items: __items, config: __config, refresh: __refresh });",'
    html = replace_once(html, old_sr2, new_sr2, "D6b promise result config")
    old_sr3 = '    "      self.postMessage({ type: \\"result\\", id: m.id, ok: true, value: (r === undefined ? null : r), captured: __captured, vars: __vars, items: __items, refresh: __refresh });",'
    new_sr3 = '    "      self.postMessage({ type: \\"result\\", id: m.id, ok: true, value: (r === undefined ? null : r), captured: __captured, vars: __vars, items: __items, config: __config, refresh: __refresh });",'
    html = replace_once(html, old_sr3, new_sr3, "D6c sync result config")

    # ---- D7: $.toString（只替第一处 $.require 行，v49 有两处相同行） ----
    old_req = '    "$.require = function (name) { return __requirePage(name); }; /* v49：Hiker $.require(name)——加载规则自有 pages 里的子页当模块（不走 $() 选择器）。 */",'
    new_req = (old_req + '\n'
               '    "$.toString = function (fn, arg) { /* v50：Hiker $.toString(fn, arg)——函数源码 + 实参序列化成串（供搜索输入项 url 与 confirm 回调用；插件不执行它，只保证规则不报错、串里带上实参）。 */",\n'
               '    "  var src = \\"\\"; try { src = String(fn); } catch (e) {} var s = \\"@toString:\\" + src; if (arg !== undefined) { try { s += \\"@arg:\\" + JSON.stringify(arg); } catch (e) {} } return s;",\n'
               '    "};",')
    html = replace_first(html, old_req, new_req, "D7 $.toString")

    # ---- D8: Worker blob 追加 pdfa/pdfh/pd 别名 ----
    old_blob = 'var parseDomForHtml = __dom47.parseDomForHtml;'
    new_blob = ('var parseDomForHtml = __dom47.parseDomForHtml;\\n'
                'var pdfa = __dom47.parseDomForArray;\\n'
                'var pdfh = __dom47.parseDomForHtml;\\n'
                'var pd = __dom47.parseDomForHtml; /* v50：Hiker pdfa/pdfh/pd——pdfa 取数组，pdfh/pd 取首个（HTML 或属性值，与 parseDomForHtml 同款）。 */')
    html = replace_once(html, old_blob, new_blob, "D8 pdfa/pdfh/pd aliases")

    # ---- D9: 主线程 genConfig 持久化（与 genItems 同款） ----
    old_saveitems = """function genSaveItems(srcId, items) {
  try {
    if (typeof window.localStorage === "undefined") return;
    window.localStorage.setItem(genItemsKey(srcId), JSON.stringify(items || {}));
  } catch (e) {}
}"""
    new_saveitems = old_saveitems + """
/* v50：通用源的 config（initConfig 写入，如 host）。按源隔离，存 localStorage，
   键 genConfig:<srcId>，与 genItems:<srcId> 同款；存储不可用时只存内存。 */
function genConfigKey(srcId) { return "genConfig:" + srcId; }
function genLoadConfig(srcId) {
  try {
    if (typeof window.localStorage === "undefined") return {};
    var s = window.localStorage.getItem(genConfigKey(srcId));
    if (!s) return {};
    var o = JSON.parse(s);
    return (o && typeof o === "object") ? o : {};
  } catch (e) { return {}; }
}
function genSaveConfig(srcId, config) {
  try {
    if (typeof window.localStorage === "undefined") return;
    window.localStorage.setItem(genConfigKey(srcId), JSON.stringify(config || {}));
  } catch (e) {}
}"""
    html = replace_once(html, old_saveitems, new_saveitems, "D9 genConfig helpers")

    # ---- D10: genStateFor 初始化 st.config ----
    old_state = "      items: genLoadItems(src.id), preRuleDone: false, preRulePromise: null /* v36 P3 */"
    new_state = "      items: genLoadItems(src.id), config: genLoadConfig(src.id), preRuleDone: false, preRulePromise: null /* v36 P3 */"
    html = replace_once(html, old_state, new_state, "D10 st.config init")

    # ---- D11: HikerSandbox lastConfig ----
    old_lc1 = "  var lastCaptured = {}, lastVars = null, lastItems = null, lastRefresh = false; /* v36 P3 */"
    new_lc1 = "  var lastCaptured = {}, lastVars = null, lastItems = null, lastRefresh = false, lastConfig = null; /* v36 P3 */"
    html = replace_once(html, old_lc1, new_lc1, "D11a lastConfig var")
    old_lc2 = "    lastCaptured = {}; lastVars = null; lastItems = null; lastRefresh = false;"
    new_lc2 = "    lastCaptured = {}; lastVars = null; lastItems = null; lastRefresh = false; lastConfig = null;"
    html = replace_once(html, old_lc2, new_lc2, "D11b run() clear lastConfig")
    old_lc3 = "        if (m.ok) { lastCaptured = m.captured || {}; lastVars = m.vars || null; lastItems = m.items || null; lastRefresh = !!m.refresh; }"
    new_lc3 = "        if (m.ok) { lastCaptured = m.captured || {}; lastVars = m.vars || null; lastItems = m.items || null; lastRefresh = !!m.refresh; lastConfig = m.config || null; }"
    html = replace_once(html, old_lc3, new_lc3, "D11c result lastConfig")
    old_lc4 = "    lastRefresh: function () { return lastRefresh; } };"
    new_lc4 = "    lastRefresh: function () { return lastRefresh; },\n    lastConfig: function () { return lastConfig; } };"
    html = replace_once(html, old_lc4, new_lc4, "D11d lastConfig accessor")

    # ---- D12: genRunPreRule ctx 带 config + 读回 ----
    old_pre = """  return HikerSandbox.run(code, st.vars, 30000, {
    MY_URL: "", MY_PAGE: 1, KEY: "", resCode: "", MY_RULE: rc.MY_RULE, MY_KEY: "", pages: rc.pages,
    items: st.items || {}, params: {}
  }).then(function () {
    var lv = HikerSandbox.lastVars();
    if (lv) st.vars = lv;
    var li = HikerSandbox.lastItems();
    if (li) { st.items = li; genSaveItems(st.src.id, li); }"""
    new_pre = """  return HikerSandbox.run(code, st.vars, 30000, {
    MY_URL: "", MY_PAGE: 1, KEY: "", resCode: "", MY_RULE: rc.MY_RULE, MY_KEY: "", pages: rc.pages,
    items: st.items || {}, config: st.config || {}, params: {}
  }).then(function () {
    var lv = HikerSandbox.lastVars();
    if (lv) st.vars = lv;
    var li = HikerSandbox.lastItems();
    if (li) { st.items = li; genSaveItems(st.src.id, li); }
    var lcfg = HikerSandbox.lastConfig();
    if (lcfg) { st.config = lcfg; genSaveConfig(st.src.id, lcfg); } /* v50：preRule 的 initConfig 写回 */"""
    html = replace_once(html, old_pre, new_pre, "D12 preRule config")

    # ---- D13: genRunJs ctx 带 config + 读回 ----
    old_js = """    return HikerSandbox.run(code, st.vars, 30000, {
      MY_URL: url, MY_PAGE: ctx.page || 1, KEY: ctx.key || "", resCode: resCode,
      MY_RULE: rc.MY_RULE, MY_KEY: ctx.key || "", pages: rc.pages,
      items: st.items || {}, params: ctx.params || {}
    });"""
    new_js = """    return HikerSandbox.run(code, st.vars, 30000, {
      MY_URL: url, MY_PAGE: ctx.page || 1, KEY: ctx.key || "", resCode: resCode,
      MY_RULE: rc.MY_RULE, MY_KEY: ctx.key || "", pages: rc.pages,
      items: st.items || {}, config: st.config || {}, params: ctx.params || {}
    });"""
    html = replace_once(html, old_js, new_js, "D13a genRunJs ctx config")
    old_js2 = """    var li = HikerSandbox.lastItems();
    if (li) { st.items = li; genSaveItems(st.src.id, li); }
    var lc = HikerSandbox.lastCaptured();
    if (lc) genMergeCaptured(st, lc);
    if (value === null || value === undefined) {"""
    new_js2 = """    var li = HikerSandbox.lastItems();
    if (li) { st.items = li; genSaveItems(st.src.id, li); }
    var lcfg = HikerSandbox.lastConfig();
    if (lcfg) { st.config = lcfg; genSaveConfig(st.src.id, lcfg); } /* v50：run 里的 initConfig 写回 */
    var lc = HikerSandbox.lastCaptured();
    if (lc) genMergeCaptured(st, lc);
    if (value === null || value === undefined) {"""
    html = replace_once(html, old_js2, new_js2, "D13b genRunJs readback")

    # ---- D14: ilr 分支 ctx 带 config + 读回 ----
    old_ilr = """      return HikerSandbox.run(ilr, st.vars, 30000, {
        MY_URL: "", MY_PAGE: 1, KEY: "", input: "", resCode: "", syncFetch: {},
        MY_RULE: rc7.MY_RULE, MY_KEY: "", pages: rc7.pages,
        items: st.items || {}, params: {}
      });"""
    new_ilr = """      return HikerSandbox.run(ilr, st.vars, 30000, {
        MY_URL: "", MY_PAGE: 1, KEY: "", input: "", resCode: "", syncFetch: {},
        MY_RULE: rc7.MY_RULE, MY_KEY: "", pages: rc7.pages,
        items: st.items || {}, config: st.config || {}, params: {}
      });"""
    html = replace_once(html, old_ilr, new_ilr, "D14a ilr ctx config")
    old_ilr2 = """      var li7 = HikerSandbox.lastItems();
      if (li7) { st.items = li7; genSaveItems(st.src.id, li7); }"""
    new_ilr2 = """      var li7 = HikerSandbox.lastItems();
      if (li7) { st.items = li7; genSaveItems(st.src.id, li7); }
      var lcfg7 = HikerSandbox.lastConfig();
      if (lcfg7) { st.config = lcfg7; genSaveConfig(st.src.id, lcfg7); } /* v50 */"""
    html = replace_once(html, old_ilr2, new_ilr2, "D14b ilr readback")

    # ---- D15: genRunLazy 两分支 ctx 带 config + 读回 ----
    old_lz1 = """    return HikerSandbox.run(genInvokeCapSrc(cap), st.vars, 30000, {
      MY_URL: "", MY_PAGE: 1, KEY: "", input: (cap && cap.sel) || "", resCode: "", syncFetch: {}, /* v47：$(x).lazyRule 的 input 就是 x（Hiker 语义），裸 [LAZY:n] 卡靠它取房间号；有基地址的集数路不受影响（另分支）。 */
      MY_RULE: rc.MY_RULE, MY_KEY: "", pages: rc.pages,
      items: st.items || {}, params: {}
    }).then(function (value) {
      var lv0 = HikerSandbox.lastVars();
      if (lv0) st.vars = lv0;
      var li0 = HikerSandbox.lastItems();
      if (li0) { st.items = li0; genSaveItems(st.src.id, li0); }"""
    new_lz1 = """    return HikerSandbox.run(genInvokeCapSrc(cap), st.vars, 30000, {
      MY_URL: "", MY_PAGE: 1, KEY: "", input: (cap && cap.sel) || "", resCode: "", syncFetch: {}, /* v47：$(x).lazyRule 的 input 就是 x（Hiker 语义），裸 [LAZY:n] 卡靠它取房间号；有基地址的集数路不受影响（另分支）。 */
      MY_RULE: rc.MY_RULE, MY_KEY: "", pages: rc.pages,
      items: st.items || {}, config: st.config || {}, params: {}
    }).then(function (value) {
      var lv0 = HikerSandbox.lastVars();
      if (lv0) st.vars = lv0;
      var li0 = HikerSandbox.lastItems();
      if (li0) { st.items = li0; genSaveItems(st.src.id, li0); }
      var lcfg0 = HikerSandbox.lastConfig();
      if (lcfg0) { st.config = lcfg0; genSaveConfig(st.src.id, lcfg0); } /* v50 */"""
    html = replace_once(html, old_lz1, new_lz1, "D15a lazy no-base config")
    old_lz2 = """    return HikerSandbox.run(genInvokeCapSrc(cap), st.vars, 30000, {
      MY_URL: baseUrl, MY_PAGE: 1, KEY: "", input: baseUrl, resCode: pre.text, syncFetch: syncFetch,
      MY_RULE: rc.MY_RULE, MY_KEY: "", pages: rc.pages,
      items: st.items || {}, params: genParamsOf(baseUrl)
    }).then(function (value) {
      var lv = HikerSandbox.lastVars();
      if (lv) st.vars = lv;
      var li = HikerSandbox.lastItems();
      if (li) { st.items = li; genSaveItems(st.src.id, li); }"""
    new_lz2 = """    return HikerSandbox.run(genInvokeCapSrc(cap), st.vars, 30000, {
      MY_URL: baseUrl, MY_PAGE: 1, KEY: "", input: baseUrl, resCode: pre.text, syncFetch: syncFetch,
      MY_RULE: rc.MY_RULE, MY_KEY: "", pages: rc.pages,
      items: st.items || {}, config: st.config || {}, params: genParamsOf(baseUrl)
    }).then(function (value) {
      var lv = HikerSandbox.lastVars();
      if (lv) st.vars = lv;
      var li = HikerSandbox.lastItems();
      if (li) { st.items = li; genSaveItems(st.src.id, li); }
      var lcfg = HikerSandbox.lastConfig();
      if (lcfg) { st.config = lcfg; genSaveConfig(st.src.id, lcfg); } /* v50 */"""
    html = replace_once(html, old_lz2, new_lz2, "D15b lazy base config")

    # ---- D16: genAbsUrl（相对地址按列表页补绝对） ----
    old_marker = """function genMarkerOf(url) {
  var u = String(url || "");
  var m = u.match(/\\[(RULE|LAZY):(\\d+)\\]/);
  if (!m) return null;
  return { kind: m[1], id: m[2], base: u.replace(m[0], "") };
}"""
    new_marker = old_marker + """
/* v50：相对地址按出它的列表页补成绝对地址（规则常回 /video/123 这类根相对 href；
   不补则 lazyRule 的 request(input) 与预取都解析到插件页/Worker 上、取不到数）。
   只动相对地址；绝对地址、hiker://、toast:// 与 [RULE:n]/[LAZY:n] 标记原样保留。 */
function genAbsUrl(ref, base) {
  var u = String(ref || "");
  if (!u || !base) return u;
  var mk = genMarkerOf(u);
  var core = mk ? mk.base : u;
  if (/^(https?:\\/\\/|hiker:\\/\\/|toast:\\/\\/|javascript:|data:|#)/i.test(core) || core.indexOf("@") === 0) return u;
  try {
    var abs = new URL(core, String(base)).toString();
    if (mk) return abs + "[" + mk.kind + ":" + mk.id + "]";
    return abs;
  } catch (e) { return u; }
}"""
    html = replace_once(html, old_marker, new_marker, "D16 genAbsUrl")

    # ---- D17: 两处卡列表循环——滤 input 项 + 相对地址补绝对 ----
    old_loop = "    for (var j = 0; j < value.length; j++) { var c = genNormCard(value[j]); if (c) cards.push(c); }"
    new_loop = ("    for (var j = 0; j < value.length; j++) { var vo50 = value[j]; "
                "if (vo50 && typeof vo50 === \"object\" && vo50.col_type === \"input\") continue; /* v50：规则自带的搜索输入项不渲染成卡——插件自有搜索框（有 search_url + searchFind 时显示）已覆盖它。 */ "
                "var c = genNormCard(vo50); if (c) { c.ref = genAbsUrl(c.ref, url); cards.push(c); } }")
    html = replace_all(html, old_loop, new_loop, "D17 input filter + abs url", 2)

    # ---- D18: 版本号 ----
    old_ver = None
    m = re.search(r"PLUGIN_VERSION = \d+", html)
    if not m:
        raise SystemExit("v50 patch FAIL [D18 version]: PLUGIN_VERSION not found")
    if m.group(0) != "PLUGIN_VERSION = 49":
        raise SystemExit("v50 patch FAIL [D18 version]: base is not 49 (%s)" % m.group(0))
    html = html.replace(m.group(0), "PLUGIN_VERSION = 50", 1)

    open(HTML, "w", encoding="utf-8").write(html)

    # ---- D19: manifest sha256 + version ----
    data = open(HTML, "rb").read()
    sha = hashlib.sha256(data).hexdigest()
    man = json.load(open(MANIFEST, encoding="utf-8"))
    man["reader"]["sha256"] = sha
    man["version"] = 50
    json.dump(man, open(MANIFEST, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("v50 patched OK; sha256=%s size=%d" % (sha, len(data)))
    print("manifest version=%s sha256=%s" % (man.get("version"), man["reader"]["sha256"]))


if __name__ == "__main__":
    main()
