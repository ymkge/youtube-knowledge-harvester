# YouTube Knowledge Harvester - Agent Guidelines

このファイルは、本リポジトリで作業するAIエージェント（Antigravity, Cursor, Copilot 等）が遵守すべきプロジェクト固有の規約、アーキテクチャ方針、開発ルールを定義したものです。

---

## 1. プロジェクトの基本理念・目的
- **YouTube Knowledge Harvester** は、YouTube動画の字幕とメタデータを取得し、Gemini APIを用いてAIエージェント/RAGが効率的に参照・引用できる**高品質な構造化Markdown（.md）**を一括生成・保存・エクスポートするOSSです。
- **責務の分離（重要）**:
  - 本アプリ内に**ベクトルDB（Chroma, SQLite-vec等）やEmbedding生成処理を組み込まない**でください。
  - 本リポジトリの責務は「高品質・高精度の構造化Markdownを出力すること」に特化し、ベクトル化やインデックス作成は下流のAIエージェント/RAGシステム側に委ねます。

---

## 2. アーキテクチャとディレクトリ構成

```text
.
├── app.py                  # Streamlit Web UIエントリポイント
├── core/
│   ├── __init__.py
│   ├── extractor.py        # yt-dlp / 字幕取得パイプライン
│   ├── summarizer.py       # Gemini API連携・構造化プロンプト管理
│   └── exporter.py         # Markdown保存・ZIPアーカイブ生成
├── tests/                  # ユニットテスト (unittest)
└── output/knowledge/       # デフォルトのMarkdown出力先
```

### 設計原則
- **疎結合設計**: `core/` 配下の各モジュールは Streamlit (`app.py`) に依存せず、独立してCLIや他スクリプトから呼び出し可能であること。
- **データモデル**: 内部のデータ受け渡しには Pydantic モデル（`VideoMetadata`, `SubtitleSnippet`, `VideoTranscriptData`）を使用し、型安全性を確保すること。

---

## 3. RAG向けMarkdownフォーマット要件（厳守）

出力される `.md` ファイルは、以下の仕様を厳格に維持してください。

```markdown
---
title: "動画タイトル"
video_id: "VIDEO_ID"
channel: "チャンネル名"
source_url: "https://www.youtube.com/watch?v=VIDEO_ID"
published_at: "YYYY-MM-DD"
tags:
  - "タグ1"
  - "タグ2"
  - "タグ3"
summary: "動画全体の要約を150字程度で簡潔かつ具体的に記述"
---

# 動画タイトル

## 💡 要点 (TL;DR)
- 要点1
- 要点2
- 要点3（3〜5項目）

## 📖 トピック別詳細

### [MM:SS] トピック見出し
> 🔗 [該当箇所を再生](https://www.youtube.com/watch?v=VIDEO_ID&t=開始秒s)

トピックの内容を詳細にまとめます。
- 手順、Tips、コマンド、重要概念等を明瞭に記述
- URL末尾の「t=開始秒s」はセクション開始秒を正確に計算
```

---

## 4. コーディング・開発ガイドライン

### 言語とスタイル
- **Python**: 3.10以上対応
- **型アノテーション**: `from __future__ import annotations` を利用し、すべての関数・メソッドに適切な型ヒントを付与する。
- **エラーハンドリング & レート制限対策**:
  - 字幕取得不可（字幕なし動画）や一時的なAPIエラー時は、**バッチ全体を停止させず、適切にスキップ＆ログ記録**して後続処理を継続すること。
  - YouTube側（`IpBlocked`）やGemini API側（`429 RESOURCE_EXHAUSTED`）のレート制限対策として、指数バックオフリトライおよび適切なウェイト間隔（2.5〜3秒以上）を維持すること。
  - 詳細は [`docs/knowledge/troubleshooting_rate_limits.md`](./docs/knowledge/troubleshooting_rate_limits.md) を参照。
  - エラーログやステータスメッセージはユーザーに分かりやすい表現にする。

### ライブラリ・SDK利用方針
- **Gemini API**: レガシーな `google-generativeai` ではなく、Googleの公式新SDKである **`google-genai`**（`from google import genai`）を使用すること。
- **利用可能モデル**: デフォルトは `gemini-flash-lite-latest`。Streamlit UI上のプルダウンで `gemini-flash-lite-latest` または `gemini-flash-latest` を選択可能とする。
- **動画メタデータ抽出**: `yt-dlp` は `extract_flat=True` を指定し、動画ファイルをダウンロードしないこと。

### セキュリティ・シークレット管理
- **APIキー等のハードコード禁止**: Gemini API Keyやトークンは絶対にコード内に直書きせず、`.env` または環境変数から読み込むこと。
- **Git管理対象外**: `.env`, `output/`, `*.zip`, `.streamlit/secrets.toml` 等は Git コミットに含めないこと。

### 開発・プルリクエスト運用ワークフロー（厳守）
本プロジェクトの開発は、必ず以下のステップバイステップの承認フローに従って進行すること：

1. **ステップ1: Issue発行 & 実装計画書の作成**
   - Issueが発行されたら、対応するブランチ（`feature/issue-{番号}-{概要}`, `fix/issue-{番号}-{概要}`）を作成する。
   - すぐに実装コードを書かず、まず**実装計画書（Implementation Plan）**を作成し、ユーザー（Antigravity CLI / アーティファクト）で確認できるように提示する。
   - ユーザーからの **「OK / NG」の連絡を待ち、OKが出るまで実装を開始しない** こと。

2. **ステップ2: 実装 & ウォークスルーの作成**
   - ユーザーから計画書のOK受領後、実装およびテスト（`unittest`, `py_compile`）を実施する。
   - 実装終了時点で**ウォークスルー（Walkthrough: 変更点、動作確認・検証結果、操作手順）**を作成し、ユーザーに提示する。
   - ユーザーからの **「確認・OK」の連絡を待ち、OKが出るまでPR作成に進まない** こと。

3. **ステップ3: プルリクエスト（PR）の作成**
   - ウォークスルーのOK受領後、プルリクエストを作成する。
   - **PRのタイトルおよびDescription（概要・変更点・検証内容・関連Issue）を同時に日本語で作成** して提示する。
   - **コミットメッセージ**: 必ず**日本語**で記述すること。
   - **Issue の自動クローズ禁止**: PR 本文に `Closes #XX`, `Fixes #XX`, `Resolves #XX` などのキーワードを含めないこと（参照表記は `関連Issue: #XX` とする）。

4. **ステップ4: レビュー・マージ後のブランチ整理**
   - ユーザーによるPRレビューが行われ、`main` にマージされた後、マージ済みの作業ブランチ（ローカルおよびリモート）を綺麗に削除・整理すること。

---

## 5. テストと品質検証

機能追加やリファクタリングを行った際は、必ず以下を実行してパスすることを確認してください。

```bash
# 1. ユニットテストの実行
python3 -m unittest discover tests

# 2. 構文チェック
python3 -m py_compile app.py core/*.py
```
