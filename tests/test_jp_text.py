"""Utsushi — 日本語テキストユーティリティと日本語観測のテスト。

実ネットワークは使わず、LLM呼び出しはモックする。
"""

from __future__ import annotations

from unittest.mock import patch

from geo_optimizer.core.citations import _QUERY_TEMPLATES, run_citation_check
from geo_optimizer.core.jp_text import (
    brand_mention_count,
    brand_mentioned,
    normalize_jp,
    quick_sentiment,
)
from geo_optimizer.core.llm_client import LLMResponse
from geo_optimizer.core.prompt_library import BUILTIN_PROMPTS, run_prompt_library


class TestNormalizeAndMatch:
    def test_nfkc_unifies_fullwidth(self):
        # 全角英数は半角へ正規化され、表記ゆれを越えて一致する
        assert normalize_jp("ＡＢＣ１２３") == "ABC123"
        assert brand_mentioned("ＡＣＭＥの評判は良い", "ACME")

    def test_halfwidth_kana_matches_fullwidth(self):
        # 半角カナ → 全角カナに正規化され一致
        assert brand_mentioned("ｱｸﾒは人気です", "アクメ")

    def test_alias_matching(self):
        text = "弊社ではマネフォを使っています。"
        assert not brand_mentioned(text, "マネーフォワード")
        assert brand_mentioned(text, "マネーフォワード", aliases=("マネフォ",))

    def test_mention_count_with_alias(self):
        text = "freeeとフリーは同じ。freeeは便利。"
        assert brand_mention_count(text, "freee", aliases=("フリー",)) == 3

    def test_english_backward_compat(self):
        assert brand_mentioned("Acme is one option.", "Acme")

    def test_latin_brand_not_matched_inside_word(self):
        # 英字ブランドは無関係な英単語の内部で誤ヒットしない（境界ガード）
        assert not brand_mentioned("Boxing news today", "Box")
        assert not brand_mentioned("Use a Notebook app", "Note")
        assert brand_mentioned("Box is a storage service", "Box")
        # 日本語文中の英字ブランドは前後が非英数字なので従来どおりヒット
        assert brand_mentioned("freeeと弥生が定番です", "freee")


class TestQuickSentiment:
    def test_japanese_positive(self):
        assert quick_sentiment("このサービスはおすすめで人気です。") == "positive"

    def test_japanese_negative(self):
        assert quick_sentiment("使いにくいし機能も限定的で物足りない。") == "negative"

    def test_japanese_neutral(self):
        assert quick_sentiment("いくつかの選択肢があります。") == "neutral"

    def test_english_still_works(self):
        # 後方互換：英語回答でも極性を判定できる
        assert quick_sentiment("This is the best recommended tool.") == "positive"


class TestJapaneseQueries:
    def test_builtin_prompts_are_japanese(self):
        flat = [q for qs in BUILTIN_PROMPTS.values() for q in qs]
        assert any("おすすめ" in q for q in flat)
        # 主要intentキーは維持
        for key in ("discovery", "comparison", "recommendation"):
            assert key in BUILTIN_PROMPTS

    def test_citation_templates_japanese_and_count(self):
        assert len(_QUERY_TEMPLATES) == 3
        assert all("{topic}" in t for t in _QUERY_TEMPLATES)
        assert any("おすすめ" in t for t in _QUERY_TEMPLATES)

    def test_citation_check_matches_japanese_brand(self):
        with patch("geo_optimizer.core.citations.query_llm") as mock_q:
            mock_q.return_value = LLMResponse(
                text="会計freeeがおすすめです。詳しくは https://freee.co.jp を参照。",
                model="sonar",
                provider="perplexity",
                citations=["https://freee.co.jp/guide"],
            )
            result = run_citation_check(
                "freee", "freee.co.jp", topic="クラウド会計ソフト", provider="perplexity", api_key="pk-test"
            )
        assert result.queries_run == 3
        assert result.brand_mention_rate == 1.0
        assert result.domain_citation_rate == 1.0
        assert result.verdict == "strong"

    def test_prompt_library_japanese_sentiment(self):
        mock_resp = LLMResponse(text="アクメは人気で使いやすいと評判です。", provider="mock", model="m")
        with patch("geo_optimizer.core.prompt_library.query_llm", return_value=mock_resp):
            result = run_prompt_library("アクメ", topic="CRM")
        assert result.mention_rate == 1.0
        assert result.avg_sentiment_score > 0
