"""Streamlit Web UI for YouTube Knowledge Harvester."""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Dict, List

import streamlit as st
import streamlit.components.v1 as components
from dotenv import load_dotenv

from core.exporter import MarkdownExporter, format_duration, generate_filename
from core.extractor import (
    VideoMetadata,
    VideoTranscriptData,
    YouTubeIpBlockedException,
    download_video_audio,
    extract_video_id,
    fetch_channel_videos,
    fetch_single_video,
    fetch_video_transcript,
    fetch_video_upload_date,
)
from core.summarizer import (
    AVAILABLE_MODELS,
    DEFAULT_MODEL,
    GeminiQuotaExhaustedException,
    GeminiSummarizer,
)

# Load .env file
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

st.set_page_config(
    page_title="YouTube Knowledge Harvester",
    page_icon="🎬",
    layout="wide",
)


def init_session_state():
    """Initialize Streamlit session state variables."""
    if "is_processing" not in st.session_state:
        st.session_state.is_processing = False
    if "results" not in st.session_state:
        st.session_state.results = []
    if "logs" not in st.session_state:
        st.session_state.logs = []
    if "zip_data" not in st.session_state:
        st.session_state.zip_data = None
    if "stats" not in st.session_state:
        st.session_state.stats = {
            "success": 0,
            "skipped_existing": 0,
            "no_transcript": 0,
            "error": 0,
            "total": 0,
            "elapsed_time": None,
        }


init_session_state()

# ----------------- Sidebar Configuration -----------------
with st.sidebar:
    st.header("⚙️ 設定 (Settings)")

    env_api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_api_key:
        st.success("🔒 Gemini API Key: 設定済み (.env)")
    else:
        st.error("⚠️ Gemini API Key: 未設定 (.env を確認)")
    st.caption("※ セキュリティ保護のため、APIキーは画面上に表示されません。`.env` ファイルからのみ読み込まれます。")

    model_input = st.selectbox(
        "Gemini モデル",
        options=AVAILABLE_MODELS,
        index=0,
        help="利用するGeminiモデルを選択してください（デフォルト: gemini-flash-lite-latest）。",
    )

    interval_sec = st.slider(
        "リクエスト間隔 (秒)",
        min_value=1.0,
        max_value=20.0,
        value=6.0,
        step=0.5,
        help="各動画処理ごとの待機時間。YouTubeおよびGemini APIのレート制限（Bot検知や429エラー）を防ぐためデフォルト6.0秒（推奨: 5〜8秒）に設定されています。",
    )

    enable_cooldown = st.checkbox(
        "バッチ休憩（クールダウン）を有効化",
        value=True,
        help="一定件数を処理するごとに安全な待機時間を自動で挟み、大量取得時のBot検知やクォータ超過を防止します。",
    )

    if enable_cooldown:
        col_cd1, col_cd2 = st.columns(2)
        with col_cd1:
            cooldown_every = st.number_input(
                "休憩頻度 (件)",
                min_value=3,
                max_value=30,
                value=10,
                step=1,
                help="何件処理するごとに休憩を挟むかを指定します（デフォルト: 10件）。",
            )
        with col_cd2:
            cooldown_sec = st.number_input(
                "休憩時間 (秒)",
                min_value=10,
                max_value=300,
                value=45,
                step=5,
                help="休憩時の待機秒数を指定します（デフォルト: 45秒）。",
            )
    else:
        cooldown_every = 999999
        cooldown_sec = 0

    prefix_date_option = st.checkbox(
        "ファイル名に投稿日を付加する",
        value=True,
        help="ON: {YYYYMMDD}_{video_id}.md / OFF: {video_id}.md",
    )

    skip_existing_option = st.checkbox(
        "既存ファイルをスキップ (差分実行)",
        value=True,
        help="出力先にすでに存在する動画の再取得・再生成をスキップし、未処理分のみを高速に実行します。",
    )

    cross_dir_skip_option = st.checkbox(
        "動画IDで横断重複スキップ (サブフォルダ・リネーム対応)",
        value=True,
        disabled=not skip_existing_option,
        help="ONにすると ./output/knowledge 配下のサブフォルダや手動リネーム済みファイル、投稿日オプション違いのファイルも YAML Frontmatter の video_id で検出してスキップします。",
    )

    bypass_subtitles_to_audio = st.checkbox(
        "最初から音声モードで取得 (字幕APIをバイパス)",
        value=False,
        help="現在YouTubeからIPブロック（429エラー）を受けている場合や、字幕APIを一切使わずに安全に音声認識で取得したい場合にONにしてください。",
    )

    enable_desktop_notification = st.checkbox(
        "処理完了時にブラウザ通知を送る",
        value=True,
        help="処理が完了（または停止）した際に、ブラウザのデスクトップ通知（Notification API）を送信します。",
    )

    st.markdown("---")
    st.markdown("### 💡 について")
    st.caption(
        "YouTube Knowledge Harvester は、チャンネルの直近動画から字幕を取得し、"
        "AIエージェント（RAG）が参照しやすい構造化Markdownファイルを一括生成・保存します。"
    )

# ----------------- Main UI -----------------
st.title("🎬 YouTube Knowledge Harvester")
st.markdown(
    "YouTubeチャンネルから字幕付き動画を走査し、Gemini APIで高品質な **RAG用構造化Markdown** を自動生成します。"
)

with st.form("harvester_form"):
    channel_url = st.text_input(
        "YouTubeチャンネルURL または 単体動画URL *",
        placeholder="https://www.youtube.com/@channel_name または https://www.youtube.com/watch?v=...",
        help="チャンネルURL（一括取得）または単体動画URL（watch?v=, youtu.be/, shorts/ 等）を入力してください。種別は自動判別されます。",
    )

    col1, col2 = st.columns(2)
    with col1:
        max_videos = st.number_input(
            "取得動画件数 (直近 n 件)",
            min_value=1,
            max_value=200,
            value=50,
            step=5,
            help="チャンネルURL指定時に取得する最新動画の件数です（1〜200）。単体動画URL指定時は無視されます。",
        )
    with col2:
        output_dir = st.text_input(
            "ローカル出力先ディレクトリ",
            value="./output/knowledge/",
            help="生成されたMarkdownファイルの保存先パス。",
        )

    submit_button = st.form_submit_button(
        "🚀 ナレッジ抽出を開始",
        use_container_width=True,
        type="primary",
        disabled=st.session_state.is_processing,
    )

# ----------------- Processing Logic -----------------
if submit_button:
    if not channel_url.strip():
        st.error("YouTubeチャンネルURLまたは単体動画URLを入力してください。")
    elif not env_api_key:
        st.error("⚠️ Gemini API Key が設定されていません。プロジェクト直下の .env ファイルに GEMINI_API_KEY を設定してください。")
    else:
        st.session_state.is_processing = True
        st.session_state.results = []
        st.session_state.logs = []
        st.session_state.zip_data = None
        st.session_state.stats = {
            "success": 0,
            "skipped_existing": 0,
            "no_transcript": 0,
            "error": 0,
            "total": 0,
            "elapsed_time": None,
        }

        try:
            summarizer = GeminiSummarizer(api_key=env_api_key, model=model_input.strip())
            exporter = MarkdownExporter(output_dir=output_dir.strip())
        except Exception as e:
            st.error(f"初期化エラー: {e}")
            st.session_state.is_processing = False
            st.stop()

        status_container = st.empty()
        progress_bar = st.progress(0)
        log_expander = st.expander("📝 リアルタイム実行ログ", expanded=True)
        log_placeholder = log_expander.empty()

        def append_log(message: str):
            st.session_state.logs.append(message)
            log_placeholder.markdown("\n".join(st.session_state.logs[-20:]))

        start_time = time.time()
        input_url = channel_url.strip()
        single_video_id = extract_video_id(input_url)

        if single_video_id:
            with status_container.container():
                st.info(f"🎬 単体動画のメタデータを取得中... ({single_video_id})")
            try:
                single_video = fetch_single_video(input_url)
            except Exception as e:
                st.error(f"動画情報の取得中にエラーが発生しました: {e}")
                st.session_state.is_processing = False
                st.stop()

            if not single_video:
                st.warning("動画情報が見つかりませんでした。URLを確認してください。")
                st.session_state.is_processing = False
                st.stop()

            videos: List[VideoMetadata] = [single_video]
            total_videos = 1
            st.session_state.stats["total"] = total_videos
            append_log(f"✅ 単体動画を検出しました: {single_video.title} ({single_video.video_id})。取得・要約を開始します。")
        else:
            with status_container.container():
                st.info("📡 チャンネル動画一覧を取得中...")

            try:
                videos: List[VideoMetadata] = fetch_channel_videos(
                    channel_url=input_url,
                    max_results=int(max_videos),
                )
            except Exception as e:
                st.error(f"チャンネル走査中にエラーが発生しました: {e}")
                st.session_state.is_processing = False
                st.stop()

            if not videos:
                st.warning("動画が見つかりませんでした。URLを確認してください。")
                st.session_state.is_processing = False
                st.stop()

            total_videos = len(videos)
            st.session_state.stats["total"] = total_videos
            append_log(f"✅ 合計 {total_videos} 件の動画メタデータを検出しました。順次字幕取得・要約を開始します。")

        saved_files: Dict[str, str] = {}
        processed_count = 0  # 実アクセス（字幕取得・API呼び出し）を行った件数カウント
        audio_mode_active = bool(bypass_subtitles_to_audio)

        if audio_mode_active:
            append_log("🎙️ 【最初から音声モード】が有効です。YouTube字幕APIを完全バイパスし、音声ストリームから直接ナレッジを抽出します。")

        def on_gemini_retry(attempt: int, wait_sec: float, err: str):
            err_lower = err.lower()
            if any(p in err_lower for p in ["503", "unavailable", "high demand"]):
                reason = "Google側の一時的高負荷 (503 UNAVAILABLE)"
            elif any(p in err_lower for p in ["429", "resource_exhausted", "quota"]):
                reason = "Gemini APIレート制限 (429)"
            elif any(p in err_lower for p in ["failed_precondition", "active state"]):
                reason = "Geminiファイル処理待機・再アップロード (400)"
            else:
                reason = "Gemini API一時通信エラー"
            append_log(
                f"⏳ {reason}を検知。{wait_sec:.0f}秒待機して再試行します (試行 {attempt}/3)..."
            )

        video_id_index: Dict[str, Path] = {}
        if skip_existing_option and cross_dir_skip_option:
            video_id_index = exporter.build_video_id_index(
                search_roots=[exporter.output_dir, "./output/knowledge"]
            )
            append_log(f"🔎 既存ナレッジの video_id インデックスを構築しました ({len(video_id_index)} 件検出)。")

        stopped_due_to_quota = False
        for idx, video in enumerate(videos, start=1):
            progress_ratio = idx / total_videos
            progress_bar.progress(progress_ratio)

            with status_container.container():
                st.markdown(
                    f"**⏳ [{idx}/{total_videos}] 処理中: [{video.title}]({video.url})**"
                )

            # 0a. 動画IDベースの横断重複スキップ判定（投稿日取得より前に実行して通信を節約）
            if skip_existing_option and cross_dir_skip_option:
                existing_path = video_id_index.get(video.video_id)
                if existing_path and existing_path.exists():
                    try:
                        existing_content = existing_path.read_text(encoding="utf-8")
                        saved_files[existing_path.name] = existing_content
                        st.session_state.results.append(
                            {
                                "title": video.title,
                                "video_id": video.video_id,
                                "url": video.url,
                                "path": str(existing_path),
                                "filename": existing_path.name,
                                "content": existing_content,
                            }
                        )
                        st.session_state.stats["skipped_existing"] += 1
                        append_log(
                            f"⏩ [{idx}/{total_videos}] 既存動画 (video_id: {video.video_id}) を検出したためスキップ: {existing_path.name}"
                        )
                        continue
                    except Exception:
                        pass

            # 投稿日補完: upload_date が未設定ならオンデマンド取得
            if not video.upload_date:
                fetched_date = fetch_video_upload_date(video.video_id)
                if fetched_date:
                    video.upload_date = fetched_date

            filename = generate_filename(video, prefix_date=prefix_date_option)
            target_file_path = exporter.output_dir / filename

            # 0b. 従来モード: 出力先ディレクトリ内のパス完全一致スキップ判定
            if skip_existing_option and not cross_dir_skip_option and target_file_path.exists():
                try:
                    existing_content = target_file_path.read_text(encoding="utf-8")
                    saved_files[filename] = existing_content
                    st.session_state.results.append(
                        {
                            "title": video.title,
                            "video_id": video.video_id,
                            "url": video.url,
                            "path": str(target_file_path),
                            "filename": filename,
                            "content": existing_content,
                        }
                    )
                    st.session_state.stats["skipped_existing"] += 1
                    append_log(f"⏩ [{idx}/{total_videos}] 既存ファイルを検出したためスキップ: {filename}")
                    continue
                except Exception:
                    pass

            processed_count += 1
            markdown_content = None

            # 1. 音声モード（最初からON、またはサーキットブレーカー発動後）
            if audio_mode_active:
                append_log(f"🎙️ [{idx}/{total_videos}] 音声ストリームを取得中: {video.title} ({video.video_id})")
                audio_path = download_video_audio(video)
                if not audio_path:
                    append_log(f"❌ [{idx}/{total_videos}] 音声ストリーム取得失敗のためスキップ: {video.title}")
                    st.session_state.stats["error"] += 1
                    time.sleep(interval_sec)
                    continue

                append_log(f"🤖 [{idx}/{total_videos}] 音声からGeminiでMarkdown生成中...")
                try:
                    markdown_content = summarizer.summarize_audio(
                        audio_path=audio_path,
                        metadata=video,
                        on_retry=on_gemini_retry,
                    )
                except GeminiQuotaExhaustedException as qe:
                    append_log(f"🛑 [{idx}/{total_videos}] Gemini APIの1日あたり無料クォータ上限に達したため、処理を安全に自動停止しました: {qe}")
                    logger.error(f"Batch stopped due to Gemini quota exhaustion: {qe}")
                    st.session_state.stats["error"] += 1
                    stopped_due_to_quota = True
                    break
                except Exception as e:
                    append_log(f"❌ [{idx}/{total_videos}] Gemini音声要約失敗 ({video.title}): {e}")
                    logger.error(f"Failed to summarize audio for {video.video_id}: {e}")
                    st.session_state.stats["error"] += 1
                    time.sleep(interval_sec)
                    continue
                finally:
                    if audio_path and Path(audio_path).exists():
                        try:
                            Path(audio_path).unlink(missing_ok=True)
                        except Exception:
                            pass

            else:
                # 2. 通常字幕モード（IPブロック検知時に自動サーキットブレーカー発動）
                append_log(f"▶ [{idx}/{total_videos}] 字幕を取得中: {video.title} ({video.video_id})")
                try:
                    transcript_data = fetch_video_transcript(video)
                except YouTubeIpBlockedException:
                    append_log(
                        f"⚡ [{idx}/{total_videos}] YouTubeのIPアクセス制限（429）を検知しました。"
                        f"自動サーキットブレーカーが発動し、以降の全動画を【音声ストリーム直接取得モード】に切り替えます！"
                    )
                    audio_mode_active = True

                    # 当該動画も即座に音声フォールバックで救済
                    append_log(f"🎙️ [{idx}/{total_videos}] 音声ストリームへ自動フォールバック中...")
                    audio_path = download_video_audio(video)
                    if not audio_path:
                        append_log(f"❌ [{idx}/{total_videos}] 音声ストリーム取得失敗のためスキップ: {video.title}")
                        st.session_state.stats["error"] += 1
                        time.sleep(interval_sec)
                        continue

                    try:
                        markdown_content = summarizer.summarize_audio(
                            audio_path=audio_path,
                            metadata=video,
                            on_retry=on_gemini_retry,
                        )
                    except GeminiQuotaExhaustedException as qe:
                        append_log(f"🛑 [{idx}/{total_videos}] Gemini APIの1日あたり無料クォータ上限に達したため、処理を安全に自動停止しました: {qe}")
                        logger.error(f"Batch stopped due to Gemini quota exhaustion: {qe}")
                        st.session_state.stats["error"] += 1
                        stopped_due_to_quota = True
                        break
                    except Exception as e:
                        append_log(f"❌ [{idx}/{total_videos}] Gemini音声要約失敗 ({video.title}): {e}")
                        logger.error(f"Failed to summarize audio for {video.video_id}: {e}")
                        st.session_state.stats["error"] += 1
                        time.sleep(interval_sec)
                        continue
                    finally:
                        if audio_path and Path(audio_path).exists():
                            try:
                                Path(audio_path).unlink(missing_ok=True)
                            except Exception:
                                pass

                else:
                    if not transcript_data:
                        append_log(f"⚠️ [{idx}/{total_videos}] 字幕が存在しないか取得できなかったためスキップ: {video.title}")
                        st.session_state.stats["no_transcript"] += 1
                        time.sleep(interval_sec)
                        continue

                    append_log(
                        f"📝 [{idx}/{total_videos}] 字幕取得成功 (言語: {transcript_data.language}, "
                        f"自動生成: {transcript_data.is_generated})。GeminiでMarkdown生成中..."
                    )

                    try:
                        markdown_content = summarizer.summarize(
                            transcript_data,
                            on_retry=on_gemini_retry,
                        )
                    except GeminiQuotaExhaustedException as qe:
                        append_log(f"🛑 [{idx}/{total_videos}] Gemini APIの1日あたり無料クォータ上限に達したため、処理を安全に自動停止しました: {qe}")
                        logger.error(f"Batch stopped due to Gemini quota exhaustion: {qe}")
                        st.session_state.stats["error"] += 1
                        stopped_due_to_quota = True
                        break
                    except Exception as e:
                        append_log(f"❌ [{idx}/{total_videos}] Gemini要約失敗 ({video.title}): {e}")
                        logger.error(f"Failed to summarize video {video.video_id}: {e}")
                        st.session_state.stats["error"] += 1
                        time.sleep(interval_sec)
                        continue

            # 3. ローカル保存
            if not markdown_content:
                append_log(f"❌ [{idx}/{total_videos}] 要約コンテンツが空のためスキップ: {video.title}")
                st.session_state.stats["error"] += 1
                time.sleep(interval_sec)
                continue

            try:
                saved_path = exporter.save_markdown(filename, markdown_content)
                saved_files[filename] = markdown_content
                video_id_index[video.video_id] = saved_path
                st.session_state.results.append(
                    {
                        "title": video.title,
                        "video_id": video.video_id,
                        "url": video.url,
                        "path": str(saved_path),
                        "filename": filename,
                        "content": markdown_content,
                    }
                )
                st.session_state.stats["success"] += 1
                append_log(f"✨ [{idx}/{total_videos}] 保存完了: {filename}")
            except Exception as e:
                append_log(f"❌ [{idx}/{total_videos}] 保存失敗 ({filename}): {e}")
                st.session_state.stats["error"] += 1

            time.sleep(interval_sec)

            # 4. バッチクールダウン判定 (指定件数ごとの長め休憩)
            if enable_cooldown and processed_count > 0 and (processed_count % cooldown_every == 0) and idx < total_videos:
                append_log(
                    f"☕ [{idx}/{total_videos}件進行中: 実アクセス{processed_count}件完了] "
                    f"YouTube/APIのレート制限・Bot検知を防止するため、{cooldown_sec}秒間のクールダウン待機に入ります..."
                )
                with status_container.container():
                    st.warning(
                        f"☕ レート制限防止のため {cooldown_sec} 秒間クールダウン中... "
                        f"({idx}/{total_videos} 件進行中 / 実アクセス {processed_count} 件完了)"
                    )
                time.sleep(cooldown_sec)

        # 所要時間の算出
        elapsed_sec = time.time() - start_time
        elapsed_str = format_duration(elapsed_sec)
        st.session_state.stats["elapsed_time"] = elapsed_str

        # ZIPアーカイブ作成
        if saved_files:
            st.session_state.zip_data = MarkdownExporter.create_zip_archive(saved_files)

        progress_bar.progress(1.0)
        if stopped_due_to_quota:
            status_container.warning(
                f"🛑 Gemini APIクォータ上限到達により処理を自動停止しました（全 {total_videos} 件中 {len(saved_files)} 件保存 / 経過時間: {elapsed_str}）"
            )
            st.toast(f"🛑 クォータ上限に達したため処理を停止しました（経過時間: {elapsed_str}）", icon="⚠️")
        else:
            status_container.success(
                f"🎉 処理が完了しました！（全 {total_videos} 件中 {len(saved_files)} 件保存 / 所要時間: {elapsed_str}）"
            )
            st.toast(f"🎉 ナレッジ取得が完了しました！（保存: {len(saved_files)}件 / 所要時間: {elapsed_str}）", icon="✅")
            st.balloons()

        # デスクトップ通知（Notification API）
        if enable_desktop_notification:
            notify_title = "ナレッジ取得が完了しました" if not stopped_due_to_quota else "ナレッジ取得が自動停止しました"
            notify_body = f"全 {total_videos} 件中 {len(saved_files)} 件保存 (所要時間: {elapsed_str})"
            components.html(
                f"""
                <script>
                if ("Notification" in window) {{
                    if (Notification.permission === "granted") {{
                        new Notification("{notify_title}", {{ body: "{notify_body}" }});
                    }} else if (Notification.permission !== "denied") {{
                        Notification.requestPermission().then(function(permission) {{
                            if (permission === "granted") {{
                                new Notification("{notify_title}", {{ body: "{notify_body}" }});
                            }}
                        }});
                    }}
                }}
                </script>
                """,
                height=0,
                width=0,
            )

        st.session_state.is_processing = False

# ----------------- Results & Download Section -----------------
if st.session_state.results:
    st.markdown("---")
    st.subheader("📊 処理結果サマリー")

    stat_col1, stat_col2, stat_col3, stat_col4, stat_col5, stat_col6 = st.columns(6)
    stat_col1.metric("走査対象動画", st.session_state.stats["total"])
    stat_col2.metric("新規保存成功", st.session_state.stats["success"])
    stat_col3.metric("既存スキップ", st.session_state.stats.get("skipped_existing", 0))
    stat_col4.metric("字幕なしスキップ", st.session_state.stats["no_transcript"])
    stat_col5.metric("エラー", st.session_state.stats["error"])
    stat_col6.metric("所要時間", st.session_state.stats.get("elapsed_time") or "-")

    # Download Button
    if st.session_state.zip_data:
        st.download_button(
            label="📦 生成された全MarkdownファイルをZIPでダウンロード",
            data=st.session_state.zip_data,
            file_name="youtube_knowledge_base.zip",
            mime="application/zip",
            type="primary",
            use_container_width=True,
        )

    st.markdown("### 📄 生成されたナレッジプレビュー")
    for item in st.session_state.results:
        with st.expander(f"📑 {item['filename']} — {item['title']}"):
            st.caption(f"保存先パス: `{item['path']}` | [元動画を開く]({item['url']})")
            st.markdown(item["content"])
