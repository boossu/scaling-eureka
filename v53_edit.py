# -*- coding: utf-8 -*-
# v53_edit.py — 视频插件 v53：修手机上醉色仍 0 卡（v52 未修住）
# 基底：v52 (15c89a2)。只本地改文件、不提交、不推送。
# 用户 verdict（2026-11-30 05:40，地面真相）：“不行 海阔能出来 没理由你写的不行”——
#   海阔（Hiker 原版 App）在同一台手机、同一网络下能正常出醉色列表。所以问题不在站方、
#   不在规则、不在手机网络，在插件实现与海阔的做法有差距。
# 用户纠正（2026-11-30 05:45）：“不是代理的问题 是重定向”——停掉代理那条线，查重定向链。
#
# 重定向链实测结论（curl + 浏览器探针，全部钉死）：
#   1. https 列表/搜索/详情 URL 全程无重定向（200 直回，0 跳）：有 Referer → 真列表
#      36381 字节（91 处 ff-vodlist）；无 Referer → 2434 字节门页。唯一的重定向是
#      http→https 301 与 www.zuise.co → jise6.com 301，插件只取 https 裸域，走不到。
#   2. 门的判别因子是 Referer 或入门 Cookie ff_entry（二选一，curl 实测）：
#      req1（无 Referer、无 Cookie）→ 2468 字节门页 + Set-Cookie ff_entry=zuise.co；
#      req2（无 Referer、有 Cookie）→ 36381 字节真列表。门页本身就是“入口”：
#      点“立即进入”即立 Cookie、再取即真列表——用户说的“重定向”就是这套进门流程。
#   3. 重定向补不回 Referer（浏览器探针实测）：重定向后每一跳的 Referer 都取自文档
#      （按请求 referrerPolicy），不取自重定向链；不透明源文档里每一跳都是空串。
#      所以“走一次重定向拿 Referer”走不通。
#   4. 海阔为什么能过：原生 OkHttp + 常驻 CookieJar——首取立 Cookie、后续每次取数
#      都带 Cookie（无 Referer 也放行）。插件的 fetch 默认 credentials "same-origin"，
#      跨域取数既不发 Cookie、也不存 Set-Cookie，所以每次都是全新请求、恒拿门页。
#   5. 浏览器探针同时证实：不透明源文档（CSP sandbox / 沙箱 iframe / blob / about:blank）
#      里 referrerPolicy unsafe-url 发不出 Referer（v52 失效的原因），credentials:include
#      也存/发不了跨站 Cookie（第三方 Cookie 拦截；关 BlockThirdPartyCookies 亦然）。
#      ——因此 v53 的 Cookie 修法在沙箱不透明上下文里无法复现手机效果，手机实测是唯一裁决；
#      若手机 WebView 同样拦第三方 Cookie，则只剩改交付宿主（GitHub Pages 未开通，404）
#      或代理（用户已否）两条路，须如实回报。
# 修法（通用，不写源名/域名分支；对齐海阔的进门流程）：
#   a. sandboxFetchText 一律 credentials "include"（发存 Cookie，对齐海阔 CookieJar）。
#   b. 每 host 首取双取一次：首取拿门页并立 Cookie、次取带 Cookie 拿真列表；同 host
#      后续只取一次（只针对 GET + http(s)；POST 不双取，防重复副作用）。
#   c. Worker 同步 XHR 加 withCredentials = true（预取表未命中时规则直取仍进得了门）。
#   v52 的 referrerPolicy unsafe-url 保留（正常源上下文仍有用）；星芽/CMS/红果/酷短
#   走 fetchText 直调、不受影响。
import hashlib
import json
import sys

HTML = "/home/hatch/workspace/scaling-eureka/plugin/video/video_reader.html"
MANIFEST = "/home/hatch/workspace/scaling-eureka/plugin/video/manifest.json"


def replace_once(html, old, new, label):
    n = html.count(old)
    if n != 1:
        raise SystemExit("v53 patch FAIL [%s]: anchor count=%d (want 1)" % (label, n))
    return html.replace(old, new, 1)


def main():
    html = open(HTML, encoding="utf-8").read()

    # ---- E1: fetchText 透传 credentials（调用方显式给的才带上） ----
    html = replace_once(html,
"""  if (opts.referrerPolicy) init.referrerPolicy = opts.referrerPolicy; /* v52：调用方显式给的 referrerPolicy 才带上（其它调用方行为不变）。 */""",
"""  if (opts.referrerPolicy) init.referrerPolicy = opts.referrerPolicy; /* v52：调用方显式给的 referrerPolicy 才带上（其它调用方行为不变）。 */
  if (opts.credentials) init.credentials = opts.credentials; /* v53：调用方显式给的 credentials 才带上（跨域发存 Cookie 用）。 */""",
        "E1 fetchText credentials passthrough")

    # ---- E2a: sandboxFetchText 注释换成 v53（进门 Cookie 机制） ----
    html = replace_once(html,
"""/* v52：规则地址的主线程取数（genRunJs/genRunLazy 预取 + Worker fetch 桥）一律 referrerPolicy "unsafe-url"。
   手机上的阅读器上下文不发 Referer（加载上下文的 no-referrer 策略），认 Referer 的站（如醉色：
   任意非空 Referer 都放行、空 Referer 回 2434 字节门页）就恒回门页、列表 0 卡，且预取“成功”
   拿到门页、日志无报错、查无可查（v51 手机实测 4 条 HTTP 200 · 2434 字符）。unsafe-url 强制发页面
   自身完整地址当 Referer、覆盖文档策略（no-referrer 页实测：仍发 Referer、门页变真列表 33594 字节）；
   单写 referrer 选项的跨域值会被浏览器忽略（见 defaultFetchRange 注释 + 实测），所以靠 policy、
   不靠 referrer 值。只影响 sandboxFetchText 的三处调用；星芽/CMS/红果/酷短走 fetchText 直调、不受影响。 */""",
"""/* v53：规则地址的主线程取数（genRunJs/genRunLazy 预取 + Worker fetch 桥）——进门 Cookie，对齐海阔。
   门只认 Referer 或入门 Cookie ff_entry（二选一；curl 实测：无 Referer+有 Cookie → 真列表 36381 字节，
   无 Referer+无 Cookie → 门页 2468 字节；首响 Set-Cookie ff_entry，点“立即进入”即立 Cookie、再取
   即真列表——这就是用户说的“重定向”（进门流程），不是代理问题，也不是 http 302（https 列表全程 0 跳）。
   海阔是原生 OkHttp + 常驻 CookieJar，首取立 Cookie、后续每次取数都带 Cookie；浏览器 fetch 默认
   credentials "same-origin"，跨域取数既不发 Cookie、也不存 Set-Cookie，所以插件每次都是全新请求、
   恒拿门页。修法（通用）：一律 credentials "include"（发存 Cookie），且每 host 首取双取一次——首取
   拿门页并立 Cookie、次取带 Cookie 拿真列表；同 host 后续只取一次。只影响 sandboxFetchText 的三处
   调用；星芽/CMS/红果/酷短走 fetchText 直调、不受影响。v52 的 referrerPolicy unsafe-url 保留
   （正常源上下文仍有用；不透明源文档里它发不出 Referer，见 v53 探针——这就是 v52 在手机上失效的原因）。
   注意：沙箱不透明上下文里第三方 Cookie 亦被拦，credentials:include 在沙箱复现不了手机效果，
   手机实测是唯一裁决。 */
var __enteredHosts = {}; /* v53：本会话已进过门的 host（首取已双取立 Cookie，免重复双取）。 */""",
        "E2a sandboxFetchText comment + entered hosts")

    # ---- E2b: sandboxFetchText 取数体——credentials include + 首取双取 ----
    html = replace_once(html,
"""  return fetchText(parsed.url, { method: method, headers: headers, body: bodyText, signal: ctrl ? ctrl.signal : undefined, logSrc: opts.logSrc, referrerPolicy: "unsafe-url" }).then(function (t) { /* v51：logSrc 透传给 fetchText 包装层（日志源字段用）。v52：referrerPolicy unsafe-url（见上）。 */
    if (timer) clearTimeout(timer);
    return t;
  }).catch(function (e) {
    if (timer) clearTimeout(timer);
    if (e && e.name === "AbortError") throw new Error("取数超时（" + ms + "ms）：" + parsed.url);
    throw e;
  });
}""",
"""  var host = ""; /* v53：进门双取只针对 GET + http(s)；POST 不双取（防重复副作用），非 http(s) 不双取。 */
  try { if (/^https?:\\/\\//i.test(parsed.url)) host = new URL(parsed.url).hostname; } catch (e) {}
  var doFetch = function () { /* v53：credentials include（发存 Cookie，对齐海阔 CookieJar）。 */
    return fetchText(parsed.url, { method: method, headers: headers, body: bodyText, signal: ctrl ? ctrl.signal : undefined, logSrc: opts.logSrc, referrerPolicy: "unsafe-url", credentials: "include" });
  };
  var done = function (t) { if (timer) clearTimeout(timer); return t; };
  var fail = function (e) {
    if (timer) clearTimeout(timer);
    if (e && e.name === "AbortError") throw new Error("取数超时（" + ms + "ms）：" + parsed.url);
    throw e;
  };
  return doFetch().then(function (t) { /* v51：logSrc 透传给 fetchText 包装层（日志源字段用）。v52：referrerPolicy unsafe-url（见上）。 */
    if (method === "GET" && host && !__enteredHosts[host]) {
      __enteredHosts[host] = true;
      return doFetch().then(function (t2) { return done(t2); }, function () { return done(t); });
    }
    return done(t);
  }).catch(fail);
}""",
        "E2b sandboxFetchText double-fetch")

    # ---- E3: Worker 同步 XHR 带 Cookie（预取表未命中时规则直取仍进得了门） ----
    html = replace_once(html,
"""    "  xhr.open(method, url, false);",
    "  xhr.timeout = 25000;",""",
"""    "  xhr.open(method, url, false);",
    "  xhr.withCredentials = true; /* v53：Worker 同步 XHR 也带 Cookie（对齐海阔 CookieJar；预取表未命中时规则直取仍进得了门）。 */",
    "  xhr.timeout = 25000;",""",
        "E3 worker sync XHR withCredentials")

    # ---- 版本 + manifest ----
    html = html.replace("PLUGIN_VERSION = 52", "PLUGIN_VERSION = 53", 1)
    if "PLUGIN_VERSION = 53" not in html:
        raise SystemExit("v53 patch FAIL: PLUGIN_VERSION not bumped")
    open(HTML, "w", encoding="utf-8").write(html)
    sha = hashlib.sha256(open(HTML, "rb").read()).hexdigest()
    man = json.load(open(MANIFEST, encoding="utf-8"))
    man["version"] = 53
    man["reader"]["sha256"] = sha
    json.dump(man, open(MANIFEST, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("v53 patched: sha256=%s size=%d" % (sha, len(open(HTML, "rb").read())))


if __name__ == "__main__":
    main()
