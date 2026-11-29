# -*- coding: utf-8 -*-
# v52_edit.py — 视频插件 v52：修手机上醉色仍 0 卡（v51 预取在手机上没走通）
# 基底：v51 (23d4968)。只本地改文件、不提交、不推送。
# 根因（已钉死，三选一里是 Referer 被置空，不是 CORS、不是预取未触发）：
#   手机截图：v51 醉色 4 条请求全是 HTTP 200 · 2434 字符（门页大小），0 卡、无报错。
#   curl 定性：醉色站只查 Referer 有无——任意非空 Referer（zuise.co / raw.githubusercontent.com /
#   127.0.0.1 / file:// / blob: / about:srcdoc / about:blank / "null"）都回真列表（36807 字节，
#   91 处 ff-vodlist）；唯独 Referer 为空回门页（2468 字节，0 处 ff-vodlist）。
#   站方不发 Access-Control-Allow-Origin（zuise.co / jise8.com / 色最色.com 全无），但手机上
#   跨域读得到正文（4 条 2434 字节成功条目 + 星芽列表 HTTP 200 可读），说明手机阅读器上下文
#   不拦跨域（类 --disable-web-security），CORS 不是手机上的拦路虎——严格模式复现（v52_strict_probe）
#   反而是另一副症状（CORS 报错 + 失败日志 + 取剧失败横幅），与手机不符。
#   no-Referer 复现（v52_noref_probe：meta no-referrer 页 + --disable-web-security）与手机
#   一字不差：0 卡、无 errText、config.host 有值（jise7.com）、每次取数 1 条成功 2434 字节日志。
#   即：手机上的阅读器上下文不发 Referer（加载上下文的 no-referrer 策略），v51 预取依赖浏览器
#   默认 Referer（页面地址），手机上发不出，预取拿到门页喂给规则、0 卡且无报错。
# 修法（通用，不写源名/域名分支）：sandboxFetchText 一律 referrerPolicy "unsafe-url"——
#   强制发页面自身完整地址当 Referer、覆盖文档策略（no-referrer 页实测：仍发 Referer、
#   门页变真列表 33594 字节）；单写 referrer 选项的跨域值会被浏览器忽略（见 defaultFetchRange
#   注释 + 实测 referrer-zuise 仍 2434），所以靠 policy、不靠 referrer 值。
#   只影响 sandboxFetchText 的三处调用（genRunJs/genRunLazy 预取 + Worker fetch 桥）；
#   星芽/CMS/红果/酷短走 fetchText 直调、不受影响；Worker XHR 本来就发不出 Referer、不动。
# 诊断兜底：预取失败时 fetchText 包装层本来就会记一条 ok:false 日志（严格模式复现已证实
#   失败条目会出现），且成功条目带字节数（2434 即门页、一眼可辨），不再是“0 卡、无报错”。
import hashlib
import json
import re
import sys

HTML = "/home/hatch/workspace/scaling-eureka/plugin/video/video_reader.html"
MANIFEST = "/home/hatch/workspace/scaling-eureka/plugin/video/manifest.json"


def replace_once(html, old, new, label):
    n = html.count(old)
    if n != 1:
        raise SystemExit("v52 patch FAIL [%s]: anchor count=%d (want 1)" % (label, n))
    return html.replace(old, new, 1)


def main():
    html = open(HTML, encoding="utf-8").read()

    # ---- E1: fetchText 透传 referrerPolicy（调用方显式给的才带上） ----
    html = replace_once(html,
"""function fetchText(url, opts) {
  opts = opts || {};
  return fetch(url, { method: opts.method || "GET", headers: genSanitizeHeaders(opts.headers || {}), body: opts.body, signal: opts.signal }).then(function (res) {""",
"""function fetchText(url, opts) {
  opts = opts || {};
  var init = { method: opts.method || "GET", headers: genSanitizeHeaders(opts.headers || {}), body: opts.body, signal: opts.signal };
  if (opts.referrerPolicy) init.referrerPolicy = opts.referrerPolicy; /* v52：调用方显式给的 referrerPolicy 才带上（其它调用方行为不变）。 */
  return fetch(url, init).then(function (res) {""",
        "E1 fetchText referrerPolicy passthrough")

    # ---- E2: sandboxFetchText 一律 referrerPolicy "unsafe-url" ----
    html = replace_once(html,
"""function sandboxFetchText(url, opts) {
  opts = opts || {};
  var parsed;""",
"""/* v52：规则地址的主线程取数（genRunJs/genRunLazy 预取 + Worker fetch 桥）一律 referrerPolicy "unsafe-url"。
   手机上的阅读器上下文不发 Referer（加载上下文的 no-referrer 策略），认 Referer 的站（如醉色：
   任意非空 Referer 都放行、空 Referer 回 2434 字节门页）就恒回门页、列表 0 卡，且预取“成功”
   拿到门页、日志无报错、查无可查（v51 手机实测 4 条 HTTP 200 · 2434 字符）。unsafe-url 强制发页面
   自身完整地址当 Referer、覆盖文档策略（no-referrer 页实测：仍发 Referer、门页变真列表 33594 字节）；
   单写 referrer 选项的跨域值会被浏览器忽略（见 defaultFetchRange 注释 + 实测），所以靠 policy、
   不靠 referrer 值。只影响 sandboxFetchText 的三处调用；星芽/CMS/红果/酷短走 fetchText 直调、不受影响。 */
function sandboxFetchText(url, opts) {
  opts = opts || {};
  var parsed;""",
        "E2a sandboxFetchText comment")
    html = replace_once(html,
"""  return fetchText(parsed.url, { method: method, headers: headers, body: bodyText, signal: ctrl ? ctrl.signal : undefined, logSrc: opts.logSrc }).then(function (t) { /* v51：logSrc 透传给 fetchText 包装层（日志源字段用）。 */""",
"""  return fetchText(parsed.url, { method: method, headers: headers, body: bodyText, signal: ctrl ? ctrl.signal : undefined, logSrc: opts.logSrc, referrerPolicy: "unsafe-url" }).then(function (t) { /* v51：logSrc 透传给 fetchText 包装层（日志源字段用）。v52：referrerPolicy unsafe-url（见上）。 */""",
        "E2b sandboxFetchText referrerPolicy")

    # ---- E3: 版本号 51 -> 52 ----
    m = re.search(r"PLUGIN_VERSION = \d+", html)
    if not m:
        raise SystemExit("v52 patch FAIL [E3 version]: PLUGIN_VERSION not found")
    if m.group(0) != "PLUGIN_VERSION = 51":
        raise SystemExit("v52 patch FAIL [E3 version]: base is not 51 (%s)" % m.group(0))
    html = html.replace(m.group(0), "PLUGIN_VERSION = 52", 1)

    open(HTML, "w", encoding="utf-8").write(html)

    # ---- E4: manifest sha256 + version ----
    data = open(HTML, "rb").read()
    sha = hashlib.sha256(data).hexdigest()
    man = json.load(open(MANIFEST, encoding="utf-8"))
    man["reader"]["sha256"] = sha
    man["version"] = 52
    json.dump(man, open(MANIFEST, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("v52 patched OK; sha256=%s size=%d" % (sha, len(data)))
    print("manifest version=%s sha256=%s" % (man.get("version"), man["reader"]["sha256"]))


if __name__ == "__main__":
    main()
