"""CLI command: utsushi voice — Share of AI Voice（自社 vs 競合のAI露出占有率）。"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict

import click

from geo_optimizer.core.citations import normalize_domain, resolve_provider
from geo_optimizer.core.voice import Competitor, run_share_of_voice
from geo_optimizer.core.voice_history import VoiceStore


def _parse_competitor(spec: str) -> Competitor:
    """'名前|別名1|別名2@domain' 形式をパースする。

    例: "マネーフォワード|マネフォ@moneyforward.com"
        → name=マネーフォワード, aliases=(マネフォ,), domain=moneyforward.com
    """
    domain = ""
    if "@" in spec:
        spec, domain = spec.rsplit("@", 1)
    parts = [p.strip() for p in spec.split("|") if p.strip()]
    name = parts[0] if parts else spec.strip()
    aliases = tuple(parts[1:])
    return Competitor(name=name, aliases=aliases, domain=domain.strip())


def _format_text(result, trend: list[tuple[str, float, float]], runs: int) -> str:
    lines: list[str] = []
    lines.append("")
    lines.append(f"🪞 Share of AI Voice — 「{result.topic}」 [{result.provider}{f' / {result.model}' if result.model else ''}]")
    lines.append("=" * 60)
    if result.skipped_reason:
        lines.append(f"⚠️  スキップ: {result.skipped_reason}")
        return "\n".join(lines)

    lines.append(f"回答数: {result.queries_run}")
    lines.append("")
    lines.append("  順位  ブランド                言及  占有率  言及率")
    lines.append("  " + "-" * 50)
    for i, b in enumerate(result.brands, 1):
        star = " ★" if b.is_own else ""
        name = (b.brand + star)[:20].ljust(20)
        lines.append(
            f"  {i:>2}.  {name}  {b.mention_count:>3}  {int(b.share_of_voice * 100):>4}%  {int(b.mention_rate * 100):>4}%"
        )

    own = next((b for b in result.brands if b.is_own), None)
    lines.append("")
    lines.append("  ★ = 自社")
    if own and own.citation_count:
        lines.append(f"  自社ドメイン引用: {own.citation_count}/{result.queries_run} 回答")

    # 推移（自社占有率）。trend は新しい順、[0]=今回。
    if own is not None and len(trend) >= 2:
        now_sov = int(trend[0][1] * 100)
        prev_sov = int(trend[1][1] * 100)
        delta = now_sov - prev_sov
        sign = "+" if delta >= 0 else ""
        lines.append("")
        lines.append(f"  📈 推移（自社占有率）: {prev_sov}% → {now_sov}%  ({sign}{delta}pt, 過去{runs}回)")
    elif own is not None:
        lines.append("")
        lines.append(f"  📈 初回記録（自社占有率 {int(own.share_of_voice * 100)}%）。次回以降、推移を表示します。")

    lines.append("")
    return "\n".join(lines)


@click.command(name="voice")
@click.option("--brand", required=True, help="自社ブランド名")
@click.option("--topic", required=True, help="業種/カテゴリ（例: クラウド会計ソフト）")
@click.option("--domain", default="", help="自社ドメイン（引用カウント用、任意）")
@click.option("--alias", "aliases", multiple=True, help="自社の別名/表記ゆれ（繰り返し可）")
@click.option(
    "--competitor",
    "competitors",
    multiple=True,
    help="競合（繰り返し可）。'名前|別名@domain' 形式可。例: 'マネーフォワード|マネフォ@moneyforward.com'",
)
@click.option("--query", "queries", multiple=True, help="カスタムクエリ（繰り返し可、既定を上書き）")
@click.option(
    "--provider",
    type=click.Choice(["perplexity", "openai", "anthropic", "groq"]),
    default=None,
    help="AIプロバイダ（既定: PERPLEXITY_API_KEYがあればperplexity、なければ自動検出）",
)
@click.option("--no-save", is_flag=True, default=False, help="時系列DBに保存しない")
@click.option("--format", "output_format", type=click.Choice(["text", "json"]), default="text", show_default=True)
@click.option("--output", "output_file", default=None, help="出力ファイルパス（任意）")
def voice(brand, topic, domain, aliases, competitors, queries, provider, no_save, output_format, output_file):
    """同一の日本語クエリセットで自社と競合のAI露出占有率（Share of AI Voice）を測る。

    \b
    例:
      utsushi voice --brand "freee" --domain freee.co.jp --topic "クラウド会計ソフト" \\
        --competitor "マネーフォワード|マネフォ" --competitor "弥生"
    """
    resolved_provider, resolved_key = resolve_provider(provider)
    if not resolved_provider or not resolved_key:
        click.echo(
            "\n❌ AIプロバイダ未設定。\n"
            "   PERPLEXITY_API_KEY（推奨：実Web引用）または\n"
            "   OPENAI_API_KEY / ANTHROPIC_API_KEY / GROQ_API_KEY を設定してください。",
            err=True,
        )
        sys.exit(1)

    comp_list = [_parse_competitor(c) for c in competitors]
    result = run_share_of_voice(
        brand,
        topic=topic,
        own_domain=normalize_domain(domain) if domain else "",
        own_aliases=tuple(aliases),
        competitors=comp_list,
        queries=list(queries) if queries else None,
        provider=resolved_provider,
        api_key=resolved_key,
    )

    trend: list[tuple[str, float, float]] = []
    runs = 0
    if not result.skipped_reason and not no_save:
        store = VoiceStore()
        recorded_at = store.save_voice_result(result)
        result.recorded_at = recorded_at
        trend = store.get_own_trend(brand, topic)
        runs = store.count_runs(brand, topic)

    if output_format == "json":
        rendered = json.dumps(asdict(result), indent=2, ensure_ascii=False)
    else:
        rendered = _format_text(result, trend, runs)

    if output_file:
        with open(output_file, "w", encoding="utf-8") as fh:
            fh.write(rendered + "\n")
        click.echo(f"レポートを {output_file} に書き出しました")
    else:
        click.echo(rendered)

    if result.skipped_reason:
        sys.exit(1)
