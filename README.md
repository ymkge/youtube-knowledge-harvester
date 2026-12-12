# YouTube Knowledge Harvester 🎬📚

[![Python Version](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Streamlit](https://img.shields.io/badge/UI-Streamlit-FF4B4B.svg)](https://streamlit.io/)
[![Gemini API](https://img.shields.io/badge/Powered%20by-Gemini%20Flash-4E75F6.svg)](https://ai.google.dev/)

YouTubeチャンネルの直近動画から字幕・メタデータを取得し、Gemini APIを用いてAIエージェント（RAG: Retrieval-Augmented Generation）が参照しやすい**構造化Markdown（.md）ファイル**を一括生成・保存・エクスポートするオープンソースのローカルWebアプリケーションです。

---

## 🌟 特徴

- ⚡ **高速メタデータ抽出**: `yt-dlp` のメタデータ走査 (`extract_flat=True`) により、動画をダウンロードすることなく直近指定件数（1〜200件）の動画情報を瞬時に取得。
- 🎙️ **多言語フォールバック字幕取得**: `youtube-transcript-api` を利用し、日本語手動字幕 $\rightarrow$ 日本語自動生成字幕 $\rightarrow$ 英語字幕 $\rightarrow$ その他字幕 の順でスマートに取得。字幕が存在しない動画は自動スキップしバッチ処理を継続。
- 🤖 **Gemini Flash による高品質要約**: タイムスタンプ付き字幕や音声を構造化し、TL;DR、トピック別詳細、該当再生秒数リンク付きのMarkdownを出力。モデルは `gemini-flash-lite-latest`（デフォルト）および高精度な `gemini-flash-latest` をUI上で選択可能。
- 🔊 **音声モード & 自動サーキットブレーカー**: YouTubeからのIPアクセス制限（429）検知時に自動で音声ストリーム直接取得モードへ切り替えて処理を継続。最初から字幕APIをバイパスして音声認識で取得するモードも搭載。
- 🛡️ **レート制限・クォータ保護対策**: リクエスト間隔の調整（デフォルト6.0秒）、バッチ休憩（10件ごとに45秒クールダウン）、一時エラー時の指数バックオフ・モデルフォールバックに加え、日次クォータ上限（RPD）到達時には安全に自動停止（STOP）します。
- ⏩ **差分実行 & 完了通知**: 既存ファイルを自動スキップして未処理分のみ取得可能。処理所要時間の計測・サマリー表示や、完了時のトーストポップアップ・ブラウザデスクトップ通知にも対応しています。
- 📂 **RAG最適化フォーマット**:
  - YAML Frontmatter にメタデータ（タイトル、動画ID、チャンネル名、URL、投稿日、タグ、150字サマリー）を完全保持。
  - セクション見出しに開始タイムスタンプと動画のダイレクト再生URL（`t=開始秒s`）を付与。
- 💾 **即時ローカル保存 & 一括ZIPダウンロード**: 指定フォルダへのダイレクト保存に加え、Web UI上からワンクリックで全ファイルをZIPダウンロード可能。
- 🧩 **クリーンアーキテクチャ**: アプリ内に独自のベクトルDBを持たず、純粋なMarkdownファイル群を出力するため、Antigravity CLI、Cursor、Claude、ChatGPT等の各種AIエージェントや既存RAGパイプラインにそのまま組み込めます。

---

## 📋 ディレクトリ構成

```text
.
├── .env.example            # 環境変数設定テンプレート
├── .gitignore
├── AGENTS.md               # AIエージェント向け開発ガイドライン
├── README.md               # ドキュメント（本ファイル）
├── requirements.txt        # 依存ライブラリ一覧
├── app.py                  # Streamlit Web UIエントリポイント
├── core/
│   ├── __init__.py
│   ├── extractor.py        # yt-dlp / 字幕・音声取得パイプライン
│   ├── summarizer.py       # Gemini API連携・構造化プロンプト管理
│   └── exporter.py         # Markdown保存・ZIPアーカイブ生成
├── docs/
│   └── knowledge/          # トラブルシューティング・開発知見ドキュメント
├── tests/
│   └── test_components.py  # ユニットテスト
└── output/
    └── knowledge/          # デフォルトのMarkdown出力先
```

---

## 🚀 クイックスタート

### 1. リポジトリのクローン & 移動

```bash
git clone https://github.com/your-username/youtube-knowledge-harvester.git
cd youtube-knowledge-harvester
```

### 2. Python仮想環境の準備と依存パッケージのインストール

Python 3.10以上を推奨します。

```bash
python3 -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3. 環境変数の設定

`.env.example` をコピーして `.env` を作成し、Gemini APIキーを設定します。

```bash
cp .env.example .env
```

`.env` を編集:
```env
GEMINI_API_KEY=your_actual_gemini_api_key_here
```
> [!TIP]
> Gemini API Keyは [Google AI Studio](https://aistudio.google.com/) から無料で即座に取得できます。セキュリティ保護のため、APIキーはWeb UI上には表示されず、`.env` ファイルからのみ安全に読み込まれます。

### 4. Web UIの起動

```bash
streamlit run app.py
```

ブラウザで `http://localhost:8501` が自動的に開き、以下UIが表示されます。

<img width="1891" height="900" alt="スクリーンショット 2026-11-11 12 25 20" src="https://github.com/user-attachments/assets/6efbbff8-e339-4ed3-98b6-baced77ea7be" />


---

## 🖥️ 使い方

1. **YouTubeチャンネルURL または 単体動画URL**: 対象チャンネルのURL（例: `https://www.youtube.com/@channel_name`）または単体動画のURL（例: `https://www.youtube.com/watch?v=...`、`https://youtu.be/...`、`https://www.youtube.com/shorts/...`）を入力します（種別は自動判別されます）
2. **取得動画件数**: チャンネルURL指定時に直近何件の動画を取得するか指定（デフォルト: 50件、範囲: 1〜200件。単体動画URL指定時は無視されます）
3. **ローカル出力先ディレクトリ**: Markdownファイルの保存先（デフォルト: `./output/knowledge/`。存在しないサブディレクトリも自動作成されます）
4. **サイドバー詳細設定**:
   - **Gemini モデル**: `gemini-flash-lite-latest`（デフォルト）または `gemini-flash-latest` を選択
   - **リクエスト間隔 / バッチ休憩**: API負荷・Bot検知防止のための待機秒数（デフォルト: 6.0秒）や一定件数ごとのクールダウン（デフォルト: 10件ごとに45秒）を調整
   - **ファイル名・差分実行オプション**: 「ファイル名に投稿日を付加する」「既存ファイルをスキップ (差分実行)」「動画IDで横断重複スキップ (サブフォルダ・リネーム対応)」を切り替え（いずれもデフォルトON）
   - **音声モード / 完了通知**: 「最初から音声モードで取得 (字幕APIをバイパス)」「処理完了時にブラウザ通知を送る」を必要に応じて設定
5. **「🚀 ナレッジ抽出を開始」をクリック**:
   - リアルタイムに進捗バーとログが更新されます。
   - 字幕のない動画はスキップされ、全体の処理は中断されません。日次クォータ上限に達した場合は安全に自動停止し、それまでに保存した成果物は保持されます。
6. **完了後**:
   - 所要時間を含む処理結果サマリーとプレビューが表示され、画面内ポップアップ（トースト）やブラウザ通知で完了をお知らせします。
   - ローカルフォルダへ `{YYYYMMDD}_{video_id}.md`（または `{video_id}.md`）形式で直接保存されます。
   - 「生成された全MarkdownファイルをZIPでダウンロード」ボタンから一括ダウンロードも可能です。

---

## 📄 生成されるMarkdownの仕様 (RAG最適化)

生成される各ファイルは、LLMエージェントがメタデータ検索および本文参照を行いやすいように設計されています。

```markdown
---
title: "動画タイトル"
video_id: "dQw4w9WgXcQ"
channel: "チャンネル名"
source_url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
published_at: "2024-01-15"
tags:
  - "AI"
  - "Python"
  - "RAG"
summary: "本動画では、最新のAIエージェントアーキテクチャとRAGパイプラインの構築手法について解説しています。"
---

# 動画タイトル

## 💡 要点 (TL;DR)
- 要点1
- 要点2
- 要点3

## 📖 トピック別詳細

### [00:45] はじめに：AIエージェントの概要
> 🔗 [該当箇所を再生](https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=45s)

概要と背景の説明...

### [03:20] 実践チュートリアルと環境構築
> 🔗 [該当箇所を再生](https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=200s)

具体的なコマンドや手順、注意事項...
```

---

## 🤖 AIエージェント（Antigravity CLI / Cursor 等）での活用法

出力された Markdown ファイル群は、ベクトル検索やエージェントのコンテキストとしてそのまま活用できます。

### 1. Antigravity CLI や Claude Code 等のコーディングエージェント
プロジェクト直下に `output/knowledge/` を置いたままエージェントを実行すると、エージェントはFrontmatterや見出しを自然にgrep/参照し、最新のナレッジやチュートリアルを参照したコーディングを行えます。

### 2. Cursor / VS Code (RAG & Codebase Indexing)
Cursorの「Docs」やコードベースインデックス対象に `output/knowledge/` を指定することで、動画内の解説やTipsをチャット内で参照できます。

### 3. LangChain / LlamaIndex
マークダウンローダー（`UnstructuredMarkdownLoader` や `DirectoryLoader`）を用いてインジェストし、Frontmatterをチャンクのメタデータとして保持したベクトルストアを簡単に構築できます。

---

## 🛠️ トラブルシューティング

- **「チャンネル情報の取得に失敗しました」と表示される場合:**
  - YouTubeチャンネルのURL形式を確認してください（例: `https://www.youtube.com/@GoogleCloudTech`）。
  - インターネット接続を確認してください。
- **「字幕が存在しないか取得できなかったためスキップ」が連続する場合:**
  - そのチャンネルの動画で字幕（手動または自動生成）が有効化されているか確認してください。音楽動画や字幕のない動画は通常モードではスキップ対象となります。
  - 字幕がない動画やIPブロック（429）発生時でもナレッジを抽出したい場合は、サイドバーの **「最初から音声モードで取得 (字幕APIをバイパス)」** をONにして再実行してください（既存ファイルはスキップされます）。
- **Gemini APIのエラー (429 RESOURCE_EXHAUSTED 等):**
  - 日次クォータ上限（RPD）に達した場合は、無駄なリトライを防ぎ処理を安全に自動停止します。デフォルトの `gemini-flash-lite-latest` を利用するか、クォータ回復後に再実行してください（有料プランのAPIキーでも利用可能です）。

---

## 📜 ライセンス

本プロジェクトは [MIT License](LICENSE) の下で公開されています。
