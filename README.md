# Utsushi（映し）

**AIに、どう映っているか。** — 日本語AI回答での自社の「映り」を観測し、引用されやすく磨くオープンソースの AIO / GEO ツール。

ChatGPT・Perplexity・Claude などのAI回答の中で、あなたのブランドがどう言及・引用されているかを **観測** し、引用されやすくするための **改善** までを **1つのツール** で行います。日本語のAI回答・国内市場に特化しています。

**対応プロバイダ（観測）**: Perplexity（推奨）/ OpenAI / Anthropic / Groq — いずれも BYOK（自分のAPIキー）。Gemini・Google AI Overviews は未対応で、[ロードマップ](#ロードマップ)に含まれています。

> AIO = AI Optimization / GEO = Generative Engine Optimization。SEOの「AI検索版」です。

---

## なぜ Utsushi なのか

AI検索（ChatGPTやPerplexity等）で自社がどう扱われるかは、これからのブランドの生命線です。しかし既存ツールには空白がありました。

| | 観測 | 改善提案 | 日本語特化 |
|---|:---:|:---:|:---:|
| 海外SaaS（otterly 等） | ✅ | △（実行は外部） | ✕（英語前提） |
| 国内SaaS（ミエルカGEO 等） | ✅ | ⏳（未実装/予定） | ✅ |
| 既存OSS | ✅ | ✕ | ✕（未検証） |
| **Utsushi** | ✅ | ✅ | ✅ |

**「日本語で、AIにどう映っているかを見て、引用されるまで磨く」を一気通貫で完結させる初めてのOSS** を目指しています。

---

## できること

| コマンド | 何をするか |
|---|---|
| `utsushi run` | **観測 → 監査 → 診断 → 改善提案を1コマンドで**（おすすめ） |
| `utsushi voice` | 自社 vs 競合の **Share of AI Voice（AI露出占有率）** と推移 |
| `utsushi citations` | 自社が **AI回答で言及・引用されるか** の単発チェック |
| `utsushi audit` | サイトの **GEOスコア（100点）** と日本語の改善推奨 |
| `utsushi fix` | `llms.txt` / JSON-LD スキーマ / `robots.txt` を生成 |

### 観測 → 改善が「繋がる」のが核

```
観測：「Perplexityで競合だけ引用されている、自社サイトは引用されていない」
   ↓ なぜ？を監査スコアの欠落カテゴリに紐付け
診断：「構造化データ（JSON-LD）が 4/16点。FAQPageスキーマ未設置が原因」
   ↓
改善：「この JSON-LD を追加してください」→ ファイル生成
```

観測して終わりでも、提案して終わりでもなく、**AI露出の弱点 → 原因 → 直すファイル** まで1本に繋がります。

---

## インストール

Python 3.9 以上。

```bash
git clone https://github.com/incognito-54/utsushi.git
cd utsushi
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[llm,rich,config]"
```

### APIキー（BYOK / Bring Your Own Key）

観測には各AIエンジンのAPIキーを使います。環境変数で設定してください。

```bash
export PERPLEXITY_API_KEY="pplx-..."   # 推奨：実Web検索に基づき、実際の引用元URLを返す
# または OPENAI_API_KEY / ANTHROPIC_API_KEY / GROQ_API_KEY
```

> **Perplexity Sonar を推奨**します。実際のWeb検索に基づいて回答し、引用元のURLを返すため、「自社サイトが引用されているか」を正確に測れます。

---

## 使い方

### いちばん使うやつ：`utsushi run`

```bash
utsushi run --brand "freee" --domain freee.co.jp --topic "クラウド会計ソフト" \
  --competitor "マネーフォワード|マネフォ@moneyforward.com" \
  --competitor "弥生|弥生会計@yayoi-kk.co.jp"
```

出力（日本語レポート）:

```
════════════════════════════════════════════════════════════
 Utsushi（映し）レポート — 「クラウド会計ソフト」
 ブランド: freee / freee.co.jp
════════════════════════════════════════════════════════════

【観測】AIにどう映っているか
  Share of AI Voice（回答3件）:
    1. freee ★            占有率  41%  言及率 100%
    2. マネーフォワード      占有率  34%  言及率 100%
    3. 弥生               占有率  24%  言及率 100%
  自社ドメイン引用: ✅ 1/3 回答

【監査】GEOスコア 47/100 (foundation)
  弱点カテゴリ:
    - llms.txt（AI向けインデックス）: 0/18点
    - 構造化データ（JSON-LD）: 8/16点

【診断】観測 → 原因 → 改善
  🟡 1. llms.txt に改善余地（0/18点）
      改善: llms.txt を設置し、主要ページを構造化してAIに案内する
  ...

【次の一手】
  - utsushi fix --url https://freee.co.jp  … llms.txt/スキーマ/robots.txt を生成
```

### 競合比較だけ：`utsushi voice`

同一の日本語クエリセットで自社と競合の占有率を測り、実行のたびに記録して推移を追えます。

```bash
utsushi voice --brand "freee" --domain freee.co.jp --topic "クラウド会計ソフト" \
  --competitor "マネーフォワード|マネフォ"
```

`--competitor` は `名前|別名@ドメイン` 形式（別名・ドメインは任意）。

### 単発の引用チェック：`utsushi citations`

```bash
utsushi citations --brand "freee" --domain freee.co.jp --topic "クラウド会計ソフト" --alias "フリー"
```

「言及されているが引用されていない（MENTIONED ONLY）」のように、AIがブランドを知っているのに自社サイトを出典として引いていない状態を可視化します。

---

## 日本語特化のポイント

- **日本語クエリセット**：「{topic}でおすすめは？」「{brand}の評判は？」など、日本人が実際にAIへ投げる質問を意図別（発見/比較/推奨/代替/評判）に用意
- **表記ゆれに強い照合**：NFKC正規化（全角/半角・カナ統一）＋エイリアスで、`ＡＣＭＥ`・`ｱｸﾒ`・`マネフォ` などを同一ブランドとして判定
- **日本語の引用シグナル検出**：出典提示（「〜によると」「調査では」）、統計（割/件/倍/％）、引用（「…」と〜が述べた）、論理接続（したがって/一方）など、AIに引用されやすい日本語の書き方を採点
- **日本語の改善提案**：そのまま行動に移せる日本語の推奨アクション

---

## スコアリングの根拠

改善側の指標は査読付き研究（[GEO: Generative Engine Optimization, Princeton 等, KDD 2024](https://arxiv.org/abs/2311.09735)）に基づきます。出典・統計・引用の追加がAI回答での可視性を最大40%向上させる一方、キーワードの詰め込みは逆効果という知見を採点に反映しています。

---

## 技術構成

- Python 3.9+ / Click（CLI）
- 観測：BYOKで各AIエンジンを照会（Perplexity Sonar 等）
- 時系列：SQLite（`~/.geo-optimizer/voice.db`）で日次スナップショット
- 監査：HTML取得 → 8カテゴリ100点スコアリング ＋ 引用されやすさ（citability）検出

---

## ライセンスと帰属

MIT License。

Utsushi は [geo-optimizer-skill](https://github.com/Auriti-Labs/geo-optimizer-skill)（MIT, Juan Camilo Auriti）のフォークで、日本市場向けに観測・改善・推奨を日本語化・拡張したものです。詳細は [`NOTICE`](NOTICE) を参照してください。上流の英語READMEは [`docs/README.upstream.en.md`](docs/README.upstream.en.md) に保存しています。

---

## ロードマップ

- [ ] Google AI Overviews / AI Mode のトラッキング（UIキャプチャ）
- [ ] 業種別の日本語クエリテンプレート集
- [ ] 占有率推移のグラフ／Webダッシュボード
- [ ] 日本語コンテンツ向けの可読性スコア
