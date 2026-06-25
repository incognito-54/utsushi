"""Utsushi — 統合パイプライン `utsushi run` のテスト。

LLM・監査はモック、DBはtmpに隔離。実ネットワーク無し。
"""

from __future__ import annotations

from unittest.mock import patch

from click.testing import CliRunner

from geo_optimizer.cli.main import cli
from geo_optimizer.core.llm_client import LLMResponse
from geo_optimizer.core.run import diagnose, run_utsushi
from geo_optimizer.core.voice import Competitor
from geo_optimizer.models.results import AuditResult, BrandVoice, ShareOfVoiceResult


def _resp(text: str, citations: list[str] | None = None) -> LLMResponse:
    return LLMResponse(text=text, model="sonar", provider="perplexity", citations=citations or [])


def _audit(score=62, band="good", breakdown=None, error=None) -> AuditResult:
    return AuditResult(
        url="https://freee.co.jp",
        score=score,
        band=band,
        score_breakdown=breakdown or {"robots": 18, "llms": 0, "schema": 4, "meta": 14, "content": 10},
        error=error,
    )


class TestDiagnose:
    def test_mentioned_not_cited_yields_high_severity(self):
        voice = ShareOfVoiceResult(
            checked=True,
            topic="クラウド会計ソフト",
            own_brand="freee",
            queries_run=3,
            brands=[BrandVoice(brand="freee", is_own=True, mention_count=3, answers_mentioning=3, mention_rate=1.0, citation_count=0, share_of_voice=0.6)],
        )
        diags = diagnose(voice, _audit())
        assert any(d.severity == "high" and "引用していない" in d.headline for d in diags)
        # schema が最弱(4/16)なので原因に構造化データが挙がる
        assert any("構造化データ" in d.cause for d in diags)

    def test_not_mentioned_yields_basics(self):
        voice = ShareOfVoiceResult(
            checked=True, topic="会計", own_brand="freee", queries_run=3,
            brands=[BrandVoice(brand="freee", is_own=True, mention_rate=0.0, share_of_voice=0.0)],
        )
        diags = diagnose(voice, _audit())
        assert any("ほとんど言及されていない" in d.headline for d in diags)

    def test_no_audit_still_runs(self):
        voice = ShareOfVoiceResult(
            checked=True, topic="会計", own_brand="freee", queries_run=1,
            brands=[BrandVoice(brand="freee", is_own=True, mention_rate=1.0, share_of_voice=1.0)],
        )
        # 監査なしでも例外なく動く
        assert isinstance(diagnose(voice, None), list)


class TestRunUtsushi:
    def test_pipeline_composes_voice_and_audit(self):
        answers = [_resp("freeeがおすすめ。", []), _resp("freeeとマネフォ。", []), _resp("色々ある。", [])]
        with patch("geo_optimizer.core.voice.query_llm", side_effect=answers), \
             patch("geo_optimizer.core.audit.run_full_audit", return_value=_audit()):
            result = run_utsushi(
                "freee",
                topic="クラウド会計ソフト",
                own_domain="freee.co.jp",
                competitors=[Competitor("マネーフォワード", aliases=("マネフォ",))],
                provider="perplexity",
                api_key="pk-test",
            )
        assert result.checked
        assert result.voice is not None and result.voice.queries_run == 3
        assert result.audit is not None and result.audit.score == 62
        assert len(result.diagnoses) > 0

    def test_no_audit_flag_skips_audit(self):
        answers = [_resp("freee。"), _resp("freee。"), _resp("freee。")]
        with patch("geo_optimizer.core.voice.query_llm", side_effect=answers):
            result = run_utsushi("freee", topic="会計", own_domain="freee.co.jp", do_audit=False, provider="perplexity", api_key="pk")
        assert result.audit is None


class TestRunCli:
    def test_cli_report(self, monkeypatch, tmp_path):
        monkeypatch.setenv("PERPLEXITY_API_KEY", "pk-test")
        monkeypatch.setattr("geo_optimizer.core.voice_history.VOICE_DB_PATH", tmp_path / "voice.db")
        answers = [_resp("freeeがおすすめ。", ["https://freee.co.jp"]), _resp("freee人気。"), _resp("色々。")]
        with patch("geo_optimizer.core.voice.query_llm", side_effect=answers), \
             patch("geo_optimizer.core.audit.run_full_audit", return_value=_audit()):
            res = CliRunner().invoke(
                cli,
                ["run", "--brand", "freee", "--domain", "freee.co.jp", "--topic", "クラウド会計ソフト",
                 "--competitor", "マネーフォワード|マネフォ"],
            )
        assert res.exit_code == 0, res.output
        assert "Utsushi（映し）レポート" in res.output
        assert "【観測】" in res.output
        assert "【監査】" in res.output
        assert "【診断】" in res.output

    def test_cli_fails_without_key(self, monkeypatch):
        for var in ("PERPLEXITY_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GROQ_API_KEY", "GEO_LLM_API_KEY", "GEO_LLM_PROVIDER"):
            monkeypatch.delenv(var, raising=False)
        res = CliRunner().invoke(cli, ["run", "--brand", "freee", "--topic", "会計"])
        assert res.exit_code == 1
        assert "AIプロバイダ未設定" in res.output
