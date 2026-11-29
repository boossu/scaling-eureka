#!/usr/bin/env python3
# v40: WASM soft-decode first-episode no-sound fix (QQ / v32-v33 pattern).
# Deviation (code + browser log): the WASM fallback audio element was created
# only in prepareAudioEarly(), AFTER the async fetch (~7s), when the tap
# gesture had expired (repro log: first play() actLeftMs=-4677, blessed=false
# at call time). It was never unlocked by the gesture; ep1 sound relied on
# muted-start + sync-unmute, which fails on the phone WebView.
# Fix (v32/v33 QQ pattern): unlock the element synchronously inside the tap
# gesture (tap drama card -> auto-play ep1, or tap an episode), then
# prepareAudioEarly reuses that already-unlocked element, only changing src.
# Only touches the WASM fallback audio path. Native MSE path, v33 reuse for
# other paths, category/chips/3-column, genNormCard/genNormEp, hg rule: untouched.
import re, sys

P = "plugin/video/video_reader.html"
s = open(P, encoding="utf-8").read()
orig = s

SILENT = ("data:audio/wav;base64,UklGRkQDAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YSADAACAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgA==")

# --- 1. Module-level unlock helper + silent WAV, before HevcFallbackPlayer ---
anchor = "function HevcFallbackPlayer(canvas, events) {"
assert anchor in s, "HevcFallbackPlayer anchor missing"
helper = (
    "/* v40 (QQ\u6a21\u5f0f)\uff1aWASM \u56de\u843d\u97f3\u9891\u7684\u624b\u52bf\u5185\u89e3\u9501\u3002\n"
    "   \u6b64\u524d\u56de\u843d\u97f3\u9891\u5143\u7d20\u53ea\u5728 prepareAudioEarly\uff08\u5f02\u6b65\u53d6\u6d41\u4e4b\u540e\u3001\u624b\u52bf\u5df2\u8fc7\u671f\uff09\u624d new Audio()\n"
    "   \u521b\u5efa\u3001\u4ece\u672a\u88ab\u70b9\u6309\u624b\u52bf\u89e3\u9501\uff0c\u9996\u96c6 play() \u5168\u9760\u9759\u97f3\u8d77\u64ad+\u540c\u6b65\u89e3\u97f3\u786c\u6491\uff0c\u624b\u673a WebView\n"
    "   \u4e0a\u9996\u96c6\u65e0\u58f0\uff08v32/v33 \u7684\u590d\u7528\u53ea\u5728\u64ad\u653e\u5668\u4f1a\u8bdd\u5185\u3001\u5143\u7d20\u672c\u8eab\u4ecd\u662f\u53d6\u6d41\u540e\u624d\u5efa\uff09\u3002\n"
    "   \u6539\u6210\uff1a\u5728\u7528\u6237\u70b9\u6309\u624b\u52bf\u91cc\uff08\u70b9\u5267\u5361\u8fdb\u8be6\u60c5\u81ea\u52a8\u64ad\u3001\u6216\u70b9\u96c6\uff09\u5148\u5efa\u5143\u7d20\u5e76\u4e0d\u9759\u97f3\u64ad\u4e00\u6bb5\n"
    "   \u65e0\u58f0\u97f3\u9891\u89e3\u9501\uff0cprepareAudioEarly \u76f4\u63a5\u590d\u7528\u8be5\u5df2\u89e3\u9501\u5143\u7d20\uff0c\u53ea\u6362 src \u4e0d\u91cd\u5efa\n"
    "   \uff08v32/v33 \u540c\u6b3e\uff1a\u4e00\u4e2a\u5143\u7d20\u3001\u624b\u52bf\u89e3\u9501\u3001\u8de8\u96c6\u590d\u7528\uff09\u3002\u539f\u751f MSE \u8def\u4e0d\u52a8\u3002 */\n"
    "var _FB_SILENT_WAV = \"" + SILENT + "\";\n"
    "var _fbUnlockedAudio = null;\n"
    "function unlockFallbackAudioInGesture() {\n"
    "  try {\n"
    "    if (!_fbUnlockedAudio) {\n"
    "      /* v40\uff1a\u53ea\u5728\u771f\u6b63\u9700\u8981\u65f6\u624d\u89e3\u9501\u2014\u2014\u5df2\u6709\u56de\u843d\u97f3\u9891\u5143\u7d20\uff08\u8de8\u96c6\u590d\u7528\u4e2d\u3001\u65e9\u5df2\u89e3\u9501\uff09\n"
    "         \u65f6\u65e0\u9700\u518d\u5efa\uff1b\u81ea\u52a8\u7eed\u64ad\uff08ended \u4e8b\u4ef6\u3001\u65e0\u624b\u52bf\uff09\u65f6\u4e5f\u65e0\u9700\u518d\u5efa\uff0c\u65e0\u624b\u52bf\u7684\u4e0d\u9759\u97f3\n"
    "         play \u4f1a\u88ab\u62e6\uff08\u5f92\u589e block\uff09\uff0c\u76f4\u63a5\u8df3\u8fc7\u3002 */\n"
    "      if (typeof player !== \"undefined\" && player.fallback && player.fallback.audio) return;\n"
    "      if (typeof navigator !== \"undefined\" && navigator.userActivation && !navigator.userActivation.isActive) return;\n"
    "      var a = new Audio();\n"
    "      a.preload = \"auto\";\n"
    "      /* v40\uff1a\u624b\u52bf\u5185\u4e0d\u9759\u97f3\u64ad\u65e0\u58f0\u97f3\u9891\u2014\u2014\u5e26\u624b\u52bf\u7684\u4e0d\u9759\u97f3 play \u624d\u80fd\u89e3\u9501\u5143\u7d20\uff08\u9759\u97f3\u64ad\n"
    "         \u4e0d\u6388\u65e0\u58f0\u64ad\u653e\u6743\u9650\uff0c\u7b49\u4e8e\u6ca1\u89e3\u9501\uff09\u3002\u65e0\u58f0\u97f3\u9891\u672c\u8eab\u4e0d\u51fa\u58f0\u3002 */\n"
    "      a.muted = false;\n"
    "      a.src = _FB_SILENT_WAV;\n"
    "      _fbUnlockedAudio = a;\n"
    "      var p = a.play();\n"
    "      if (p && p.catch) p.catch(function () {});\n"
    "    }\n"
    "  } catch (e) {}\n"
    "}\n\n"
)
s = s.replace(anchor, helper + anchor, 1)

# --- 2. prepareAudioEarly: adopt the gesture-unlocked element ---
old = (
    "  var audio = this.audio;\n"
    "  if (!audio) {\n"
    "    audio = new Audio();\n"
    "    audio.preload = \"auto\";\n"
)
new = (
    "  var audio = this.audio;\n"
    "  if (!audio) {\n"
    "    /* v40 (QQ\u6a21\u5f0f)\uff1a\u624b\u52bf\u5185\u5df2\u89e3\u9501\u7684\u5143\u7d20\u76f4\u63a5\u590d\u7528\uff08\u53ea\u6362 src \u4e0d\u91cd\u5efa\uff09\uff1b\u6ca1\u6709\u624d\u65b0\u5efa\u3002\n"
    "       \u65b0\u5efa\u5206\u652f\u4e0e v30 \u4e00\u5b57\u4e0d\u5dee\u3002 */\n"
    "    if (typeof _fbUnlockedAudio !== \"undefined\" && _fbUnlockedAudio) {\n"
    "      audio = _fbUnlockedAudio;\n"
    "      _fbUnlockedAudio = null; /* \u5143\u7d20\u5f52\u64ad\u653e\u5668\u6240\u6709\uff0c\u6b64\u540e\u7531\u64ad\u653e\u5668\u590d\u7528/\u9500\u6bc1 */\n"
    "    } else {\n"
    "      audio = new Audio();\n"
    "      audio.preload = \"auto\";\n"
    "    }\n"
)
assert old in s, "prepareAudioEarly creation block missing"
s = s.replace(old, new, 1)

# --- 3a. playEpisode: unlock in the episode-tap / next / prev gesture ---
old = (
    "function playEpisode(index, opts) {\n"
    "  var detail = currentDetail;\n"
    "  if (!detail || !detail.episodes[index]) return;\n"
    "  var token = ++player.loadToken;\n"
)
new = (
    "function playEpisode(index, opts) {\n"
    "  var detail = currentDetail;\n"
    "  if (!detail || !detail.episodes[index]) return;\n"
    "  /* v40 (QQ\u6a21\u5f0f)\uff1a\u70b9\u96c6/\u4e0b\u4e00\u96c6\u624b\u52bf\u91cc\u5148\u89e3\u9501\u56de\u843d\u97f3\u9891\u5143\u7d20\uff08\u89c1 unlockFallbackAudioInGesture\uff09\u3002 */\n"
    "  unlockFallbackAudioInGesture();\n"
    "  var token = ++player.loadToken;\n"
)
assert old in s, "playEpisode anchor missing"
s = s.replace(old, new, 1)

# --- 3b. hgOpenDetail: unlock in the drama-card tap gesture (auto-play ep1) ---
old = (
    "function hgOpenDetail(card) {\n"
    "  currentDetail = { title: card.title, cover: card.cover, intro: card.desc, episodes: [], hongguo: true, seriesId: card.ref, freeCount: 0 };\n"
)
new = (
    "function hgOpenDetail(card) {\n"
    "  /* v40 (QQ\u6a21\u5f0f)\uff1a\u70b9\u5267\u5361\u624b\u52bf\u91cc\u5148\u89e3\u9501\u56de\u843d\u97f3\u9891\u5143\u7d20\u2014\u2014\u8be6\u60c5\u81ea\u52a8\u64ad\u7b2c 1 \u96c6\u65f6\u624b\u52bf\u5df2\u8fc7\u671f\u3002 */\n"
    "  unlockFallbackAudioInGesture();\n"
    "  currentDetail = { title: card.title, cover: card.cover, intro: card.desc, episodes: [], hongguo: true, seriesId: card.ref, freeCount: 0 };\n"
)
assert old in s, "hgOpenDetail anchor missing"
s = s.replace(old, new, 1)

# --- 3c. genOpenCard: unlock in the generic card-tap gesture (auto-play ep1) ---
old = (
    "function genOpenCard(srcId, card) {\n"
    "  var src = findSource(srcId);\n"
)
new = (
    "function genOpenCard(srcId, card) {\n"
    "  /* v40 (QQ\u6a21\u5f0f)\uff1a\u70b9\u5361\u624b\u52bf\u91cc\u5148\u89e3\u9501\u56de\u843d\u97f3\u9891\u5143\u7d20\uff08\u540c hgOpenDetail\uff09\u3002 */\n"
    "  unlockFallbackAudioInGesture();\n"
    "  var src = findSource(srcId);\n"
)
assert old in s, "genOpenCard anchor missing"
s = s.replace(old, new, 1)

# --- 4. Bump PLUGIN_VERSION 39 -> 40 ---
old = "var PLUGIN_VERSION = 39;"
assert old in s, "PLUGIN_VERSION anchor missing"
s = s.replace(old, "var PLUGIN_VERSION = 40;", 1)

assert s != orig, "no change"
open(P, "w", encoding="utf-8").write(s)
print("v40 patch applied OK")
