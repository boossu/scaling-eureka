# -*- coding: utf-8 -*-
"""v54：插件侧 py 式进门重试（只改插件，不动壳子）。

参考方向：py 爬虫 _____14_gjnl.py 的 get_html_with_retry（约 1350-1478 行）——
取一次 → 检查响应是不是门页/验证页 → 是就用同一会话重试 → 最多 max_tries（默认 3）次。
v53 已有双取（先取一次、再取一次，credentials include），但它是盲双取、不检查响应：
第二次仍是门页就直接返回，不再试。v54 补的就是这个差距：检查响应、是门页就重试。

改动：
1. 主线程 sandboxFetchText：盲双取 → py 式循环（取到非门页为止、最多 3 次）。
   首取语义保留（__enteredHosts：本 host 首取才走进门重试；走完进门流程后置位）。
2. 新增通用进门页判定 __isGatePage（主线程 + Worker 各一份，同款逻辑）：
   短页（<6000 字节）+ 含进门关键词 + 无列表特征。不写源名/域名。
   正常空列表有列表结构（ff-vodlist / data-original），不误判。
3. Worker fetchText：预取表未命中、直接同步 XHR 时，同款门页检查 + 最多 3 次重试（同步循环）。
4. PLUGIN_VERSION 53 → 54；manifest 的 version 与 reader.sha256 同步更新。

只本地提交，不推送。"""
import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
HTML = os.path.join(ROOT, "plugin", "video", "video_reader.html")
MANIFEST = os.path.join(ROOT, "plugin", "video", "manifest.json")

with open(HTML, "r", encoding="utf-8") as f:
    s = f.read()

def rep_once(old, new, tag):
    n = s.count(old)
    assert n == 1, "anchor %s: found %d (want 1)" % (tag, n)
    return s.replace(old, new, 1)

# ---- 1. PLUGIN_VERSION 53 -> 54 ----
s = rep_once("var PLUGIN_VERSION = 53;", "var PLUGIN_VERSION = 54;", "version")

# ---- 2a. 主线程 __isGatePage（插在 __enteredHosts 声明之后） ----
s = rep_once(
    'var __enteredHosts = {}; /* v53：本会话已进过门的 host（首取已双取立 Cookie，免重复双取）。 */',
    '''var __enteredHosts = {}; /* v53：本会话已进过门的 host（首取已双取立 Cookie，免重复双取）。 */
function __isGatePage(text) { /* v54：通用进门页判定（py 的 _is_age_gate_page 同款思路）——短页 + 含进门关键词 + 无列表特征。门页是站方入口壳（标题“走进X时代”/“立即进入”按钮），真列表再短也有列表结构；不写源名/域名。 */
  if (typeof text !== "string" || !text) return false;
  if (text.length >= 6000) return false;
  var head = text.slice(0, 3000);
  var hasEntry = head.indexOf("立即进入") !== -1
    || head.indexOf("走进X时代") !== -1
    || head.indexOf("IamOverEighteenYearsOld") !== -1
    || head.indexOf("age verification") !== -1
    || head.indexOf("年龄确认") !== -1
    || head.indexOf("确认进入") !== -1
    || head.indexOf("已满18") !== -1;
  if (!hasEntry) return false;
  /* 有列表特征就不是门页（正常空列表也有列表结构，不误判）。 */
  if (text.indexOf("ff-vodlist") !== -1) return false;
  if (text.indexOf("data-original") !== -1) return false;
  return true;
}''',
    "main-gate-fn")

# ---- 2b. sandboxFetchText：盲双取 -> py 式循环 ----
s = rep_once(
    '''  return doFetch().then(function (t) { /* v51：logSrc 透传给 fetchText 包装层（日志源字段用）。v52：referrerPolicy unsafe-url（见上）。 */
    if (method === "GET" && host && !__enteredHosts[host]) {
      __enteredHosts[host] = true;
      return doFetch().then(function (t2) { return done(t2); }, function () { return done(t); });
    }
    return done(t);
  }).catch(fail);''',
    '''  var isEntry = (method === "GET" && host && !__enteredHosts[host]); /* v54：本 host 首取才走进门重试（保留 v53 首取语义）。 */
  var gateTry = function (n, last) { /* v54：py 式进门重试（get_html_with_retry 的 max_tries）——取到非门页为止、最多 3 次；同一 credentials include + referrerPolicy unsafe-url，不换会话；重试失败回落到上一次的结果（v53 同款）。 */
    return doFetch().then(function (t) {
      if (isEntry && __isGatePage(t) && n < 3) return gateTry(n + 1, t);
      if (method === "GET" && host) __enteredHosts[host] = true; /* v54：本 host 已走完进门流程（保留 v53 语义）。 */
      return done(t);
    }, function (e) {
      if (last !== undefined) return done(last);
      throw e;
    });
  };
  return gateTry(1).catch(fail);''',
    "main-retry-loop")

# ---- 2c. 更新 sandboxFetchText 上方注释，加 v54 说明 ----
s = rep_once(
    """   注意：沙箱不透明上下文里第三方 Cookie 亦被拦，credentials:include 在沙箱复现不了手机效果，
   手机实测是唯一裁决。 */""",
    """   注意：沙箱不透明上下文里第三方 Cookie 亦被拦，credentials:include 在沙箱复现不了手机效果，
   手机实测是唯一裁决。v54：盲双取改成 py 式进门重试（get_html_with_retry）——每次取完检查响应是不是
   门页（__isGatePage），是门页且未到 3 次就同会话再取一次；Worker 直取路同款循环。 */""",
    "main-comment")

# ---- 3a. Worker __isGatePage（插在 __syncXhr 字符串元素之前） ----
s = rep_once(
    r'''    "function __syncXhr(method, url, headers, body) { /* v36 P3：Worker 里同步 XHR（主线程禁同步、Worker 允许）。v47：返回 {text, url, headers}（url 是最终地址 responseURL，供 withHeaders 取 location）。 */",''',
    r'''    "function __isGatePage(text) { /* v54：通用进门页判定（与主线程 __isGatePage 同款逻辑）——短页 + 含进门关键词 + 无列表特征。 */",
    "  if (typeof text !== \"string\" || !text) return false;",
    "  if (text.length >= 6000) return false;",
    "  var head = text.slice(0, 3000);",
    "  var hasEntry = head.indexOf(\"立即进入\") !== -1",
    "    || head.indexOf(\"走进X时代\") !== -1",
    "    || head.indexOf(\"IamOverEighteenYearsOld\") !== -1",
    "    || head.indexOf(\"age verification\") !== -1",
    "    || head.indexOf(\"年龄确认\") !== -1",
    "    || head.indexOf(\"确认进入\") !== -1",
    "    || head.indexOf(\"已满18\") !== -1;",
    "  if (!hasEntry) return false;",
    "  if (text.indexOf(\"ff-vodlist\") !== -1) return false;",
    "  if (text.indexOf(\"data-original\") !== -1) return false;",
    "  return true;",
    "}",
    "function __syncXhr(method, url, headers, body) { /* v36 P3：Worker 里同步 XHR（主线程禁同步、Worker 允许）。v47：返回 {text, url, headers}（url 是最终地址 responseURL，供 withHeaders 取 location）。 */",''',
    "worker-gate-fn")

# ---- 3b. Worker fetchText：直接 XHR 改成 py 式循环 ----
s = rep_once(
    r'''    "  var xr; var __ft0 = Date.now(); /* v51：记一条 Worker 取数（见 __fetched）。 */",
    "  try { xr = __syncXhr(method, p.url, headers, body); __fetched.push({ url: p.url, ok: true, ms: Date.now() - __ft0, bytes: (xr.text || \"\").length, status: xr.status || 0 }); }",
    "  catch (__fe) { __fetched.push({ url: p.url, ok: false, ms: Date.now() - __ft0, err: String((__fe && __fe.message) || __fe) }); throw __fe; }",''',
    r'''    "  var xr; var __ft0 = Date.now(); /* v51：记一条 Worker 取数（见 __fetched）。 */",
    "  var __gateN = 0; /* v54：py 式进门重试——取到非门页为止、最多 3 次（get_html_with_retry 的 max_tries）；GET 才重试（POST 不重复副作用，v53 同款）。 */",
    "  while (true) {",
    "    __gateN++;",
    "    try { xr = __syncXhr(method, p.url, headers, body); __fetched.push({ url: p.url, ok: true, ms: Date.now() - __ft0, bytes: (xr.text || \"\").length, status: xr.status || 0 }); }",
    "    catch (__fe) { __fetched.push({ url: p.url, ok: false, ms: Date.now() - __ft0, err: String((__fe && __fe.message) || __fe) }); throw __fe; }",
    "    if (method !== \"GET\" || !__isGatePage(xr.text) || __gateN >= 3) break;",
    "  }",''',
    "worker-retry-loop")

with open(HTML, "w", encoding="utf-8") as f:
    f.write(s)

# ---- 4. manifest：version + reader.sha256 同步更新 ----
data = s.encode("utf-8")
sha = hashlib.sha256(data).hexdigest()
print("video_reader.html bytes=%d sha256=%s" % (len(data), sha))

with open(MANIFEST, "r", encoding="utf-8") as f:
    m = f.read()
old_sha = json.loads(m)["reader"]["sha256"]
assert m.count('"%s"' % old_sha) == 1, "manifest sha anchor"
m = m.replace('"%s"' % old_sha, '"%s"' % sha, 1)
assert m.count('"version": 53') == 1, "manifest version anchor"
m = m.replace('"version": 53', '"version": 54', 1)
m = m.replace('"updated": "2026-11-29"', '"updated": "2026-11-30"', 1)
with open(MANIFEST, "w", encoding="utf-8") as f:
    f.write(m)
print("manifest updated: version 54, sha256 %s" % sha)
print("OK v54_edit")
