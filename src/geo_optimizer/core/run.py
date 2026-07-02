"""Utsushi — 統合パイプライン（観測 → 監査 → 診断）。

`utsushi run` の中核。観測（Share of AI Voice）と監査（GEOスコア）を実行し、
「AI回答での露出の弱点」を「監査スコアの欠落カテゴリ」に因果で結びつけて
日本語の診断（観測→原因→改善）を生成する。

この「観測と改善の一気通貫」がUtsushiの差別化点。otterly（観測と提案が分離）や
ミエルカGEO（改善未実装）に対し、Utsushiは観測の弱点と改善箇所を1つに繋ぐ。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from geo_optimizer.core.voice import Competitor, run_share_of_voice
from geo_optimizer.models.results import AuditResult, ShareOfVoiceResult

# 監査カテゴリの満点（geo-optimizer のスコアリングルーブリック準拠）
_CATEGORY_MAX = {
    "robots": 18,
    "llms": 18,
    "schema": 16,
    "meta": 14,
    "content": 12,
    "brand_entity": 10,
    "signals": 6,
    "ai_discovery": 6,
}
# カテゴリの日本語表示名
_CATEGORY_JA = {
    "robots": "AIクローラー許可（robots.txt）",
    "llms": "llms.txt（AI向けインデックス）",
    "schema": "構造化データ（JSON-LD）",
    "meta": "メタタグ",
    "content": "コンテンツの質・構造",
    "brand_entity": "ブランド/エンティティ",
    "signals": "技術シグナル",
    "ai_discovery": "AI Discovery",
}
# カテゴリ別の改善アクション（引用されやすくする観点）
_CATEGORY_ACTION = {
    "robots": "robots.txt でAIクローラー（GPTBot/ClaudeBot/PerplexityBot等）を許可する",
    "llms": "llms.txt を設置し、主要ページを構造化してAIに案内する（utsushi llms）",
    "schema": "FAQPage / Article の JSON-LD 構造化データを追加し、引用されやすくする",
    "meta": "title・description・canonical・Open Graph を整える",
    "content": "出典・統計・引用を明記し、本文を厚く構造化する（GEO論文で実証された手法）",
    "brand_entity": "Organization スキーマに sameAs（Wikipedia/Wikidata等）を追加し実体を明確化する",
    "signals": "lang属性・RSS/Atom・更新日時など技術シグナルを整える",
    "ai_discovery": ".well-known/ai.txt 等のAI Discoveryファイルを用意する",
}


@dataclass
class Diagnosis:
    """観測→原因→改善 を結ぶ1件の診断。"""

    headline: str  # 観測上の問題
    cause: str  # 監査上の原因
    action: str  # 改善アクション
    severity: str = "medium"  # high | medium | low


@dataclass
class UtsushiRunResult:
    """`utsushi run` の統合結果。"""

    checked: bool = False
    skipped_reason: str | None = None
    topic: str = ""
    own_brand: str = ""
    own_domain: str = ""
    voice: ShareOfVoiceResult | None = None
    audit: AuditResult | None = None
    diagnoses: list[Diagnosis] = field(default_factory=list)
    recorded_at: str = ""


def _category_gaps(score_breakdown: dict[str, int]) -> list[tuple[str, int, int]]:
    """欠落ポイントの大きい順に [(category, earned, gap), ...] を返す。"""
    gaps: list[tuple[str, int, int]] = []
    for cat, max_pts in _CATEGORY_MAX.items():
        earned = int(score_breakdown.get(cat, 0))
        gaps.append((cat, earned, max(0, max_pts - earned)))
    gaps.sort(key=lambda g: g[2], reverse=True)
    return gaps


# 引用されやすさに効くカテゴリ（露出はあるが引用されない時の主因候補）
_CITABILITY_CATEGORIES = ("schema", "llms", "content", "brand_entity")


def diagnose(voice: ShareOfVoiceResult | None, audit: AuditResult | None) -> list[Diagnosis]:
    """観測結果と監査結果を突き合わせ、日本語の診断リストを生成する。"""
    diagnoses: list[Diagnosis] = []
    covered: set[str] = set()  # 既に主診断で言及したカテゴリ（補助診断の重複回避）
    own = None
    if voice and voice.brands:
        own = next((b for b in voice.brands if b.is_own), None)

    breakdown = audit.score_breakdown if (audit and not audit.error) else {}
    gaps = _category_gaps(breakdown) if breakdown else []
    gap_by_cat = {c: (earned, gap) for c, earned, gap in gaps}

    # ── 観測ドリブンの主診断 ───────────────────────────────────────────────
    if own is not None:
        mentioned = own.mention_rate > 0
        cited = own.citation_count > 0
        if mentioned and not cited and audit and not audit.error:
            # AIは知っているが自社サイトを引用していない → 引用されやすさの欠落が主因
            cite_gaps = [(c, *gap_by_cat.get(c, (0, 0))) for c in _CITABILITY_CATEGORIES]
            cite_gaps.sort(key=lambda x: x[2], reverse=True)
            worst = cite_gaps[0]
            cat = worst[0]
            covered.add(cat)
            diagnoses.append(
                Diagnosis(
                    headline=f"AIは「{voice.own_brand}」を知っているが、自社サイトを引用していない（第三者経由で語られている）",
                    cause=f"引用されやすさが不足。特に{_CATEGORY_JA[cat]}が{worst[1]}/{_CATEGORY_MAX[cat]}点",
                    action=_CATEGORY_ACTION[cat],
                    severity="high",
                )
            )
        elif not mentioned:
            diagnoses.append(
                Diagnosis(
                    headline=f"AI回答で「{voice.own_brand}」がほとんど言及されていない（占有率{int(own.share_of_voice * 100)}%）",
                    cause="AIにまだ実体として認識されていない可能性が高い",
                    action="まず基本（robots.txtでのAIクローラー許可、llms.txt設置、コンテンツ拡充）から着手する",
                    severity="high",
                )
            )

        # 競合に占有率で負けている場合（同率はソート順の偶然なので診断しない）
        top = voice.brands[0] if voice.brands else None
        if top is not None and not top.is_own and own is not None and top.share_of_voice > own.share_of_voice:
            diagnoses.append(
                Diagnosis(
                    headline=f"AI露出で競合「{top.brand}」が上回っている（{int(top.share_of_voice * 100)}% vs 自社{int(own.share_of_voice * 100)}%）",
                    cause="同一クエリで競合の方が多く言及・引用されている",
                    action="競合が引用される文脈（比較・おすすめ）で自社が選ばれる根拠を、出典付きで自社ページに用意する",
                    severity="medium",
                )
            )

    # ── 監査ドリブンの補助診断（欠落の大きいカテゴリ、主診断と重複しない上位2件） ──
    supplemental = [g for g in gaps if g[0] not in covered and g[2] > 0][:2]
    for cat, earned, gap in supplemental:
        diagnoses.append(
            Diagnosis(
                headline=f"{_CATEGORY_JA[cat]}に改善余地（{earned}/{_CATEGORY_MAX[cat]}点）",
                cause=f"{_CATEGORY_JA[cat]}のスコアが低く、AIに引用される構造が不足している",
                action=_CATEGORY_ACTION[cat],
                severity="medium" if gap >= _CATEGORY_MAX[cat] / 2 else "low",
            )
        )

    return diagnoses


def run_utsushi(
    own_brand: str,
    *,
    topic: str,
    own_domain: str = "",
    own_aliases: tuple[str, ...] = (),
    competitors: list[Competitor] | None = None,
    queries: list[str] | None = None,
    provider: str | None = None,
    api_key: str | None = None,
    do_audit: bool = True,
) -> UtsushiRunResult:
    """観測→監査→診断を1パイプラインで実行する。

    Args:
        own_brand: 自社ブランド名。
        topic: 業種/カテゴリ。
        own_domain: 自社ドメイン（監査・引用カウントに使用）。
        own_aliases: 自社の表記ゆれ/別名。
        competitors: 競合リスト。
        queries: カスタムクエリ（任意）。
        provider / api_key: LLM設定（解決済みを渡す）。
        do_audit: own_domain がある場合にサイト監査を行うか。

    Returns:
        UtsushiRunResult（観測・監査・診断を統合）。
    """
    voice = run_share_of_voice(
        own_brand,
        topic=topic,
        own_domain=own_domain,
        own_aliases=own_aliases,
        competitors=competitors or [],
        queries=queries,
        provider=provider,
        api_key=api_key,
    )

    audit: AuditResult | None = None
    if do_audit and own_domain:
        # 遅延importで監査依存（bs4等）を必要時のみ読み込む
        from geo_optimizer.core.audit import run_full_audit

        audit = run_full_audit(own_domain)

    diagnoses = diagnose(voice, audit)

    return UtsushiRunResult(
        checked=True,
        skipped_reason=voice.skipped_reason,
        topic=topic,
        own_brand=own_brand,
        own_domain=own_domain,
        voice=voice,
        audit=audit,
        diagnoses=diagnoses,
    )
