"""
Utsushi — 日本語プロンプトライブラリ（観測）。

意図別の日本語クエリをLLMにバッチ実行し、AI回答でのブランド露出（言及・センチメント）を
クエリ種別ごとに観測する。LLM APIキー必須（オプトイン、BYOK）。
"""

from __future__ import annotations

import logging

from geo_optimizer.core.jp_text import brand_mention_count, quick_sentiment
from geo_optimizer.core.llm_client import query_llm
from geo_optimizer.models.results import PromptLibraryResult, PromptResult

logger = logging.getLogger(__name__)

# 日本語クエリライブラリ（意図別）。{topic}=業種/カテゴリ、{brand}=ブランド名。
# 日本人が実際にAI検索で投げる自然な日本語を意図別に用意する（Utsushiのコア資産）。
BUILTIN_PROMPTS: dict[str, list[str]] = {
    "discovery": [
        "{topic}でおすすめは？",
        "{topic}にはどんなサービスがありますか？",
    ],
    "comparison": [
        "{topic}の主要なサービスを比較してください。",
    ],
    "recommendation": [
        "{topic}で一番おすすめはどれですか？",
        "{topic}を選ぶならどれがいいですか？",
    ],
    "alternative": [
        "{brand}の代わりになるサービスは？",
    ],
    "how_to": [
        "{topic}を導入するには何から始めればいいですか？",
    ],
    "reputation": [
        "{brand}の評判はどうですか？",
    ],
}


def run_prompt_library(
    brand: str,
    topic: str = "",
    *,
    aliases: tuple[str, ...] = (),
    prompts: dict[str, list[str]] | None = None,
    provider: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
) -> PromptLibraryResult:
    """プロンプトライブラリを実行しブランド言及を観測する。

    Args:
        brand: 追跡するブランド名。
        topic: トピック/業種コンテキスト（未指定なら brand を流用）。
        aliases: ブランドの表記ゆれ/別名（カナ・英字など）。言及照合に含める。
        prompts: カスタムクエリライブラリ（既定は BUILTIN_PROMPTS）。
        provider: LLMプロバイダ上書き。
        api_key: APIキー上書き。
        model: モデル上書き。

    Returns:
        PromptLibraryResult（クエリ別結果と集計）。
    """
    topic = topic or brand
    library = prompts or BUILTIN_PROMPTS

    results: list[PromptResult] = []
    resp_provider = ""
    resp_model = ""
    error_count = 0

    for intent, templates in library.items():
        for template in templates:
            prompt_text = template.format(topic=topic, brand=brand)
            response = query_llm(prompt_text, provider=provider, api_key=api_key, model=model)

            if response.error:
                # Fix H-6: skip errored prompts instead of aborting the entire batch.
                # A transient error on one prompt should not kill all results.
                logger.warning("Prompt library: skipping '%s' — %s", prompt_text[:60], response.error)
                error_count += 1
                continue

            resp_provider = response.provider
            resp_model = response.model
            mentions = brand_mention_count(response.text, brand, aliases)
            sentiment = quick_sentiment(response.text)

            results.append(
                PromptResult(
                    intent=intent,
                    prompt=prompt_text,
                    brand_mentioned=mentions > 0,
                    mention_count=mentions,
                    sentiment=sentiment,
                    response_snippet=response.text[:200],
                )
            )

    # If ALL prompts failed, report as skipped
    if not results and error_count > 0:
        return PromptLibraryResult(checked=True, skipped_reason=f"All {error_count} prompts failed", brand=brand)

    mention_rate = sum(1 for r in results if r.brand_mentioned) / len(results) if results else 0.0
    avg_sentiment = _avg_sentiment(results)

    return PromptLibraryResult(
        checked=True,
        brand=brand,
        results=results,
        mention_rate=round(mention_rate, 2),
        avg_sentiment_score=round(avg_sentiment, 2),
        llm_provider=resp_provider,
        llm_model=resp_model,
    )


def _avg_sentiment(results: list[PromptResult]) -> float:
    if not results:
        return 0.0
    scores = {"positive": 1.0, "neutral": 0.0, "negative": -1.0}
    total = sum(scores.get(r.sentiment, 0.0) for r in results)
    return total / len(results)
