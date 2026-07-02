"""Utsushi — Japanese text utilities for AI-answer observation.

日本語AI回答の観測に必要な日本語固有処理をまとめたモジュール（Utsushi独自追加）。

- NFKC正規化で全角/半角・互換文字を統一し、ブランド表記ゆれに強い照合を行う
- ブランドのエイリアス（カナ/英字の別名など）をまとめて1パターンで照合する
- 日本語/英語の極性語による簡易センチメント判定（英語のみだった実装の置き換え）
"""

from __future__ import annotations

import re
import unicodedata

# 英語の極性語（オリジナル実装からの後方互換のため保持）
_EN_POSITIVE = frozenset({"best", "leading", "recommended", "excellent", "top", "great", "trusted", "popular"})
_EN_NEGATIVE = frozenset({"lacks", "limited", "poor", "avoid", "outdated", "weak", "inferior"})

# 日本語の極性語（部分一致で評価。日本語は分かち書きしないため語幹の部分文字列で拾う）
_JP_POSITIVE = (
    "おすすめ", "お勧め", "人気", "定番", "最適", "優れ", "信頼", "高評価", "評価が高い",
    "便利", "充実", "使いやすい", "支持", "トップ", "リード", "強み", "好評",
)
_JP_NEGATIVE = (
    "不向き", "物足り", "弱い", "劣る", "不便", "課題", "欠点", "使いにくい",
    "評判が悪い", "限定的", "非対応", "避け", "古い", "イマイチ", "微妙",
)


def normalize_jp(text: str) -> str:
    """NFKC正規化。全角英数→半角、半角カナ→全角カナ等の表記ゆれを吸収する。"""
    return unicodedata.normalize("NFKC", text)


# 英数字のみのterm（境界ガードを付ける対象）
_ASCII_TERM_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .&'\-]*$")


def _term_pattern(term: str) -> str:
    """1つのterm用のパターン。英数字のみのtermには語境界ガードを付ける。

    日本語は分かち書きしないため境界を要求しないが、ラテン文字ブランド
    （Box, Notion等）は無関係な英単語の内部（Boxing, Notions）で誤ヒット
    しないよう、前後が英数字でないことを要求する。
    """
    esc = re.escape(term)
    if _ASCII_TERM_RE.match(term):
        return rf"(?<![A-Za-z0-9]){esc}(?![A-Za-z0-9])"
    return esc


def build_brand_pattern(brand: str, aliases: tuple[str, ...] = ()) -> re.Pattern[str]:
    """ブランド名＋エイリアスを1つの正規表現にまとめる（NFKC正規化済みテキスト向け）。

    長い語を優先して照合するため長さ降順で並べ替える。大文字小文字は無視。
    """
    terms = [normalize_jp(t) for t in (brand, *aliases) if t and t.strip()]
    unique = sorted(set(terms), key=len, reverse=True)
    if not unique:
        return re.compile(r"(?!x)x")  # 何にもマッチしないパターン
    return re.compile("|".join(_term_pattern(t) for t in unique), re.IGNORECASE)


def brand_mention_count(text: str, brand: str, aliases: tuple[str, ...] = ()) -> int:
    """テキスト中のブランド言及回数（エイリアス込み・NFKC正規化後）。"""
    pattern = build_brand_pattern(brand, aliases)
    return len(pattern.findall(normalize_jp(text)))


def brand_mentioned(text: str, brand: str, aliases: tuple[str, ...] = ()) -> bool:
    """ブランドが言及されているか（エイリアス込み・NFKC正規化後）。"""
    pattern = build_brand_pattern(brand, aliases)
    return pattern.search(normalize_jp(text)) is not None


def quick_sentiment(text: str) -> str:
    """日本語/英語両対応の簡易センチメント判定。

    オリジナルの ``\\b[a-z]+\\b`` トークン化は日本語を一切拾えず常にneutralになる。
    ここでは英語トークン集合の一致（後方互換）に加え、日本語極性語の部分一致を数える。
    """
    norm = normalize_jp(text)
    lower = norm.lower()
    en_words = set(re.findall(r"[a-z]+", lower))
    pos = len(_EN_POSITIVE & en_words) + sum(1 for w in _JP_POSITIVE if w in norm)
    neg = len(_EN_NEGATIVE & en_words) + sum(1 for w in _JP_NEGATIVE if w in norm)
    if pos > neg:
        return "positive"
    if neg > pos:
        return "negative"
    return "neutral"
