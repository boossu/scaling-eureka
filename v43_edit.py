# v43_edit.py — video plugin v43: three generic fixes, nothing else.
# 1) genNormEp: episode number from the STRIPPED title (rule titles often carry
#    <font size="1"> etc.; matching the raw title yields 1 for every episode).
# 2) genLoadCategory: keep last-seen filter chips when a replace-load (page 2+,
#    rule pager / refreshPage) returns none — category chips survive pagination.
# 3) Stale-load guard: genLoadCategory/genLoadSearch .then/.catch render only
#    when this source is still current and still exists; genOpenPage empty/.catch
#    return early when the detail is no longer current.
import io, json, hashlib, sys

HTML = "plugin/video/video_reader.html"
MANIFEST = "plugin/video/manifest.json"

with io.open(HTML, encoding="utf-8") as f:
    s = f.read()

def rep(old, new, count=1):
    global s
    n = s.count(old)
    assert n == count, "anchor count %d != %d for: %r" % (n, count, old[:90])
    s = s.replace(old, new)

# ---- 1. genNormEp: strip HTML before taking the first number ----
rep(
"""  var m = title.match(/(\\d+)/);
  var num = m ? parseInt(m[1], 10) : (i + 1);""",
"""  /* v43：集号从去标签后的标题里取——规则常在标题里包 <font size="1"> 这类带数字的
     属性，直接对原串取首个数字会全取成 1（如影视工厂 22 集全是 1）。 */
  var m = genStripHtml(title).match(/(\\d+)/);
  var num = m ? parseInt(m[1], 10) : (i + 1);""")

# ---- 2a. snapshot previous cards BEFORE the replace-load clears st.cards ----
# genLoadCategory clears st.cards = [] up-front (loading state) and only fills
# it in the async .then; reading st.cards there would always find []. The
# previous page's chips must be snapshotted here, before the clear.
rep(
"""  if (!append) st.cards = [];
  renderGenBrowse(src);""",
"""  /* v43：替换加载先清空 st.cards 再异步取数；上一页的 chips 须在清空前快照，
     否则 .then 里 st.cards 已是空数组、没东西可留。 */
  var prevCardsV43 = st.cards.slice();
  if (!append) st.cards = [];
  renderGenBrowse(src);""")

# ---- 2. genLoadCategory: preserve last-seen filter chips on replace-load ----
# Filter chips are the rule's scroll_button items (col_type in the RAW value).
# The cover/desc test alone is not enough: a retry/status row (text_center_1)
# is also coverless/desc-less and would falsely count as "the new page has
# chips" (e.g. 影视工厂 page 2 with the site unreachable returns only the retry
# row, and the 5 type chips would still be lost). So: only a scroll_button in
# the new response counts as fresh filters; otherwise carry forward the previous
# chip-like items, de-duplicated by normalised title (covers rules whose filters
# are not scroll_button, so a page-1 reload never doubles them).
rep(
"""    st.cards = append ? st.cards.concat(cards) : cards;
    st.hasMore = cards.length > 0;""",
"""    /* v43：规则只在第 1 页发筛选 chips，第 2 页起只回列表；重取替换
       （append=false，如规则自带“下一页”/refreshPage）时，新响应里没有筛选
       chips 就把上一次的 chips 留在列表顶部，类别不消失。追加时旧 chips 本来
       就在 st.cards 里，不用补；新响应自带筛选 chips 时（第 1 页/切分类）
       直接用新的。 */
    if (!append) {
      var newHasFilters = false;
      for (var j = 0; j < value.length; j++) {
        var vo = value[j];
        if (vo && typeof vo === "object" && vo.col_type === "scroll_button") { newHasFilters = true; break; }
      }
      if (!newHasFilters) {
        var newTitles = {};
        for (var m = 0; m < cards.length; m++) newTitles[genStripHtml(cards[m].title).replace(/^[✓✔]\\s*/, "").trim()] = true;
        var prevChips = prevCardsV43.filter(function (c) {
          if (c.cover || c.desc) return false;
          return !newTitles[genStripHtml(c.title).replace(/^[✓✔]\\s*/, "").trim()];
        });
        if (prevChips.length > 0) cards = prevChips.concat(cards);
      }
    }
    st.cards = append ? st.cards.concat(cards) : cards;
    st.hasMore = cards.length > 0;""")

# ---- 3a. genLoadCategory .then: stale-load guard ----
rep(
"""    st.hasMore = cards.length > 0;
    st.loading = false; st.error = "";
    renderGenBrowse(src);""",
"""    st.hasMore = cards.length > 0;
    st.loading = false; st.error = "";
    /* v43：过期加载回调不抢渲染——切走/删源后慢加载才回来时，只更新 state，
       不把旧状态渲染进共用列表、不把 genCur 指回已删的源。 */
    if (genCur === srcId && findSource(srcId)) renderGenBrowse(src);""")

# ---- 3b. genLoadCategory + genLoadSearch .catch: same guard (identical bodies) ----
rep(
"""  }).catch(function (e) {
    st.loading = false;
    st.error = e instanceof Error ? e.message : String(e);
    renderGenBrowse(src);
  });""",
"""  }).catch(function (e) {
    st.loading = false;
    st.error = e instanceof Error ? e.message : String(e);
    /* v43：过期加载回调不抢渲染（同 .then）。 */
    if (genCur === srcId && findSource(srcId)) renderGenBrowse(src);
  });""", count=2)

# ---- 3c. genLoadSearch .then: same guard ----
rep(
"""    st.searchNote = cards.length === 0 ? ("搜「" + q + "」没有结果（站方就是这么匹配的，换个剧名试试）") : "";
    renderGenBrowse(src);""",
"""    st.searchNote = cards.length === 0 ? ("搜「" + q + "」没有结果（站方就是这么匹配的，换个剧名试试）") : "";
    /* v43：过期加载回调不抢渲染（同 genLoadCategory）。 */
    if (genCur === srcId && findSource(srcId)) renderGenBrowse(src);""")

# ---- 3d. genOpenPage empty-result: stale-detail guard ----
rep(
"""    if (eps.length === 0) {
      showToast("详情没有取到集数（" + pageName + " 页返回空）");
      showView("browse");
      return;
    }""",
"""    if (eps.length === 0) {
      /* v43：过期详情回调不踢人——已不在这个详情页时不回列表。 */
      if (!currentDetail || !currentDetail.generic || currentDetail.genRef !== card.ref) return;
      showToast("详情没有取到集数（" + pageName + " 页返回空）");
      showView("browse");
      return;
    }""")

# ---- 3e. genOpenPage .catch: stale-detail guard (anchored by following genOpenCard) ----
rep(
"""  }).catch(function (e) {
    showToast("打开失败（" + src.title + "）：" + (e instanceof Error ? e.message : String(e)));
    showView("browse");
  });
}
function genOpenCard(srcId, card) {""",
"""  }).catch(function (e) {
    /* v43：过期详情回调不踢人（同空结果分支）。 */
    if (!currentDetail || !currentDetail.generic || currentDetail.genRef !== card.ref) return;
    showToast("打开失败（" + src.title + "）：" + (e instanceof Error ? e.message : String(e)));
    showView("browse");
  });
}
function genOpenCard(srcId, card) {""")

# ---- Version 42 -> 43 ----
rep("PLUGIN_VERSION = 42", "PLUGIN_VERSION = 43")
assert s.count("PLUGIN_VERSION = 43") == 1, "version bump count wrong"

with io.open(HTML, "w", encoding="utf-8") as f:
    f.write(s)

sha = hashlib.sha256(s.encode("utf-8")).hexdigest()
with io.open(MANIFEST, encoding="utf-8") as f:
    m = json.load(f)
assert m.get("version") == 42, "manifest version is %r, expected 42" % (m.get("version"),)
m["version"] = 43
m["reader"]["sha256"] = sha
with io.open(MANIFEST, "w", encoding="utf-8") as f:
    json.dump(m, f, ensure_ascii=False, indent=2)
    f.write("\n")
print("v43 applied. html bytes=%d sha256=%s" % (len(s.encode("utf-8")), sha))
