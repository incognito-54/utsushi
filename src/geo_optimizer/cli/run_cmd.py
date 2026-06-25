"""CLI command: utsushi run — 観測→監査→診断を1コマンドで（日本語レポート）。"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict

import click

from geo_optimizer.core.citations import normalize_domain, resolve_provider
from geo_optimizer.core.run import _CATEGORY_JA, _CATEGORY_MAX, run_utsushi
from geo_optimizer.core.voice import Competitor
from geo_optimizer.core.voice_history import VoiceStore

_SEV_ICON = {"high": "🔴", "medium": "🟡", "low": "⚪"}


def _format_report(result) -> str:
    lines: list[str] = []
    bar = "═" * 60
    lines.append("")
    lines.append(bar)
    lines.append(f" Utsushi（映し）レポート — 「{result.topic}」")
    dom = f" / {result.own_domain}" if result.own_domain else ""
    lines.append(f" ブランド: {result.own_brand}{dom}")
    lines.append(bar)

    if result.skipped_reason:
        lines.append(f"⚠️  スキップ: {result.skipped_reason}")
        return "\n".join(lines)

    # ── 観測 ───────────────────────────────────────────────
    voice = result.voice
    lines.append("")
    lines.append("【観測】AIにどう映っているか")
    if voice and voice.brands:
        lines.append(f"  Share of AI Voice（回答{voice.queries_run}件）:")
        for i, b in enumerate(voice.brands, 1):
            star = " ★" if b.is_own else ""
            name = (b.brand + star)[:18].ljust(18)
            lines.append(f"    {i}. {name} 占有率 {int(b.share_of_voice * 100):>3}%  言及率 {int(b.mention_rate * 100):>3}%")
        own = next((b for b in voice.brands if b.is_own), None)
        if own is not None and result.own_domain:
            mark = "✅" if own.citation_count > 0 else "❌"
            lines.append(f"  自社ドメイン引用: {mark} {own.citation_count}/{voice.queries_run} 回答")

    # ── 監査 ───────────────────────────────────────────────
    audit = result.audit
    lines.append("")
    if audit is not None and not audit.error:
        lines.append(f"【監査】GEOスコア {audit.score}/100 ({audit.band})")
        gaps = sorted(
            ((c, int(audit.score_breakdown.get(c, 0)), m) for c, m in _CATEGORY_MAX.items()),
            key=lambda x: (x[2] - x[1]),
            reverse=True,
        )
        weak = [g for g in gaps if g[1] < g[2]][:3]
        if weak:
            lines.append("  弱点カテゴリ:")
            for cat, earned, mx in weak:
                lines.append(f"    - {_CATEGORY_JA[cat]}: {earned}/{mx}点")
    elif audit is not None and audit.error:
        lines.append(f"【監査】サイトに到達できませんでした: {audit.error}")
    else:
        lines.append("【監査】スキップ（--domain 未指定）")

    # ── 診断（観測→原因→改善） ─────────────────────────────
    lines.append("")
    lines.append("【診断】観測 → 原因 → 改善")
    if not result.diagnoses:
        lines.append("  目立った課題は検出されませんでした。")
    for i, d in enumerate(result.diagnoses, 1):
        icon = _SEV_ICON.get(d.severity, "•")
        lines.append("")
        lines.append(f"  {icon} {i}. {d.headline}")
        lines.append(f"      原因: {d.cause}")
        lines.append(f"      改善: {d.action}")

    # ── 次の一手 ───────────────────────────────────────────
    lines.append("")
    lines.append("【次の一手】")
    if result.own_domain:
        lines.append(f"  - utsushi fix --url https://{result.own_domain}  … llms.txt/スキーマ/robots.txt を生成")
        lines.append(f"  - utsushi audit --url https://{result.own_domain}  … 詳細スコアと推奨を確認")
    lines.append("  - utsushi voice …（定期実行で占有率の推移を追跡）")
    lines.append("")
    return "\n".join(lines)


@click.command(name="run")
@click.option("--brand", required=True, help="自社ブランド名")
@click.option("--topic", required=True, help="業種/カテゴリ（例: クラウド会計ソフト）")
@click.option("--domain", default="", help="自社ドメイン（監査・引用カウント用。未指定だと観測のみ）")
@click.option("--alias", "aliases", multiple=True, help="自社の別名/表記ゆれ（繰り返し可）")
@click.option("--competitor", "competitors", multiple=True, help="競合（繰り返し可）。'名前|別名@domain' 形式可")
@click.option("--query", "queries", multiple=True, help="カスタムクエリ（繰り返し可、既定を上書き）")
@click.option("--no-audit", is_flag=True, default=False, help="サイト監査をスキップ（観測のみ）")
@click.option("--no-save", is_flag=True, default=False, help="観測結果を時系列DBに保存しない")
@click.option(
    "--provider",
    type=click.Choice(["perplexity", "openai", "anthropic", "groq"]),
    default=None,
    help="AIプロバイダ（既定: PERPLEXITY_API_KEYがあればperplexity）",
)
@click.option("--format", "output_format", type=click.Choice(["text", "json"]), default="text", show_default=True)
@click.option("--output", "output_file", default=None, help="出力ファイルパス（任意）")
def run(brand, topic, domain, aliases, competitors, queries, no_audit, no_save, provider, output_format, output_file):
    """観測（Share of AI Voice）→ 監査（GEOスコア）→ 診断（観測を原因に紐付け）を1コマンドで。

    \b
    例:
      utsushi run --brand "freee" --domain freee.co.jp --topic "クラウド会計ソフト" \\
        --competitor "マネーフォワード|マネフォ@moneyforward.com" --competitor "弥生"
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
    result = run_utsushi(
        brand,
        topic=topic,
        own_domain=normalize_domain(domain) if domain else "",
        own_aliases=tuple(aliases),
        competitors=comp_list,
        queries=list(queries) if queries else None,
        provider=resolved_provider,
        api_key=resolved_key,
        do_audit=not no_audit,
    )

    if result.voice and not result.voice.skipped_reason and not no_save:
        store = VoiceStore()
        result.recorded_at = store.save_voice_result(result.voice)

    if output_format == "json":
        rendered = json.dumps(asdict(result), indent=2, ensure_ascii=False, default=str)
    else:
        rendered = _format_report(result)

    if output_file:
        with open(output_file, "w", encoding="utf-8") as fh:
            fh.write(rendered + "\n")
        click.echo(f"レポートを {output_file} に書き出しました")
    else:
        click.echo(rendered)

    if result.skipped_reason:
        sys.exit(1)


def _parse_competitor(spec: str) -> Competitor:
    """'名前|別名1|別名2@domain' 形式をパースする（voice_cmd と同仕様）。"""
    domain = ""
    if "@" in spec:
        spec, domain = spec.rsplit("@", 1)
    parts = [p.strip() for p in spec.split("|") if p.strip()]
    name = parts[0] if parts else spec.strip()
    return Competitor(name=name, aliases=tuple(parts[1:]), domain=domain.strip())
