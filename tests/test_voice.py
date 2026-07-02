"""Utsushi — Share of AI Voice（観測の時系列化）のテスト。

LLM呼び出しはモック、DBはtmp_pathに隔離。実ネットワーク無し。
"""

from __future__ import annotations

from unittest.mock import patch

from click.testing import CliRunner

from geo_optimizer.cli.main import cli
from geo_optimizer.core.llm_client import LLMResponse
from geo_optimizer.core.voice import Competitor, run_share_of_voice
from geo_optimizer.core.voice_history import VoiceStore


def _resp(text: str, citations: list[str] | None = None) -> LLMResponse:
    return LLMResponse(text=text, model="sonar", provider="perplexity", citations=citations or [])


class TestShareOfVoice:
    def test_share_split_across_brands(self):
        answers = [
            _resp("会計freeeがおすすめ。freeeは便利。", citations=["https://freee.co.jp/g"]),
            _resp("マネーフォワードも人気です。", citations=[]),
            _resp("freeeと弥生が定番です。", citations=[]),
        ]
        with patch("geo_optimizer.core.voice.query_llm", side_effect=answers):
            result = run_share_of_voice(
                "freee",
                topic="クラウド会計ソフト",
                own_domain="freee.co.jp",
                competitors=[Competitor("マネーフォワード"), Competitor("弥生")],
                provider="perplexity",
                api_key="pk-test",
            )
        assert result.checked and result.skipped_reason is None
        assert result.queries_run == 3
        # 言及回答数: freee=2(回答1,3), マネフォ=1, 弥生=1 → 合計4
        # share_of_voice は回答数ベース（連呼に支配されない）
        own = next(b for b in result.brands if b.is_own)
        assert own.brand == "freee"
        assert own.mention_count == 3  # 回数は参考値として保持
        assert own.answers_mentioning == 2
        assert own.share_of_voice == 0.5  # 2/4
        assert own.citation_count == 1
        # share_of_voice 降順で先頭が自社
        assert result.brands[0].is_own

    def test_alias_counts_for_competitor(self):
        answers = [_resp("マネフォが便利です。")]
        with patch("geo_optimizer.core.voice.query_llm", side_effect=answers):
            result = run_share_of_voice(
                "freee",
                topic="会計",
                competitors=[Competitor("マネーフォワード", aliases=("マネフォ",))],
                queries=["会計でおすすめは？"],
                provider="perplexity",
                api_key="pk-test",
            )
        comp = next(b for b in result.brands if not b.is_own)
        assert comp.mention_count == 1
        assert comp.share_of_voice == 1.0

    def test_skipped_without_key(self):
        result = run_share_of_voice("freee", topic="会計", provider=None, api_key=None)
        assert result.skipped_reason is not None


class TestVoiceStore:
    def test_save_and_trend(self, tmp_path):
        db = tmp_path / "voice.db"
        store = VoiceStore(db_path=db)
        answers = [_resp("freeeがおすすめ。"), _resp("freeeとマネフォ。"), _resp("選択肢は色々。")]

        def _run():
            with patch("geo_optimizer.core.voice.query_llm", side_effect=list(answers)):
                return run_share_of_voice(
                    "freee",
                    topic="クラウド会計ソフト",
                    competitors=[Competitor("マネーフォワード", aliases=("マネフォ",))],
                    provider="perplexity",
                    api_key="pk-test",
                )

        r1 = _run()
        store.save_voice_result(r1)
        r2 = _run()
        store.save_voice_result(r2)

        assert store.count_runs("freee", "クラウド会計ソフト") == 2
        trend = store.get_own_trend("freee", "クラウド会計ソフト")
        assert len(trend) == 2
        # 各要素は (recorded_at, share_of_voice, mention_rate)
        assert all(len(t) == 3 for t in trend)


class TestVoiceCli:
    def test_cli_text_output(self, monkeypatch, tmp_path):
        monkeypatch.setenv("PERPLEXITY_API_KEY", "pk-test")
        # DBをtmpに隔離
        monkeypatch.setattr("geo_optimizer.core.voice_history.VOICE_DB_PATH", tmp_path / "voice.db")
        answers = [_resp("freeeがおすすめ。", citations=["https://freee.co.jp"]), _resp("freee最高。"), _resp("色々ある。")]
        with patch("geo_optimizer.core.voice.query_llm", side_effect=answers):
            runner = CliRunner()
            result = runner.invoke(
                cli,
                [
                    "voice",
                    "--brand", "freee",
                    "--domain", "freee.co.jp",
                    "--topic", "クラウド会計ソフト",
                    "--competitor", "マネーフォワード|マネフォ",
                ],
            )
        assert result.exit_code == 0, result.output
        assert "Share of AI Voice" in result.output
        assert "freee" in result.output
        assert "★" in result.output

    def test_cli_fails_without_key(self, monkeypatch):
        for var in ("PERPLEXITY_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GROQ_API_KEY", "GEO_LLM_API_KEY", "GEO_LLM_PROVIDER"):
            monkeypatch.delenv(var, raising=False)
        runner = CliRunner()
        result = runner.invoke(cli, ["voice", "--brand", "freee", "--topic", "会計"])
        assert result.exit_code == 1
        assert "AIプロバイダ未設定" in result.output
