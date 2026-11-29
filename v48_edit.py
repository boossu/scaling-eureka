#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v48：修虎牙直播两处真问题 + 直播 HLS 清单失败重取一次。
通用修法，不写源名/域名分支。只本地提交不推送。
- H8a（已钉死）：规则 search_url 的 UA 值含全角；(U+FF1B)，主线程 fetch()
  设 header 直接抛 `String contains non ISO-8859-1 code point`，搜一次坏一次。
  修法：请求头只认 Latin-1——全角 ASCII 先折半角，其余非 Latin-1 字符去掉，
  名字与值都洗。两个发包 choke 点：主线程 fetchText、Worker __syncXhr。
- H5b（已钉死，分两段）：
  (a) 浏览器里点主播浮层不开：Worker 同步 XHR 发不出移动 UA（User-Agent
      是禁设头，规则传的 MOBILE_UA 被静默丢掉），桌面 UA 命中 m.huya.com 的
      302（-> www.huya.com/707），跟过去的桌面页没有 window.HNF_GLOBAL_INIT，
      规则的 match(...)[1] 抛 TypeError。手机 WebView 自带移动 UA，走通路，
      播放器能打开——不是产品 bug，不改产品；验证脚本改用移动 UA 测。
  (b) 手机上播放器打开后 HLS manifest HTTP 403：沙箱多房实测 6/8 房孪生地址
      200，2/8 房连服务端签名的原 m3u8 也 403/404（房已下播/流已死）；且错
      签名/过期 wsTime 也 200——清单口不校验签名，403 与孪生换址无关。
      Referer/UA/X-Requested-With 逐项 curl 排除。手机 403 最可能是点到
      的房已死（列表滞后）或手机出口 IP 被 CDN 拦，沙箱复现不了。
      产品侧补一条通用自愈：直播集 HLS 清单类失败时重取一次新地址
      （重跑该卡的 lazyRule 再播），只试一次；仍失败才报错并附注可能已下播。
      手动“再试一次”只重播同一地址，不重取——这次补的是重取。
- R3b（影视工厂列表 0 卡）：重跑同症，curl 证实 iysgc 沙箱不可达（000），
  上游问题，不是回归，不动。
- 手机“缺少分类”机制已复现：cathtml 被写成无 .game-list 的拦截页时，
  分类 chips 全灭（只剩推送开关）但卡照出（空 gameId 仍回默认列表），
  与用户症状一致；是 huya.com/g 在手机网络上回拦截页，上游问题，v48 不动产品。
- FLV 探针：原 m3u8 / 孪生 m3u8 / FLV(flv.js) 沙箱浏览器里全能播出
  1280x720；FLV 回落是否救得了手机待手机证据，v48 不 vendor flv.js。
"""
import hashlib
import json
import os

REPO = os.path.dirname(os.path.abspath(__file__))
HTML = os.path.join(REPO, "plugin", "video", "video_reader.html")
MANIFEST = os.path.join(REPO, "plugin", "video", "manifest.json")


def replace_once(text, old, new, name):
    n = text.count(old)
    if n != 1:
        raise SystemExit("FAIL %s: anchor occurs %d times (want 1)" % (name, n))
    return text.replace(old, new)


def main():
    html = open(HTML, encoding="utf-8").read()

    # ---- R1: H8a 主线程：genLatin1/genSanitizeHeaders + fetchText 洗头 ----
    old_fetch = (
        "function fetchText(url, opts) {\n"
        "  opts = opts || {};\n"
        "  return fetch(url, { method: opts.method || \"GET\", headers: opts.headers || {}, body: opts.body, signal: opts.signal }).then(function (res) {"
    )
    new_fetch = (
        "/* v48：请求头只认 Latin-1——fetch/XHR 遇全角等非 Latin-1 字符直接抛错\n"
        "   （规则 search_url 的 UA 里含全角；U+FF1B 时搜一次坏一次）。\n"
        "   全角 ASCII 先折成半角，其余非 Latin-1 字符去掉；名字与值都洗。通用。 */\n"
        "function genLatin1(s) {\n"
        "  var t = String(s == null ? \"\" : s);\n"
        "  var out = \"\";\n"
        "  for (var i = 0; i < t.length; i++) {\n"
        "    var c = t.charCodeAt(i);\n"
        "    if (c >= 0xFF01 && c <= 0xFF5E) out += String.fromCharCode(c - 0xFEE0);\n"
        "    else if (c === 0x3000) out += \" \";\n"
        "    else if (c <= 0xFF) out += t.charAt(i);\n"
        "  }\n"
        "  return out;\n"
        "}\n"
        "function genSanitizeHeaders(headers) {\n"
        "  var out = {};\n"
        "  if (!headers) return out;\n"
        "  for (var k in headers) {\n"
        "    var nk = genLatin1(k).trim();\n"
        "    if (!nk) continue;\n"
        "    out[nk] = genLatin1(headers[k]);\n"
        "  }\n"
        "  return out;\n"
        "}\n"
        "function fetchText(url, opts) {\n"
        "  opts = opts || {};\n"
        "  return fetch(url, { method: opts.method || \"GET\", headers: genSanitizeHeaders(opts.headers || {}), body: opts.body, signal: opts.signal }).then(function (res) {"
    )
    html = replace_once(html, old_fetch, new_fetch, "R1 fetchText latin1")

    # ---- R2: H8a Worker：__latin1 垫片 + __syncXhr 洗头 ----
    old_xhr_fn = (
        "    \"function __syncXhr(method, url, headers, body) { /* v36 P3：Worker 里同步 XHR（主线程禁同步、Worker 允许）。v47：返回 {text, url, headers}（url 是最终地址 responseURL，供 withHeaders 取 location）。 */\","
    )
    new_xhr_fn = (
        "    \"function __latin1(s) { /* v48：请求头只认 Latin-1——全角 ASCII 先折半角，其余非 Latin-1 字符去掉（与主线程 genLatin1 同款）。 */\",\n"
        "    \"  var t = String(s == null ? \\\"\\\" : s);\",\n"
        "    \"  var out = \\\"\\\";\",\n"
        "    \"  for (var i = 0; i < t.length; i++) {\",\n"
        "    \"    var c = t.charCodeAt(i);\",\n"
        "    \"    if (c >= 0xFF01 && c <= 0xFF5E) out += String.fromCharCode(c - 0xFEE0);\",\n"
        "    \"    else if (c === 0x3000) out += \\\" \\\";\",\n"
        "    \"    else if (c <= 0xFF) out += t.charAt(i);\",\n"
        "    \"  }\",\n"
        "    \"  return out;\",\n"
        "    \"}\",\n"
        "    \"function __syncXhr(method, url, headers, body) { /* v36 P3：Worker 里同步 XHR（主线程禁同步、Worker 允许）。v47：返回 {text, url, headers}（url 是最终地址 responseURL，供 withHeaders 取 location）。 */\","
    )
    html = replace_once(html, old_xhr_fn, new_xhr_fn, "R2 worker __latin1")
    old_set_hdr = (
        "    \"  for (k in headers) { try { xhr.setRequestHeader(k, String(headers[k])); } catch (e) {} }\","
    )
    new_set_hdr = (
        "    \"  for (k in headers) { try { xhr.setRequestHeader(__latin1(k), __latin1(headers[k])); } catch (e) {} }\","
    )
    html = replace_once(html, old_set_hdr, new_set_hdr, "R2 worker setRequestHeader latin1")

    # ---- R3: 直播重取——genPlayLive 记 liveRetry + genRetryLiveOnce ----
    old_play_live = (
        "/* v47：播一条直播（单集详情，不进详情页，直接进播放器）。 */\n"
        "function genPlayLive(src, st, card, live) {\n"
        "  var raw = live.urls[0];\n"
        "  var play = genLiveHlsTwin(raw) || raw;\n"
        "  var title = live.name || (card && card.title) || \"直播\";\n"
        "  currentDetail = { title: title, cover: live.pic || (card && card.cover) || \"\", intro: \"\", episodes: [{ num: 1, url: play, seconds: 0 }], generic: true, genSrc: src.id, genRef: (card && card.ref) || \"\", live: true };\n"
        "  playEpisode(0);\n"
        "}"
    )
    new_play_live = (
        "/* v47：播一条直播（单集详情，不进详情页，直接进播放器）。 */\n"
        "/* v48：liveRetry 记下取流的 lazyRule（源 + 捕获 key + 基地址），供 HLS 清单\n"
        "   失败时重取一次新地址；liveRetried 只试一次。 */\n"
        "function genPlayLive(src, st, card, live, retry) {\n"
        "  var raw = live.urls[0];\n"
        "  var play = genLiveHlsTwin(raw) || raw;\n"
        "  var title = live.name || (card && card.title) || \"直播\";\n"
        "  currentDetail = { title: title, cover: live.pic || (card && card.cover) || \"\", intro: \"\", episodes: [{ num: 1, url: play, seconds: 0 }], generic: true, genSrc: src.id, genRef: (card && card.ref) || \"\", live: true, liveRetry: retry || null, liveRetried: false };\n"
        "  playEpisode(0);\n"
        "}\n"
        "/* v48：直播 HLS 清单失败时重取一次新地址（签名地址可能已失效）。\n"
        "   只对 live 集、只试一次；重取失败或没算出地址时返回 false，由调用方报原错。 */\n"
        "function genRetryLiveOnce(token) {\n"
        "  var d = player.detail;\n"
        "  if (!d || !d.live || !d.liveRetry || d.liveRetried) return false;\n"
        "  var src = findSource(d.liveRetry.srcId);\n"
        "  if (!src) return false;\n"
        "  var st = genStateFor(src);\n"
        "  var cap = (st.captured || {})[d.liveRetry.capKey];\n"
        "  if (!cap || !cap.src) return false;\n"
        "  d.liveRetried = true;\n"
        "  player.loadState = \"地址失效，重取新地址…\";\n"
        "  player.playError = \"\";\n"
        "  renderCenter();\n"
        "  genRunLazy(st, cap, d.liveRetry.base || \"\").then(function (v) {\n"
        "    if (token !== player.loadToken) return;\n"
        "    var live = genParseLiveResult(v);\n"
        "    if (!live) {\n"
        "      player.loadState = \"\";\n"
        "      player.playError = \"HLS 播失败（地址已失效，重取新地址也没算出播址，该主播可能已下播）。\";\n"
        "      pushLog({ label: \"播放·直播重取失败\", url: (d.episodes[0] && d.episodes[0].url) || \"\", ok: false, detail: player.playError, ms: 0 });\n"
        "      renderCenter();\n"
        "      return;\n"
        "    }\n"
        "    var play = genLiveHlsTwin(live.urls[0]) || live.urls[0];\n"
        "    d.episodes[0].url = play;\n"
        "    player.sources = [play];\n"
        "    player.srcIdx = 0;\n"
        "    cmsLoadHls(play, token);\n"
        "  }).catch(function (e) {\n"
        "    if (token !== player.loadToken) return;\n"
        "    player.loadState = \"\";\n"
        "    player.playError = \"HLS 播失败（地址已失效，重取新地址失败：\" + (e instanceof Error ? e.message : String(e)) + \"）。\";\n"
        "    renderCenter();\n"
        "  });\n"
        "  return true;\n"
        "}"
    )
    html = replace_once(html, old_play_live, new_play_live, "R3 genPlayLive+genRetryLiveOnce")

    # ---- R4: 调用点传 retry 信息 ----
    old_call = "        if (live) { genPlayLive(src, st, card, live); return; }"
    new_call = "        if (live) { genPlayLive(src, st, card, live, { srcId: src.id, capKey: \"LAZY:\" + marker.id, base: marker.base }); return; }"
    html = replace_once(html, old_call, new_call, "R4 genOpenCard retry info")

    # ---- R5: cmsLoadHls 致命错误——清单类失败先重取一次 ----
    old_err = (
        "    hls.on(HlsCtor.Events.ERROR, function (_ev, data) {\n"
        "      if (token !== player.loadToken) return;\n"
        "      if (!data || !data.fatal) return;\n"
        "      player.loadState = \"\";\n"
        "      var code = (data.response && data.response.code) ? (\"，HTTP \" + data.response.code) : \"\";\n"
        "      var msg = \"HLS 播失败（\" + (data.details || data.type || \"error\") + code + \"），地址可能已失效或被 CDN 拦截。\";\n"
        "      player.playError = msg;\n"
        "      pushLog({ label: \"播放·HLS 失败\", url: url, ok: false, detail: msg, ms: 0 });\n"
        "      renderCenter();\n"
        "    });"
    )
    new_err = (
        "    hls.on(HlsCtor.Events.ERROR, function (_ev, data) {\n"
        "      if (token !== player.loadToken) return;\n"
        "      if (!data || !data.fatal) return;\n"
        "      /* v48：直播清单类失败（地址可能已失效）先重取一次新地址；只试一次，\n"
        "         重取后仍失败才报错（附注）。非清单失败（解码等）直接报错。 */\n"
        "      var det = data.details || \"\";\n"
        "      var httpCode = (data.response && data.response.code) || 0;\n"
        "      var addrFail = det === \"manifestLoadError\" || det === \"levelLoadError\" || det === \"manifestParsingError\" || httpCode === 403 || httpCode === 404;\n"
        "      if (addrFail && player.detail && player.detail.live && genRetryLiveOnce(token)) return;\n"
        "      player.loadState = \"\";\n"
        "      var code = httpCode ? (\"，HTTP \" + httpCode) : \"\";\n"
        "      var msg = \"HLS 播失败（\" + (det || data.type || \"error\") + code + \"），地址可能已失效或被 CDN 拦截。\";\n"
        "      if (player.detail && player.detail.live && player.detail.liveRetried) msg += \"（已重取一次新地址仍失败，该主播可能已下播）\";\n"
        "      player.playError = msg;\n"
        "      pushLog({ label: \"播放·HLS 失败\", url: url, ok: false, detail: msg, ms: 0 });\n"
        "      renderCenter();\n"
        "    });"
    )
    html = replace_once(html, old_err, new_err, "R5 cmsLoadHls retry hook")

    # ---- R6: version ----
    html = replace_once(html, "var PLUGIN_VERSION = 47;", "var PLUGIN_VERSION = 48;", "R6 version")

    open(HTML, "w", encoding="utf-8").write(html)

    # ---- R7: manifest sha256 + version ----
    data = open(HTML, "rb").read()
    sha = hashlib.sha256(data).hexdigest()
    man = json.load(open(MANIFEST, encoding="utf-8"))
    man["reader"]["sha256"] = sha
    man["version"] = 48
    json.dump(man, open(MANIFEST, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("v48 patched OK; sha256=%s size=%d" % (sha, len(data)))
    print("manifest version=%s sha256=%s" % (man.get("version"), man["reader"]["sha256"]))


if __name__ == "__main__":
    main()
