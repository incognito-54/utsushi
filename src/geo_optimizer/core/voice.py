"""Utsushi — Share of AI Voice（観測）。

同一の日本語クエリセットを1度だけAI回答エンジンに投げ、その回答群の中で
自社と競合がそれぞれ何回言及されるかを数え、言及の占有率（Share of AI Voice）を
算出する。クエリは1セットしか叩かないので、全ブランドを同一条件で比較できる。

BYOK: PERPLEXITY_API_KEY（推奨：実Web引用）/ OPENAI_API_KEY / ANTHROPIC_API_KEY / GROQ_API_KEY。
"""

from __future__ import annotations

from dataclasses import dataclass

from geo_optimizer.core.citations import _QUERY_TEMPLATES, _domains_in_text, normalize_domain
from geo_optimizer.core.jp_text import build_brand_pattern, normalize_jp
from geo_optimizer.core.llm_client import query_llm
from geo_optimizer.models.results import BrandVoice, ShareOfVoiceResult


@dataclass
class Competitor:
    """競合ブランド指定（名前＋任意のエイリアス/ドメイン）。"""

    name: str
    aliases: tuple[str, ...] = ()
    domain: str = ""


def parse_competitor_spec(spec: str) -> Competitor:
    """CLIの '名前|別名1|別名2@domain' 形式をパースする。

    例: "マネーフォワード|マネフォ@moneyforward.com"
        → name=マネーフォワード, aliases=(マネフォ,), domain=moneyforward.com
    """
    domain = ""
    if "@" in spec:
        spec, domain = spec.rsplit("@", 1)
    parts = [p.strip() for p in spec.split("|") if p.strip()]
    name = parts[0] if parts else spec.strip()
    return Competitor(name=name, aliases=tuple(parts[1:]), domain=domain.strip())


@dataclass
class _Tally:
    brand: str
    is_own: bool
    pattern: object  # re.Pattern
    domain: str = ""
    mention_count: int = 0
    answers_mentioning: int = 0
    citation_count: int = 0


def run_share_of_voice(
    own_brand: str,
    *,
    topic: str,
    own_domain: str = "",
    own_aliases: tuple[str, ...] = (),
    competitors: list[Competitor] | None = None,
    queries: list[str] | None = None,
    provider: str | None = None,
    api_key: str | None = None,
) -> ShareOfVoiceResult:
    """自社＋競合のShare of AI Voiceを算出する。

    Args:
        own_brand: 自社ブランド名。
        topic: 業種/カテゴリ（既定クエリの {topic} に展開）。
        own_domain: 自社ドメイン（引用カウント用）。
        own_aliases: 自社の表記ゆれ/別名。
        competitors: 競合ブランドのリスト。
        queries: カスタムクエリ（指定時は既定テンプレートを上書き）。
        provider / api_key: LLM設定（未指定なら呼び出し側で解決済みを渡す）。

    Returns:
        ShareOfVoiceResult（ブランド別の言及・占有率、share_of_voice降順）。
    """
    competitors = competitors or []
    query_list = list(queries) if queries else [t.format(topic=topic) for t in _QUERY_TEMPLATES]

    if not provider or not api_key:
        return ShareOfVoiceResult(
            checked=True,
            skipped_reason=(
                "AIプロバイダ未設定。PERPLEXITY_API_KEY（推奨：実Web引用）または "
                "OPENAI_API_KEY / ANTHROPIC_API_KEY / GROQ_API_KEY を設定してください。"
            ),
            topic=topic,
            own_brand=own_brand,
        )

    own_domain_norm = normalize_domain(own_domain) if own_domain else ""
    tallies: list[_Tally] = [
        _Tally(
            brand=own_brand,
            is_own=True,
            pattern=build_brand_pattern(own_brand, own_aliases),
            domain=own_domain_norm,
        )
    ]
    for comp in competitors:
        tallies.append(
            _Tally(
                brand=comp.name,
                is_own=False,
                pattern=build_brand_pattern(comp.name, comp.aliases),
                domain=normalize_domain(comp.domain) if comp.domain else "",
            )
        )

    answered = 0
    resp_provider = provider
    resp_model = ""

    for query_text in query_list:
        response = query_llm(query_text, provider=provider, api_key=api_key)
        if response.error:
            continue
        answered += 1
        resp_model = response.model or resp_model
        norm_text = normalize_jp(response.text)
        source_domains = [normalize_domain(u) for u in response.citations]
        text_domains = _domains_in_text(response.text)
        all_domains = set(source_domains) | set(text_domains)

        for t in tallies:
            hits = len(t.pattern.findall(norm_text))
            if hits > 0:
                t.mention_count += hits
                t.answers_mentioning += 1
            if t.domain and t.domain in all_domains:
                t.citation_count += 1

    if answered == 0:
        return ShareOfVoiceResult(
            checked=True,
            skipped_reason=f"プロバイダ '{provider}' から有効な回答が得られませんでした。",
            topic=topic,
            own_brand=own_brand,
            provider=resp_provider,
            queries=query_list,
        )

    # Share of AI Voice は「言及した回答数」ベースで算出する。
    # 言及回数の総和ベースだと1回答内の連呼（同じ回答で5回名前が出る等）に
    # 支配され「露出の占有率」としてミスリードになるため。
    total_answers_mentioning = sum(t.answers_mentioning for t in tallies)
    brands = [
        BrandVoice(
            brand=t.brand,
            is_own=t.is_own,
            mention_count=t.mention_count,
            answers_mentioning=t.answers_mentioning,
            mention_rate=round(t.answers_mentioning / answered, 2),
            citation_count=t.citation_count,
            share_of_voice=(
                round(t.answers_mentioning / total_answers_mentioning, 2) if total_answers_mentioning else 0.0
            ),
        )
        for t in tallies
    ]
    brands.sort(key=lambda b: (b.share_of_voice, b.mention_count), reverse=True)

    return ShareOfVoiceResult(
        checked=True,
        topic=topic,
        own_brand=own_brand,
        provider=resp_provider,
        model=resp_model,
        queries_run=answered,
        queries=query_list,
        brands=brands,
    )
