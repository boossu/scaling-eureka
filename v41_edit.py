#!/usr/bin/env python3
# v41: HLS like 红果 — fix muted HLS playback + stuck "playing" center prompt.
#
# A) HLS muted (user: "hls要和红果播放一样 把静音播放修一下", "下一集也要修").
#    Deviation (code + browser repro):
#    - 红果 MSE calls nativeKickPlay only AFTER data is buffered (2nd video SB
#      updateend: init + first media segment appended). HLS called it with NO
#      data: loadNative() kicks right after v.src/v.load(), and cmsLoadHls
#      kicks on MANIFEST_PARSED (manifest only, no media yet).
#    - The 'playing'-time unmute fallback was gated on !_nativeAutoUnmuted,
#      but nativeKickPlay already sets _nativeAutoUnmuted=true — so if the
#      phone platform player re-mutes at start-of-playback (sync unmute
#      doesn't stick), the fallback could NEVER rescue it: dead code.
#    - Browser repro (v41_hls_timing_repro, desktop Chromium): no-data kick
#      IS audible there (RMS 0.089), so the timing alone doesn't explain the
#      phone mute — the phone WebView/platform player is the difference.
#      Fix = make HLS structurally identical to 红果 (play only with data
#      present) + ungate the 'playing' unmute fallback, so a stuck-muted
#      video is unmuted the moment it is playing. Both reuse the existing
#      nativeKickPlay mechanism; nothing new invented.
#    - Scope: HLS two paths only (native via loadNative(true), hls.js via
#      MANIFEST_PARSED). mp4 direct, 红果 MSE/WASM, v33 reuse, v40 gesture
#      unlock, P3, category/chips/3-col, genNormCard/Ep: untouched.
#    - Episode-change coverage: the fix sits in the shared entries
#      (loadNative / cmsLoadHls / 'playing' handler), so ep1, ep2
#      (auto-advance) and ep3 (manual next) all take it.
#
# B) Stuck center prompt (user: "点击下一集时 有时屏幕中间会出现一行字
#    播放视频迟迟不散去").
#    The center line is renderCenter's .center-load text (e.g. "正在取播址…",
#    "正在加载 HLS…", "正在加载…"). It sticks when:
#    - setPlaying() only calls renderCenter() on CHANGE; if 'playing' fires
#      while player.playing is already true, no re-render, stale text stays.
#    - onVidTime/hideCenterBtn() only removes the .center-play BUTTON, never
#      a .center-load div.
#    - genRunLazy's .then clears loadState but never calls renderCenter().
#    Fix (prompt show/hide logic ONLY, playback untouched):
#    - 'playing' handler: any load text is stale once the video is playing —
#      clear it + renderCenter.
#    - onVidTime: clock advancing (timeupdate = time changed) + load text
#      present => clear it + renderCenter.
#    - renderCenter: a load text may cover the picture at most 20s; after
#      that it is cleared (shows the play button instead) — a reasonable
#      upper bound, never indefinite.
import re, sys

P = "plugin/video/video_reader.html"
s = open(P, encoding="utf-8").read()
orig = s

# --- A1. Helper kickNativeWhenReady, right after nativeKickPlay ---
old = (
    "function nativeKickPlay(video) {\n"
    "  if (!video) return null;\n"
    "  video.muted = true;\n"
    "  player.muted = true;\n"
    "  var p = video.play();\n"
    "  if (!player._nativeAutoUnmuted && !player._fbUserMuted) {\n"
    "    player._nativeAutoUnmuted = true;\n"
    "    video.muted = false;\n"
    "    player.muted = false;\n"
    "  }\n"
    "  return p;\n"
    "}\n"
)
assert old in s, "nativeKickPlay anchor missing"
new = old + (
    "\n"
    "/* v41 (HLS 和红果同款)：有数据才起播。红果 MSE 在第 2 次视频 SB updateend\n"
    "   （init + 首个媒体段已 append）才调 nativeKickPlay；HLS 原先在完全没数据时\n"
    "   就调（loadNative 设 src 后立即、MANIFEST_PARSED 后立即）。手机平台播放器在无数据时起播、\n"
    "   同步解音贴不上去时，声道会一直静音。等有数据（canplay）再调，起播与解音同一时刻，方与红果一致。\n"
    "   只用于 HLS 两路；mp4 直链与红果不动。 */\n"
    "function kickNativeWhenReady(video, token) {\n"
    "  if (!video) return;\n"
    "  var kick = function () {\n"
    "    if (token !== player.loadToken) return;\n"
    "    var p = nativeKickPlay(video);\n"
    "    if (p) p.catch(function () { player.needGesture = true; renderCenter(); });\n"
    "  };\n"
    "  if (video.readyState >= 3) { kick(); return; }\n"
    "  video.addEventListener(\"canplay\", function h() { kick(); }, { once: true });\n"
    "}\n"
)
s = s.replace(old, new, 1)

# --- A2. loadNative(waitForData): HLS waits for data, others unchanged ---
old = (
    "function loadNative() {\n"
    "  var E = playerEls();\n"
    "  var v = E.video;\n"
    "  v.src = player.sources[player.srcIdx] || \"\";\n"
    "  v.load();\n"
    "  /* v28：原生默认静音起播 + 同步自动解音（nativeKickPlay），手势过期也不被拦。 */\n"
    "  var p = nativeKickPlay(v);\n"
    "  if (p) p.catch(function () { player.needGesture = true; renderCenter(); });\n"
    "}\n"
)
assert old in s, "loadNative anchor missing"
new = (
    "function loadNative(waitForData) {\n"
    "  var E = playerEls();\n"
    "  var v = E.video;\n"
    "  v.src = player.sources[player.srcIdx] || \"\";\n"
    "  v.load();\n"
    "  /* v28：原生默认静音起播 + 同步自动解音（nativeKickPlay），手势过期也不被拦。 */\n"
    "  /* v41：HLS 与红果同款——有数据才起播（kickNativeWhenReady）；mp4 直链\n"
    "     不传 waitForData，走原先的立即起播，不动。 */\n"
    "  if (waitForData) { kickNativeWhenReady(v, player.loadToken); return; }\n"
    "  var p = nativeKickPlay(v);\n"
    "  if (p) p.catch(function () { player.needGesture = true; renderCenter(); });\n"
    "}\n"
)
s = s.replace(old, new, 1)

# --- A3a. genPlayDirectUrl: HLS native branch waits for data ---
old = (
    "  if (cmsIsHlsUrl(url)) {\n"
    "    if (cmsCanPlayHlsNative()) { setMode(\"native\"); loadNative(); }\n"
    "    else { cmsLoadHls(url, token); }\n"
    "    return Promise.resolve();\n"
    "  }\n"
)
assert old in s, "genPlayDirectUrl HLS anchor missing"
new = (
    "  if (cmsIsHlsUrl(url)) {\n"
    "    if (cmsCanPlayHlsNative()) { setMode(\"native\"); loadNative(true); } /* v41：HLS 有数据才起播 */\n"
    "    else { cmsLoadHls(url, token); }\n"
    "    return Promise.resolve();\n"
    "  }\n"
)
s = s.replace(old, new, 1)

# --- A3b. cmsLoadCurrentEpisode: HLS native branch waits for data ---
old = (
    "  if (cmsIsHlsUrl(url)) {\n"
    "    if (cmsCanPlayHlsNative()) {\n"
    "      setMode(\"native\");\n"
    "      loadNative();\n"
    "    } else {\n"
    "      cmsLoadHls(url, token);\n"
    "    }\n"
    "    return Promise.resolve();\n"
    "  }\n"
)
assert old in s, "cmsLoadCurrentEpisode HLS anchor missing"
new = (
    "  if (cmsIsHlsUrl(url)) {\n"
    "    if (cmsCanPlayHlsNative()) {\n"
    "      setMode(\"native\");\n"
    "      loadNative(true); /* v41：HLS 有数据才起播 */\n"
    "    } else {\n"
    "      cmsLoadHls(url, token);\n"
    "    }\n"
    "    return Promise.resolve();\n"
    "  }\n"
)
s = s.replace(old, new, 1)

# --- A4. cmsLoadHls MANIFEST_PARSED: kick only when data is present ---
old = (
    "    hls.on(HlsCtor.Events.MANIFEST_PARSED, function () {\n"
    "      if (token !== player.loadToken) return;\n"
    "      player.loadState = \"\";\n"
    "      var v = playerEls().video;\n"
    "      /* v28：原生默认静音起播 + 同步自动解音（nativeKickPlay）。 */\n"
    "      var p = nativeKickPlay(v);\n"
    "      if (p) p.catch(function () { player.needGesture = true; renderCenter(); });\n"
    "      renderCenter();\n"
    "    });\n"
)
assert old in s, "cmsLoadHls MANIFEST_PARSED anchor missing"
new = (
    "    hls.on(HlsCtor.Events.MANIFEST_PARSED, function () {\n"
    "      if (token !== player.loadToken) return;\n"
    "      player.loadState = \"\";\n"
    "      var v = playerEls().video;\n"
    "      /* v41：HLS 与红果同款——清单到了不等于有数据，等 canplay 再起播\n"
    "         （kickNativeWhenReady；v28 的静音起播+同步解音仍在里面）。 */\n"
    "      kickNativeWhenReady(v, token);\n"
    "      renderCenter();\n"
    "    });\n"
)
s = s.replace(old, new, 1)

# --- A5 + B (playing handler): clear stale load text; ungated unmute fallback ---
old = (
    "  E.video.addEventListener(\"playing\", function () {\n"
    "    setPlaying(true); setAudioStatus(\"ok\"); hideCenterBtn();\n"
    "    /* v28：原生路自动解音兜底（与 WASM \"playing\" 处理器同款；同步解音\n"
    "       已在 nativeKickPlay 里做，这里只防 play() 时还没解上的情况。\n"
    "       每集只自动一次，尊重用户显式静音）。 */\n"
    "    if (!player._nativeAutoUnmuted && E.video.muted && !player._fbUserMuted) {\n"
    "      player._nativeAutoUnmuted = true;\n"
    "      E.video.muted = false;\n"
    "      player.muted = false;\n"
    "    }\n"
)
assert old in s, "playing handler anchor missing"
new = (
    "  E.video.addEventListener(\"playing\", function () {\n"
    "    /* v41：视频已在播——任何中央加载文字都是陈旧的，立即清掉。setPlaying\n"
    "       只在状态变化时才 renderCenter；playing 已是 true 时它不再重画，\n"
    "       旧文字会一直盖在画面上（“下一集中央提示迟迟不散”）。 */\n"
    "    var hadLoadText = !!player.loadState;\n"
    "    if (hadLoadText) player.loadState = \"\";\n"
    "    setPlaying(true); setAudioStatus(\"ok\"); hideCenterBtn();\n"
    "    if (hadLoadText) renderCenter();\n"
    "    /* v41：原生路自动解音兜底——不再以 _nativeAutoUnmuted 为门。nativeKickPlay\n"
    "       已把它置 true，若手机平台播放器在起播时又把静音贴回去，这道兜底原先\n"
    "       永远跑不到；现只要在播仍静音且非用户显式静音就解开（与 WASM kickAudio\n"
    "       的“在播仍静音即解音”同款；每集只自动一次仍由 muted=false 本身保证，\n"
    "       解开后条件即不再成立）。 */\n"
    "    if (E.video.muted && !player._fbUserMuted) {\n"
    "      player._nativeAutoUnmuted = true;\n"
    "      E.video.muted = false;\n"
    "      player.muted = false;\n"
    "    }\n"
)
s = s.replace(old, new, 1)

# --- B1. onVidTime: clock advancing + stale load text => clear it ---
old = (
    "  var onVidTime = function () {\n"
    "    var v = E.video;\n"
    "    if (!v.paused && v.currentTime > 0) hideCenterBtn();\n"
)
assert old in s, "onVidTime anchor missing"
new = (
    "  var onVidTime = function () {\n"
    "    var v = E.video;\n"
    "    if (!v.paused && v.currentTime > 0) {\n"
    "      hideCenterBtn();\n"
    "      /* v41：有时钟走字 = 视频真在播，中央加载文字必是陈旧的（playing 事件\n"
    "         已触发过、player.playing 已是 true 时 setPlaying 不再重画，旧文字\n"
    "         就一直盖着）。timeupdate 只在时间变化时才触发，卡住的 seek 不会\n"
    "         误清真正还在加载的提示。 */\n"
    "      if (player.loadState) { player.loadState = \"\"; renderCenter(); }\n"
    "    }\n"
)
s = s.replace(old, new, 1)

# --- B2. renderCenter: 20s upper bound on the center load text ---
old = (
    "function renderCenter() {\n"
    "  var E = playerEls();\n"
    "  var c = E.center;\n"
    "  c.innerHTML = \"\";\n"
)
assert old in s, "renderCenter anchor missing"
new = (
    "/* v41：中央加载文字上限——换集后加载文字最长盖 20 秒，超时即清（取址/取流\n"
    "   慢时文字本应随起播消失，但起播事件没来时它会无限盖着）。只管中央提示\n"
    "   的显示，不管播放本身；每次重画都重新计时。 */\n"
    "var centerLoadTimer = 0;\n"
    "var centerLoadStamp = \"\";\n"
    "function renderCenter() {\n"
    "  clearTimeout(centerLoadTimer);\n"
    "  var E = playerEls();\n"
    "  var c = E.center;\n"
    "  c.innerHTML = \"\";\n"
)
s = s.replace(old, new, 1)

old = (
    "  if (player.loadState) {\n"
    "    c.appendChild(el(\"div\", \"center-load\", player.loadState));\n"
    "    return;\n"
    "  }\n"
)
assert old in s, "renderCenter loadState anchor missing"
new = (
    "  if (player.loadState) {\n"
    "    c.appendChild(el(\"div\", \"center-load\", player.loadState));\n"
    "    centerLoadStamp = player.loadState;\n"
    "    centerLoadTimer = setTimeout(function () {\n"
    "      if (player.loadState && player.loadState === centerLoadStamp) {\n"
    "        player.loadState = \"\";\n"
    "        renderCenter();\n"
    "      }\n"
    "    }, 20000);\n"
    "    return;\n"
    "  }\n"
)
s = s.replace(old, new, 1)

# --- 5. Bump PLUGIN_VERSION 40 -> 41 ---
old = "var PLUGIN_VERSION = 40;"
assert old in s, "PLUGIN_VERSION anchor missing"
s = s.replace(old, "var PLUGIN_VERSION = 41;", 1)

assert s != orig, "no change"
open(P, "w", encoding="utf-8").write(s)
print("v41 patch applied OK")
