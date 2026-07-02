"""Utsushi — citability の日本語マーカー検出テスト（パターンレベル）。"""

from __future__ import annotations

import re

import geo_optimizer.core.citability as c


class TestJapaneseStatistics:
    def test_units_and_percent(self):
        assert c._STAT_RE.search("利用者は1,200人を超えた")
        assert c._STAT_RE.search("満足度は95％でした")  # 全角%
        assert c._STAT_RE.search("売上は3倍に増加")
        assert c._STAT_RE.search("導入実績は500社")

    def test_approximate_and_range(self):
        assert c._STAT_RE.search("約1000人が利用")
        assert c._STAT_RE.search("10件以上の事例")


class TestJapaneseAuthority:
    def test_authority_markers(self):
        for s in ["調査によると効果的", "研究によれば有意差がある", "専門家は推奨している", "データから明らかになった"]:
            assert c._AUTHORITY_RE.search(s), s

    def test_english_still_matches(self):
        assert c._AUTHORITY_RE.search("according to the report")


class TestJapaneseConnectivesHedge:
    def test_connectives(self):
        for s in ["したがって有効だ", "例えばこの事例", "一方で課題もある", "つまり結論はこうだ"]:
            assert c._CONNECTIVES.search(s), s

    def test_hedge(self):
        for s in ["効果があるかもしれない", "改善する可能性がある", "良いと思われる"]:
            assert c._HEDGE_RE.search(s), s


class TestJapaneseQuoteAttribution:
    def test_quote_with_attribution(self):
        assert c._QUOTE_ATTRIBUTION_RE.search("「これは効果的だ」と専門家が述べた")
        assert c._QUOTE_ATTRIBUTION_RE.search("「重要な指摘である」（出典: 白書）")

    def test_bare_quote_without_attribution_not_matched(self):
        # 出典のない裸の鉤括弧は引用属性として拾わない
        assert not c._QUOTE_ATTRIBUTION_RE.search("彼は「やあ」と言った程度の短文")

    def test_paren_without_source_marker_not_matched(self):
        # 出典らしさのない丸括弧（補足・ふりがな）は引用属性として拾わない
        assert not c._QUOTE_ATTRIBUTION_RE.search("「商品名はとても良い品質です」(補足)")
        assert not c._QUOTE_ATTRIBUTION_RE.search("「これは長めのテスト文章です」（ふりがな）")

    def test_paren_with_source_marker_matched(self):
        assert c._QUOTE_ATTRIBUTION_RE.search("「生産性が2倍になった」（2024年の調査より）")


class TestJapaneseSentenceSplit:
    def test_split_on_japanese_punctuation(self):
        parts = [s for s in re.split(r"[.!?。！？]+", "これは一文目です。これは二文目だ！") if s.strip()]
        assert len(parts) == 2
