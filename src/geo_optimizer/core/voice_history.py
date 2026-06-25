"""Utsushi — Share of AI Voice の時系列ストア（SQLite）。

`HistoryStore`（audit_history）と同じパターンで、AI回答観測のスナップショットを
日次で蓄積する。1回の観測につきブランド数ぶんの行を保存し、自社の占有率推移を追える。
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from geo_optimizer.models.config import DEFAULT_HISTORY_RETENTION_DAYS, VOICE_DB_PATH
from geo_optimizer.models.results import ShareOfVoiceResult


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class VoiceStore:
    """AI回答観測（Share of AI Voice）のローカル時系列ストレージ。"""

    def __init__(self, db_path: Path | None = None):
        self.db_path = db_path or VOICE_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS voice_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    recorded_at TEXT NOT NULL,
                    topic TEXT NOT NULL,
                    own_brand TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    queries_run INTEGER NOT NULL,
                    brand TEXT NOT NULL,
                    is_own INTEGER NOT NULL,
                    mention_count INTEGER NOT NULL,
                    mention_rate REAL NOT NULL,
                    share_of_voice REAL NOT NULL,
                    citation_count INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_voice_own_topic_time
                ON voice_history (own_brand, topic, recorded_at DESC)
                """
            )

    def save_voice_result(
        self,
        result: ShareOfVoiceResult,
        retention_days: int = DEFAULT_HISTORY_RETENTION_DAYS,
    ) -> str:
        """観測結果を1行/ブランドで保存し、記録時刻(ISO8601)を返す。"""
        recorded_at = result.recorded_at or _now_iso()
        rows = [
            (
                recorded_at,
                result.topic,
                result.own_brand,
                result.provider,
                result.queries_run,
                b.brand,
                1 if b.is_own else 0,
                b.mention_count,
                b.mention_rate,
                b.share_of_voice,
                b.citation_count,
            )
            for b in result.brands
        ]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO voice_history (
                    recorded_at, topic, own_brand, provider, queries_run,
                    brand, is_own, mention_count, mention_rate, share_of_voice, citation_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            conn.execute(
                "DELETE FROM voice_history WHERE julianday('now') - julianday(recorded_at) > ?",
                (retention_days,),
            )
        return recorded_at

    def get_own_trend(
        self,
        own_brand: str,
        topic: str,
        limit: int = 30,
    ) -> list[tuple[str, float, float]]:
        """自社の占有率推移を新しい順に返す: [(recorded_at, share_of_voice, mention_rate), ...]。"""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT recorded_at, share_of_voice, mention_rate
                FROM voice_history
                WHERE own_brand = ? AND topic = ? AND is_own = 1
                ORDER BY recorded_at DESC, id DESC
                LIMIT ?
                """,
                (own_brand, topic, limit),
            ).fetchall()
        return [(r["recorded_at"], r["share_of_voice"], r["mention_rate"]) for r in rows]

    def count_runs(self, own_brand: str, topic: str) -> int:
        """同一(own_brand, topic)の観測回数（自社行＝1観測1行）。"""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM voice_history WHERE own_brand = ? AND topic = ? AND is_own = 1",
                (own_brand, topic),
            ).fetchone()
        return int(row["n"]) if row else 0
