#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v49：兼容七猫短剧APP规则（type video，作者 zhao）。
通用修法，不写源名/域名分支。只本地提交不推送。
已复现的缺口（v48 上实测，见 ~/workspace/browser-test/v49_repro.mjs）：
- $.require("hanshu") 抛 "$.require is not a function"——$ 的 Proxy 只认
  .rule()/.lazyRule()，列表 0 卡、报错 "取剧失败：$.require is not a function"。
- base64Encode / toast / log 在 Worker 沙箱里全是 undefined（base64Decode、
  md5 已有）。replaceString 要 base64Encode + toast（不在 try/catch 里，
  缺一个 find_rule 就死）；catch 里 log(e.message) 缺了也会二次抛错。
修法（全在 Worker 沙箱 WORKER_SRC 里，通用）：
1. __requirePage(name)：按 name/path 找规则自有 pages 里那页（复用 v42 的
   __pageOf），直接 eval 其 rule JS，返回 $.exports；同 run 内缓存一次。
   严格模式下 eval 自带词法环境，页里函数互引与闭包正常，顶层不污染
   Worker 全局；$.exports 用后恢复。每 run 重置缓存（跨规则不串页）。
2. $.require = __requirePage（挂在 $ 函数对象上，不走 $() 选择器 Proxy）。
3. base64Encode（UTF-8 -> base64，与 base64Decode 对称）+ toast + log
   （Worker 里无界面，只记控制台；规则不依赖返回值）。
不动：播放/音频（v40/v41）、红果路、P3、规则库、hiker://page/ 解析、
分类/三列样式、genNormCard、v44 详情线路、v45 抽屉线路、v46 来源卡片、
v47 直播支持、v48 搜索洗白与直播重取。request(url, {headers, method})
的 options 形态 Worker fetchText 已支持（v36），fyclass/fypage 与搜索
** 替换（genSubUrl）、详情 text_4 集数直链（genIsEpisodeItem）均已通。
另修一处通用搜索语义（Q6b 根因，探针已钉死）：搜索关键词进 MY_URL 时
不再预编码——海阔 ** 替换传原词，七猫 search 签名覆盖原词，预编码会让
服务端验签失败、搜出 0 条；且新云帧享 searchFind 自己 encodeURIComponent
会双重编码。改后三源（七猫/新云帧享/影视工厂/虎牙）的 search 写法均已核对。
"""
import hashlib
import json
import os

REPO = os.path.dirname(os.path.abspath(__file__))
HTML = os.path.join(REPO, "plugin", "video", "video_reader.html")
MANIFEST = os.path.join(REPO, "plugin", "video", "manifest.json")


def replace_once(text, old, new, name):
    n = text.count(old)
    if n == 0 and new in text:
        return text  # 已打过该补丁，幂等跳过
    if n != 1:
        raise SystemExit("FAIL %s: anchor occurs %d times (want 1)" % (name, n))
    return text.replace(old, new)


def main():
    html = open(HTML, encoding="utf-8").read()

    # ---- R1: __requirePage + __required（放在 __pageOf 后面） ----
    old_pageof = (
        '    "  throw new Error(\\"规则里没有名为 \\" + name + \\" 的页面\\");",\n'
        '    "}",'
    )
    new_pageof = (
        '    "  throw new Error(\\"规则里没有名为 \\" + name + \\" 的页面\\");",\n'
        '    "}",\n'
        '    "var __required = {}; /* v49：$.require(name) 的模块缓存（每 run 重置，见 onmessage 的 __captured 重置处）。 */",\n'
        '    "function __requirePage(name) { /* v49：Hiker $.require(name)——按 name/path 找规则自有 pages 里那页，执行其 rule JS，返回 $.exports；同 run 内只执行一次。 */",\n'
        '    "  if (__required[name]) return __required[name];",\n'
        '    "  var src = __pageOf(name);",\n'
        '    "  var prev = $.exports;",\n'
        '    "  try {",\n'
        '    "    eval(src); /* 直接 eval：页里的函数声明落在本次 eval 的词法环境，相互引用与闭包正常；$.exports = {...} 写到 $ 函数对象上；顶层不污染 Worker 全局。 */",\n'
        '    "  } catch (e) { $.exports = prev; throw new Error(\\"加载子页 \\" + name + \\" 失败：\\" + (e.message || String(e))); }",\n'
        '    "  var ex = $.exports;",\n'
        '    "  $.exports = prev;",\n'
        '    "  if (!ex || typeof ex !== \\"object\\") throw new Error(\\"子页 \\" + name + \\" 没有 $.exports\\");",\n'
        '    "  __required[name] = ex;",\n'
        '    "  return ex;",\n'
        '    "}",'
    )
    html = replace_once(html, old_pageof, new_pageof, "R1 __requirePage")

    # ---- R2: $.require 挂在 $ 函数对象上（$ 函数定义尾部） ----
    old_dollar = (
        '    "    throw new Error(\\"引擎未实现 $ 选择器（P5），只支持 .rule()/.lazyRule() 捕获\\");",\n'
        '    "  } });",\n'
        '    "}",'
    )
    new_dollar = (
        '    "    throw new Error(\\"引擎未实现 $ 选择器（P5），只支持 .rule()/.lazyRule() 捕获\\");",\n'
        '    "  } });",\n'
        '    "}",\n'
        '    "$.require = function (name) { return __requirePage(name); }; /* v49：Hiker $.require(name)——加载规则自有 pages 里的子页当模块（不走 $() 选择器）。 */",'
    )
    html = replace_once(html, old_dollar, new_dollar, "R2 $.require")

    # ---- R3: base64Encode + toast + log（放在 base64Decode 后面） ----
    old_b64 = (
        '    "  try { return decodeURIComponent(Array.prototype.map.call(bytes, function (b) { return \\"%\\" + (\\"0\\" + b.toString(16)).slice(-2); }).join(\\"\\")); } catch (e) { return bin; }",\n'
        '    "}",'
    )
    new_b64 = (
        '    "  try { return decodeURIComponent(Array.prototype.map.call(bytes, function (b) { return \\"%\\" + (\\"0\\" + b.toString(16)).slice(-2); }).join(\\"\\")); } catch (e) { return bin; }",\n'
        '    "}",\n'
        '    "function base64Encode(s) { /* v49：Hiker base64 编码（UTF-8 字符串，与 base64Decode 对称）。 */",\n'
        '    "  var t = String(s == null ? \\"\\" : s);",\n'
        '    "  var bytes = new TextEncoder().encode(t);",\n'
        '    "  var bin = \\"\\";",\n'
        '    "  for (var i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);",\n'
        '    "  return btoa(bin);",\n'
        '    "}",\n'
        '    "function toast(msg) { /* v49：Hiker toast——Worker 里无界面，只记控制台；规则不依赖返回值（如函数页里 toast(\\"qm_params\\") 只是打点）。 */",\n'
        '    "  try { console.log(\\"[rule toast]\\", String(msg == null ? \\"\\" : msg)); } catch (e) {}",\n'
        '    "}",\n'
        '    "function log(msg) { /* v49：Hiker log——Worker 控制台输出；规则只在 catch 里记错，不依赖返回值。 */",\n'
        '    "  try { console.log(\\"[rule]\\", String(msg == null ? \\"\\" : msg)); } catch (e) {}",\n'
        '    "}",'
    )
    html = replace_once(html, old_b64, new_b64, "R3 base64Encode+toast+log")

    # ---- R4: __required 随 run 重置（onmessage 的 __captured 重置处） ----
    old_reset = (
        '    "  __pages = (m.ctx && m.ctx.pages) || null; /* v42 */",\n'
        '    "  __captured = {};",'
    )
    new_reset = (
        '    "  __pages = (m.ctx && m.ctx.pages) || null; /* v42 */",\n'
        '    "  __captured = {};",\n'
        '    "  __required = {}; /* v49：$.require 模块缓存随 run 重置（跨规则不串页）。 */",'
    )
    html = replace_once(html, old_reset, new_reset, "R4 __required reset")

    # ---- R5: version ----
    html = replace_once(html, "var PLUGIN_VERSION = 48;", "var PLUGIN_VERSION = 49;", "R5 version")

    # ---- R5b: 搜索关键词进 MY_URL 时不预编码（Q6b 根因，已钉死） ----
    # 探针结论（~/workspace/browser-test/qm_probe.mjs）：search 的 sign 覆盖原词
    # 时出 10 条、覆盖预编码词时服务端报“验签失败”出 0 条。海阔的 ** 替换传的
    # 是原词，规则拿原词签名/拼地址；发包时 fetch/XHR 自会按 URL 编码；规则自己
    # 要编码的（如新云帧享 searchFind 里 encodeURIComponent(key)）也不再双重编码。
    old_search = '  var url = genSubUrl(raw.search_url, { k1: "", k2: encodeURIComponent(q), page: 1 });'
    new_search = (
        '  /* v49：搜索关键词进 MY_URL 时不预编码——海阔的 ** 替换传原词，规则拿原词\n'
        '     签名/拼地址（如七猫 search 签名覆盖原词；预编码会让服务端验签失败、搜出\n'
        '     0 条）。发包时 fetch/XHR 自会按 URL 编码；规则自己要编码的（如新云帧享\n'
        '     searchFind 里 encodeURIComponent(key)）也不再双重编码。通用。 */\n'
        '  var url = genSubUrl(raw.search_url, { k1: "", k2: q, page: 1 });'
    )
    html = replace_once(html, old_search, new_search, "R5b search keyword raw")

    open(HTML, "w", encoding="utf-8").write(html)

    # ---- R6: manifest sha256 + version ----
    data = open(HTML, "rb").read()
    sha = hashlib.sha256(data).hexdigest()
    man = json.load(open(MANIFEST, encoding="utf-8"))
    man["reader"]["sha256"] = sha
    man["version"] = 49
    json.dump(man, open(MANIFEST, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("v49 patched OK; sha256=%s size=%d" % (sha, len(data)))
    print("manifest version=%s sha256=%s" % (man.get("version"), man["reader"]["sha256"]))


if __name__ == "__main__":
    main()
