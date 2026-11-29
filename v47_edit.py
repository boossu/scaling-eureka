#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v47：视频插件支持虎牙直播（推送）规则（type live）。
通用修法，不写源名/域名分支。只本地提交不推送。
- 沙箱补全局：PC_UA / MOBILE_UA / base64Decode / md5(string->hex) /
  parseDomForArray / parseDomForHtml（&& 链式选择，轻量 HTML 解析）/
  setHomeResult / setSearchResult（{data:[...]} 拆包）。
- 请求后缀 {K@V;K2@V2} 回落解析（主线程 parseGenReqSuffix + Worker __parseSuffix）。
- Worker fetchText 支持 {withHeaders:true}（{headers, body} JSON 串，location 取最终地址）；
  __syncXhr 改回 {text, url, headers}。
- genRunLazy 无基地址分支：input 取 cap.sel（$(x).lazyRule 的 input 就是 x）。
- genOpenCard：内联 @lazyRule=.js: 地址走沙箱跑代码（分类/推送开关 chips）；
  [LAZY:n] 分支分流——直播 JSON / 媒体直链直接进播放器，hiker://page/push? 只提示。
- 播放：genLiveHlsTwin（FLV 直链 -> HLS 孪生地址：host .flv.->.hls. + 扩展 .flv->.m3u8，
  实测只换扩展名回 403，host+扩展一起换才出流）+ genPlayLive（单集详情直接进播放器）。
- 导入已放行：validateVideoRule 不查 type（已核对），不用改。
md5 与 DOM 垫片从 ~/workspace/browser-test/v47_shims_test.js 原样抽取
（已用 Node 对 crypto 校验 md5 向量 + 真实虎牙 wsSecret 输入，
真实 huya.com/g/ 页解析出 378 分类、首项 英雄联盟/gid 1）。
"""
import hashlib
import json
import os
import re
import subprocess
import sys

REPO = os.path.dirname(os.path.abspath(__file__))
HTML = os.path.join(REPO, "plugin", "video", "video_reader.html")
MANIFEST = os.path.join(REPO, "plugin", "video", "manifest.json")
SHIM_SRC = os.path.expanduser("~/workspace/browser-test/v47_shims_test.js")


def extract_fn(src, signature):
    """从源码里按签名抽一个顶层函数定义（跳过字符串/注释计大括号）。"""
    i = src.index(signature)
    j = src.index("{", i)
    depth = 0
    k = j
    n = len(src)
    while k < n:
        c = src[k]
        if c == "/" and k + 1 < n and src[k + 1] == "/":
            k = src.index("\n", k)
            continue
        if c == "/" and k + 1 < n and src[k + 1] == "*":
            k = src.index("*/", k + 2) + 2
            continue
        if c in ("'", '"', "`"):
            q = c
            k += 1
            while k < n and src[k] != q:
                if src[k] == "\\":
                    k += 1
                k += 1
            k += 1
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return src[i:k + 1]
        k += 1
    raise ValueError("brace match failed for " + signature)


def replace_once(text, old, new, name):
    n = text.count(old)
    if n != 1:
        raise SystemExit("FAIL %s: anchor occurs %d times (want 1)" % (name, n))
    return text.replace(old, new)


def main():
    shim = open(SHIM_SRC, encoding="utf-8").read()
    md5_fn = extract_fn(shim, "function __v47md5hex(input) {")
    dom_fn = extract_fn(shim, "function __v47DomShim() {")
    assert "Node self-test" not in md5_fn and "Node self-test" not in dom_fn

    html = open(HTML, encoding="utf-8").read()

    # R1：主线程垫片定义（__v36PackagesShim 之前；.toString() 拼进 Worker 用）。
    html = replace_once(html,
        "function __v36PackagesShim() {",
        "/* v47：直播支持——Hiker md5（string/Uint8Array 入、hex 串出；主线程的 md5 是 bytes→bytes，\n"
        "   规则要 string→hex，另写自包含实现；向量已对 Node crypto 校验）与轻量 HTML 解析\n"
        "   （parseDomForArray/parseDomForHtml，&& 链式选择，Worker 里无 DOMParser；\n"
        "   解析真实 huya.com/g/ 得 378 分类、首项 英雄联盟/gid 1）。定义在主线程、拼进 Worker。 */\n"
        + md5_fn + "\n\n" + dom_fn + "\n\n"
        "function __v36PackagesShim() {",
        "R1 shim defs")

    # R2：Worker blob 拼入 md5 + parseDom 垫片。
    html = replace_once(html,
        'var blob = new Blob([WORKER_SRC + "\\nvar Packages = (" + __v36PackagesShim.toString() + ")();"], { type: "text/javascript" }); /* v36 P3：Packages 垫片（同步 AES-GCM）拼进 Worker。 */',
        'var blob = new Blob([WORKER_SRC + "\\nvar Packages = (" + __v36PackagesShim.toString() + ")();\\nvar md5 = (" + __v47md5hex.toString() + ");\\nvar __dom47 = (" + __v47DomShim.toString() + ")();\\nvar parseDomForArray = __dom47.parseDomForArray;\\nvar parseDomForHtml = __dom47.parseDomForHtml;"], { type: "text/javascript" }); /* v36 P3：Packages 垫片（同步 AES-GCM）拼进 Worker。v47：md5 + parseDom 垫片同款拼入。 */',
        "R2 worker blob")

    # R3：WORKER_SRC 追加 PC_UA / MOBILE_UA / base64Decode / setHomeResult / setSearchResult。
    html = replace_once(html,
        '    "  self.postMessage({ type: \\"result\\", id: __runId, ok: true, value: (v === undefined ? null : v), captured: __captured, vars: __vars, items: __items, refresh: __refresh });",\n'
        '    "}",',
        '    "  self.postMessage({ type: \\"result\\", id: __runId, ok: true, value: (v === undefined ? null : v), captured: __captured, vars: __vars, items: __items, refresh: __refresh });",\n'
        '    "}",\n'
        '    "var PC_UA = \\"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36\\"; /* v47：Hiker 桌面 UA 常量。注：User-Agent 是浏览器禁设头，setRequestHeader 会被静默忽略，实际发出的是浏览器默认 UA；这里只保证名字存在、规则不报错。 */",\n'
        '    "var MOBILE_UA = \\"Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36\\"; /* v47：Hiker 移动 UA 常量（同 PC_UA 说明）。 */",\n'
        '    "function base64Decode(s) { /* v47：Hiker base64 解码（UTF-8 字符串）。 */",\n'
        '    "  var bin = atob(String(s == null ? \\"\\" : s).replace(/\\\\s/g, \\"\\"));",\n'
        '    "  var bytes = new Uint8Array(bin.length);",\n'
        '    "  for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);",\n'
        '    "  try { return decodeURIComponent(Array.prototype.map.call(bytes, function (b) { return \\"%\\" + (\\"0\\" + b.toString(16)).slice(-2); }).join(\\"\\")); } catch (e) { return bin; }",\n'
        '    "}",\n'
        '    "function setHomeResult(v) { /* v47：Hiker 首页结果——{data:[...]} 拆包成数组，与 setResult 同款处理。 */",\n'
        '    "  setResult(v && v.data !== undefined ? v.data : v);",\n'
        '    "}",\n'
        '    "function setSearchResult(v) { /* v47：Hiker 搜索结果（同 setHomeResult）。 */",\n'
        '    "  setResult(v && v.data !== undefined ? v.data : v);",\n'
        '    "}",',
        "R3 worker globals")

    # R4：Worker __parseSuffix——{K@V;K2@V2} 回落解析。
    html = replace_once(html,
        '    "    var j;",\n'
        '    "    try { j = JSON.parse(jsonPart); } catch (e) { throw new Error(\\"请求后缀 JSON 解析失败：\\" + (e.message || String(e))); }",',
        '    "    var j = null, kvOk = false;",\n'
        '    "    try { j = JSON.parse(jsonPart); } catch (e) { /* v47：Hiker 的 {K@V;K2@V2} 头写法（不是 JSON，如 search_url 的 {User-Agent@...}）——按首个 @ 分键值、; 分隔回落解析。 */",\n'
        '    "      var jp = jsonPart.trim();",\n'
        '    "      if (jp.charAt(0) === \\"{\\" && jp.charAt(jp.length - 1) === \\"}\\") {",\n'
        '    "        var hdrs = {};",\n'
        '    "        var parts = jp.slice(1, -1).split(\\";\\");",\n'
        '    "        for (var hi = 0; hi < parts.length; hi++) { var at = parts[hi].indexOf(\\"@\\"); if (at > 0) hdrs[parts[hi].slice(0, at).trim()] = parts[hi].slice(at + 1); }",\n'
        '    "        if (Object.keys(hdrs).length > 0) { opts.headers = hdrs; kvOk = true; }",\n'
        '    "      }",\n'
        '    "      if (!kvOk) throw new Error(\\"请求后缀 JSON 解析失败：\\" + (e.message || String(e)));",\n'
        '    "    }",',
        "R4 worker __parseSuffix")

    # R5：主线程 parseGenReqSuffix——同款回落解析。
    html = replace_once(html,
        '  if (jsonPart) {\n'
        '    var j;\n'
        '    try { j = JSON.parse(jsonPart); } catch (e) { throw new Error("请求后缀 JSON 解析失败：" + (e.message || String(e))); }\n',
        '  if (jsonPart) {\n'
        '    var j = null, kvOk = false;\n'
        '    try { j = JSON.parse(jsonPart); } catch (e) { /* v47：Hiker 的 {K@V;K2@V2} 头写法（不是 JSON，如 search_url 的 {User-Agent@...}）——按首个 @ 分键值、; 分隔回落解析。 */\n'
        '      var jp = jsonPart.trim();\n'
        '      if (jp.charAt(0) === "{" && jp.charAt(jp.length - 1) === "}") {\n'
        '        var hdrs = {};\n'
        '        var parts = jp.slice(1, -1).split(";");\n'
        '        for (var hi = 0; hi < parts.length; hi++) { var at = parts[hi].indexOf("@"); if (at > 0) hdrs[parts[hi].slice(0, at).trim()] = parts[hi].slice(at + 1); }\n'
        '        if (Object.keys(hdrs).length > 0) { opts.headers = hdrs; kvOk = true; }\n'
        '      }\n'
        '      if (!kvOk) throw new Error("请求后缀 JSON 解析失败：" + (e.message || String(e)));\n'
        '    }\n',
        "R5 main parseGenReqSuffix")

    # R6：__syncXhr 返回 {text, url, headers}（url 是最终地址 responseURL）。
    html = replace_once(html,
        '    "function __syncXhr(method, url, headers, body) { /* v36 P3：Worker 里同步 XHR（主线程禁同步、Worker 允许）。 */",',
        '    "function __syncXhr(method, url, headers, body) { /* v36 P3：Worker 里同步 XHR（主线程禁同步、Worker 允许）。v47：返回 {text, url, headers}（url 是最终地址 responseURL，供 withHeaders 取 location）。 */",',
        "R6a __syncXhr comment")
    html = replace_once(html,
        '    "  if (xhr.status < 200 || xhr.status >= 300) throw new Error(\\"HTTP \\" + xhr.status);",\n'
        '    "  return xhr.responseText;",\n'
        '    "}",',
        '    "  if (xhr.status < 200 || xhr.status >= 300) throw new Error(\\"HTTP \\" + xhr.status);",\n'
        '    "  var hdrs = {}; /* v47：响应头收进 {小写名:[值]}（供 withHeaders 取 location）。 */",\n'
        '    "  try { var rawH = xhr.getAllResponseHeaders() || \\"\\"; var lines = rawH.split(/\\\\r?\\\\n/); for (var hi = 0; hi < lines.length; hi++) { var ci = lines[hi].indexOf(\\":\\"); if (ci > 0) { var hk = lines[hi].slice(0, ci).trim().toLowerCase(); var hv = lines[hi].slice(ci + 1).trim(); if (hk) hdrs[hk] = [hv]; } } } catch (e) {}",\n'
        '    "  return { text: xhr.responseText, url: xhr.responseURL || url, headers: hdrs };",\n'
        '    "}",',
        "R6b __syncXhr return")

    # R7：fetchText 支持 {withHeaders:true}。
    html = replace_once(html,
        '    "  return __syncThenable(__syncXhr(method, p.url, headers, body));",',
        '    "  var xr = __syncXhr(method, p.url, headers, body);",\n'
        '    "  if (o.withHeaders) { /* v47：Hiker request({withHeaders:true})——返回 {headers, body} 的 JSON 串；同步 XHR 拦不住重定向，改用最终地址 responseURL 充 location（规则要的就是跳转后的真实地址）；redirect:false 同样无法由同步 XHR 兑现，见上。 */",\n'
        '    "    var hm = {}; for (var hk2 in xr.headers) hm[hk2] = xr.headers[hk2];",\n'
        '    "    if (xr.url && xr.url !== p.url) hm.location = [xr.url];",\n'
        '    "    return __syncThenable(JSON.stringify({ headers: hm, body: xr.text }));",\n'
        '    "  }",\n'
        '    "  return __syncThenable(xr.text);",',
        "R7 fetchText withHeaders")

    # R8：genRunLazy 无基地址分支——input 取 cap.sel（$(x).lazyRule 的 input 就是 x）。
    html = replace_once(html,
        '      MY_URL: "", MY_PAGE: 1, KEY: "", input: "", resCode: "", syncFetch: {},',
        '      MY_URL: "", MY_PAGE: 1, KEY: "", input: (cap && cap.sel) || "", resCode: "", syncFetch: {}, /* v47：$(x).lazyRule 的 input 就是 x（Hiker 语义），裸 [LAZY:n] 卡靠它取房间号；有基地址的集数路不受影响（另分支）。 */',
        "R8 genRunLazy input")

    # R9：新辅助函数（genInlineLazyOf / genParseLiveResult / genLiveHlsTwin / genPlayLive）。
    html = replace_once(html,
        "function genExtractMediaUrl(s) {",
        "/* v47：Hiker 内联 lazyRule 地址（hiker://empty@lazyRule=.js:<code>）——规则把切换逻辑直接写进 URL 里\n"
        "   （如分类/推送开关 chips），不是 [LAZY:n] 捕获。返回代码串，无匹配返回 null。 */\n"
        "function genInlineLazyOf(url) {\n"
        "  var m = String(url || \"\").match(/@lazyRule=(?:\\.js:)?([\\s\\S]*)$/);\n"
        "  return m ? m[1] : null;\n"
        "}\n"
        "/* v47：lazyRule 算出的直播结果解析。直播 JSON（Hiker 直播推送形态 {name, urls:[...]}）或媒体直链\n"
        "   （m3u8/flv/mp4…）返回 {name, urls, pic}；其余返回 null。 */\n"
        "function genParseLiveResult(v) {\n"
        "  if (typeof v !== \"string\") return null;\n"
        "  var t = v.trim();\n"
        "  if (t.charAt(0) === \"{\") {\n"
        "    try {\n"
        "      var o = JSON.parse(t);\n"
        "      if (o && Array.isArray(o.urls) && o.urls.length) return { name: o.name || \"\", urls: o.urls, pic: o.pic || \"\" };\n"
        "    } catch (e) {}\n"
        "  }\n"
        "  if (/^https?:\\/\\//i.test(t) && /\\.(m3u8|flv|mp4|mov|mkv|webm)([?#]|$)/i.test(t)) return { name: \"\", urls: [t], pic: \"\" };\n"
        "  return null;\n"
        "}\n"
        "/* v47：FLV 直链的 HLS 孪生地址——getRealUrl 把 m3u8 转成 flv 时同时改了 host（hs.hls→hs.flv）与扩展名；\n"
        "   播之前按原路换回去（host .flv.→.hls.、扩展 .flv→.m3u8），走现有 HLS 路。实测：只换扩展名回 403，\n"
        "   host+扩展一起换才出流。 */\n"
        "function genLiveHlsTwin(u) {\n"
        "  var s = String(u || \"\");\n"
        "  if (!/\\.flv([?#]|$)/i.test(s)) return \"\";\n"
        "  var hls = s.replace(/\\.flv\\./i, \".hls.\").replace(/\\.flv([?#]|$)/i, \".m3u8$1\");\n"
        "  return hls === s ? \"\" : hls;\n"
        "}\n"
        "/* v47：播一条直播（单集详情，不进详情页，直接进播放器）。 */\n"
        "function genPlayLive(src, st, card, live) {\n"
        "  var raw = live.urls[0];\n"
        "  var play = genLiveHlsTwin(raw) || raw;\n"
        "  var title = live.name || (card && card.title) || \"直播\";\n"
        "  currentDetail = { title: title, cover: live.pic || (card && card.cover) || \"\", intro: \"\", episodes: [{ num: 1, url: play, seconds: 0 }], generic: true, genSrc: src.id, genRef: (card && card.ref) || \"\", live: true };\n"
        "  playEpisode(0);\n"
        "}\n"
        "function genExtractMediaUrl(s) {",
        "R9 live helpers")

    # R10：genOpenCard——内联 @lazyRule=.js: 地址走沙箱跑代码。
    html = replace_once(html,
        '    showToast("该卡地址是 lazyRule() 取址，P2 只在集数上支持");\n'
        '    return;\n'
        '  }\n'
        '  var pgm = (card.ref || "").match(/^hiker:\\/\\/page\\/([A-Za-z0-9_\\-]+)/); /* v42：卡地址本身就是 hiker://page/<页>（如影视工厂的详情卡）——直接走 pages 子页。 */',
        '    showToast("该卡地址是 lazyRule() 取址，P2 只在集数上支持");\n'
        '    return;\n'
        '  }\n'
        '  var ilr = genInlineLazyOf(card.ref || ""); /* v47：内联 @lazyRule=.js: 地址（分类/推送开关 chips）——在沙箱里跑这段代码，toast:// 返回值弹提示，refreshPage() 时重载列表。 */\n'
        '  if (ilr !== null) {\n'
        '    var rc7 = genRuleCtx(st);\n'
        '    genEnsurePreRule(src).then(function () {\n'
        '      return HikerSandbox.run(ilr, st.vars, 30000, {\n'
        '        MY_URL: "", MY_PAGE: 1, KEY: "", input: "", resCode: "", syncFetch: {},\n'
        '        MY_RULE: rc7.MY_RULE, MY_KEY: "", pages: rc7.pages,\n'
        '        items: st.items || {}, params: {}\n'
        '      });\n'
        '    }).then(function (v) {\n'
        '      var lv7 = HikerSandbox.lastVars();\n'
        '      if (lv7) st.vars = lv7;\n'
        '      var li7 = HikerSandbox.lastItems();\n'
        '      if (li7) { st.items = li7; genSaveItems(st.src.id, li7); }\n'
        '      if (typeof v === "string" && v.indexOf("toast://") === 0) showToast(v.slice(8) || "已切换");\n'
        '      if (HikerSandbox.lastRefresh()) genLoadCategory(srcId, st.nav || (st.cats[0] && st.cats[0].k) || "", st.page || 1, false);\n'
        '    }).catch(function (e) {\n'
        '      showToast("切换失败：" + (e instanceof Error ? e.message : String(e)));\n'
        '    });\n'
        '    return;\n'
        '  }\n'
        '  var pgm = (card.ref || "").match(/^hiker:\\/\\/page\\/([A-Za-z0-9_\\-]+)/); /* v42：卡地址本身就是 hiker://page/<页>（如影视工厂的详情卡）——直接走 pages 子页。 */',
        "R10 inline lazyRule")

    # R11：genOpenCard——[LAZY:n] 分支分流直播 JSON / 直链 / 推送地址。
    html = replace_once(html,
        '      }).then(function () {\n'
        '        if (HikerSandbox.lastRefresh()) genLoadCategory(srcId, st.nav || (st.cats[0] && st.cats[0].k) || "", st.page || 1, false);\n'
        '      }).catch(function (e) {\n'
        '        showToast("打开失败（" + src.title + "）：" + (e instanceof Error ? e.message : String(e)));\n'
        '      });\n'
        '      return;\n'
        '    }\n'
        '    showToast("该卡地址是 lazyRule() 取址，P2 只在集数上支持");',
        '      }).then(function (v) { /* v47：lazyRule 算出的若是直播 JSON（{name, urls:[...]}）或直链地址，直接进播放器；推送地址只提示、不进推送页；其余（toast:// 等）走原来的刷新逻辑。 */\n'
        '        var live = genParseLiveResult(v);\n'
        '        if (live) { genPlayLive(src, st, card, live); return; }\n'
        '        if (typeof v === "string" && v.indexOf("hiker://page/push?") === 0) { showToast("推送页暂不支持，先直接看直播"); return; }\n'
        '        if (typeof v === "string" && v.indexOf("toast://") === 0) showToast(v.slice(8) || "");\n'
        '        if (HikerSandbox.lastRefresh()) genLoadCategory(srcId, st.nav || (st.cats[0] && st.cats[0].k) || "", st.page || 1, false);\n'
        '      }).catch(function (e) {\n'
        '        showToast("打开失败（" + src.title + "）：" + (e instanceof Error ? e.message : String(e)));\n'
        '      });\n'
        '      return;\n'
        '    }\n'
        '    showToast("该卡地址是 lazyRule() 取址，P2 只在集数上支持");',
        "R11 LAZY diversion")

    # R12：版本号。
    html = replace_once(html, "var PLUGIN_VERSION = 46;", "var PLUGIN_VERSION = 47;", "R12 version")

    open(HTML, "w", encoding="utf-8").write(html)

    # R13：manifest sha256 重算。
    data = open(HTML, "rb").read()
    sha = hashlib.sha256(data).hexdigest()
    man = json.load(open(MANIFEST, encoding="utf-8"))
    man["reader"]["sha256"] = sha
    man["version"] = 47
    json.dump(man, open(MANIFEST, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("v47 patched OK; sha256=%s size=%d" % (sha, len(data)))
    print("manifest version=%s sha256=%s" % (man.get("version"), man["reader"]["sha256"]))


if __name__ == "__main__":
    main()
