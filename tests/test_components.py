"""Unit tests for extractor, summarizer, and exporter modules."""

import io
import unittest
from unittest.mock import MagicMock, patch
import zipfile

from core.exporter import (
    MarkdownExporter,
    extract_video_id_from_markdown,
    format_duration,
    generate_filename,
    sanitize_filename,
)
from core.extractor import (
    SubtitleSnippet,
    VideoMetadata,
    VideoTranscriptData,
    extract_video_id,
    fetch_single_video,
    fetch_video_upload_date,
    normalize_channel_url,
)
from core.summarizer import (
    build_prompt,
    clean_markdown_output,
    format_published_date,
)


class TestExtractor(unittest.TestCase):
    def test_normalize_channel_url(self):
        self.assertEqual(
            normalize_channel_url("https://www.youtube.com/@test"),
            "https://www.youtube.com/@test/videos",
        )
        self.assertEqual(
            normalize_channel_url("https://www.youtube.com/@test/videos"),
            "https://www.youtube.com/@test/videos",
        )
        self.assertEqual(
            normalize_channel_url("https://www.youtube.com/@test/"),
            "https://www.youtube.com/@test/videos",
        )

    def test_transcript_formatting(self):
        meta = VideoMetadata(
            video_id="abc123xyz",
            title="Test Video",
            url="https://www.youtube.com/watch?v=abc123xyz",
        )
        subtitles = [
            SubtitleSnippet(start=10.5, duration=2.0, text="Hello"),
            SubtitleSnippet(start=75.0, duration=3.0, text="World"),
        ]
        data = VideoTranscriptData(
            metadata=meta,
            subtitles=subtitles,
            language="ja",
            is_generated=False,
        )
        formatted = data.formatted_transcript_text()
        self.assertIn("[00:10] Hello", formatted)
        self.assertIn("[01:15] World", formatted)

    @patch("core.extractor.yt_dlp.YoutubeDL")
    def test_fetch_video_upload_date(self, mock_ydl_cls):
        mock_ydl = MagicMock()
        mock_ydl_cls.return_value.__enter__.return_value = mock_ydl

        # 1. Success case
        mock_ydl.extract_info.return_value = {"upload_date": "20240501"}
        date = fetch_video_upload_date("test_id")
        self.assertEqual(date, "20240501")

        # 2. None case
        mock_ydl.extract_info.return_value = {}
        date_none = fetch_video_upload_date("test_id")
        self.assertIsNone(date_none)

        # 3. Exception case
        mock_ydl.extract_info.side_effect = Exception("Network error")
        date_err = fetch_video_upload_date("test_id")
        self.assertIsNone(date_err)

    def test_extract_video_id(self):
        self.assertEqual(extract_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ"), "dQw4w9WgXcQ")
        self.assertEqual(extract_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42s&list=PL123"), "dQw4w9WgXcQ")
        self.assertEqual(extract_video_id("https://m.youtube.com/watch?v=dQw4w9WgXcQ"), "dQw4w9WgXcQ")
        self.assertEqual(extract_video_id("https://youtu.be/dQw4w9WgXcQ?si=abc"), "dQw4w9WgXcQ")
        self.assertEqual(extract_video_id("https://www.youtube.com/shorts/abcDEF_1234"), "abcDEF_1234")
        self.assertEqual(extract_video_id("https://www.youtube.com/live/abcDEF-1234?feature=share"), "abcDEF-1234")
        self.assertEqual(extract_video_id("https://www.youtube.com/embed/dQw4w9WgXcQ"), "dQw4w9WgXcQ")
        # Channel URLs and invalid strings should return None
        self.assertIsNone(extract_video_id("https://www.youtube.com/@test"))
        self.assertIsNone(extract_video_id("https://www.youtube.com/@test/videos"))
        self.assertIsNone(extract_video_id("https://www.youtube.com/channel/UC1234567890"))
        self.assertIsNone(extract_video_id(""))

    @patch("core.extractor.yt_dlp.YoutubeDL")
    def test_fetch_single_video(self, mock_ydl_cls):
        mock_ydl = MagicMock()
        mock_ydl_cls.return_value.__enter__.return_value = mock_ydl

        # 1. Success case
        mock_ydl.extract_info.return_value = {
            "id": "dQw4w9WgXcQ",
            "title": "Sample Video",
            "channel": "Sample Channel",
            "channel_url": "https://www.youtube.com/@sample",
            "upload_date": "20260115",
            "duration": 180,
            "description": "Sample description",
        }
        meta = fetch_single_video("https://youtu.be/dQw4w9WgXcQ")
        self.assertIsNotNone(meta)
        self.assertEqual(meta.video_id, "dQw4w9WgXcQ")
        self.assertEqual(meta.title, "Sample Video")
        self.assertEqual(meta.channel, "Sample Channel")
        self.assertEqual(meta.upload_date, "20260115")
        self.assertEqual(meta.url, "https://www.youtube.com/watch?v=dQw4w9WgXcQ")

        # 2. Empty response case
        mock_ydl.extract_info.return_value = None
        self.assertIsNone(fetch_single_video("https://www.youtube.com/watch?v=dQw4w9WgXcQ"))

        # 3. Exception case
        mock_ydl.extract_info.side_effect = Exception("Video unavailable")
        with self.assertRaises(RuntimeError):
            fetch_single_video("https://www.youtube.com/watch?v=dQw4w9WgXcQ")


class TestSummarizer(unittest.TestCase):
    def test_format_published_date(self):
        self.assertEqual(format_published_date("20240115"), "2024-01-15")
        self.assertEqual(format_published_date("2024-01-15"), "2024-01-15")
        self.assertEqual(format_published_date(None), "Unknown")

    def test_clean_markdown_output(self):
        raw = "```markdown\n---\ntitle: test\n---\n# Test\n```"
        cleaned = clean_markdown_output(raw)
        self.assertEqual(cleaned, "---\ntitle: test\n---\n# Test")

        raw_no_tag = "```\n---\ntitle: test\n---\n```"
        self.assertEqual(clean_markdown_output(raw_no_tag), "---\ntitle: test\n---")

        clean_already = "---\ntitle: test\n---"
        self.assertEqual(clean_markdown_output(clean_already), "---\ntitle: test\n---")

    def test_build_prompt(self):
        meta = VideoMetadata(
            video_id="abc123xyz",
            title="Test Video",
            url="https://www.youtube.com/watch?v=abc123xyz",
            channel="Tech Channel",
            upload_date="20240501",
        )
        subtitles = [SubtitleSnippet(start=120.0, duration=5.0, text="Introduction to AI")]
        data = VideoTranscriptData(
            metadata=meta,
            subtitles=subtitles,
            language="ja",
            is_generated=False,
        )
        prompt = build_prompt(data)
        self.assertIn("abc123xyz", prompt)
        self.assertIn("Test Video", prompt)
        self.assertIn("[02:00] Introduction to AI", prompt)
        self.assertIn("summary:", prompt)
        self.assertIn("💡 要点 (TL;DR)", prompt)

    @patch("core.summarizer.genai.Client")
    def test_summarize_audio(self, mock_client_cls):
        from core.summarizer import GeminiSummarizer

        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        mock_file = MagicMock()
        mock_file.name = "files/test_audio_123"
        mock_file.state = "ACTIVE"
        mock_client.files.upload.return_value = mock_file

        mock_response = MagicMock()
        mock_response.text = "---\ntitle: Audio Title\n---\n# Audio Title"
        mock_client.models.generate_content.return_value = mock_response

        summarizer = GeminiSummarizer(api_key="fake-key")
        meta = VideoMetadata(
            video_id="vid123",
            title="Audio Title",
            url="https://www.youtube.com/watch?v=vid123",
        )

        import tempfile
        from pathlib import Path
        with tempfile.NamedTemporaryFile(suffix=".webm") as tmp:
            result = summarizer.summarize_audio(audio_path=tmp.name, metadata=meta)

        self.assertIn("Audio Title", result)
        mock_client.files.upload.assert_called_once()
        # Verify that UploadFileConfig with mime_type='audio/webm' was passed
        _, kwargs = mock_client.files.upload.call_args
        self.assertIn("config", kwargs)
        self.assertEqual(kwargs["config"].mime_type, "audio/webm")
        mock_client.files.delete.assert_called_once_with(name="files/test_audio_123")

    @patch("core.summarizer.genai.Client")
    def test_summarize_success(self, mock_client_cls):
        from core.summarizer import GeminiSummarizer

        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        mock_response = MagicMock()
        mock_response.text = "---\ntitle: Test Video\n---\n# Test Video"
        mock_client.models.generate_content.return_value = mock_response

        summarizer = GeminiSummarizer(api_key="fake-key")
        meta = VideoMetadata(
            video_id="abc123xyz",
            title="Test Video",
            url="https://www.youtube.com/watch?v=abc123xyz",
        )
        data = VideoTranscriptData(
            metadata=meta,
            subtitles=[SubtitleSnippet(start=0.0, duration=1.0, text="Hello")],
            language="ja",
            is_generated=False,
        )

        result = summarizer.summarize(data)
        self.assertIsNotNone(result)
        self.assertIsInstance(result, str)
        self.assertIn("Test Video", result)
        mock_client.models.generate_content.assert_called_once()

    def test_default_model_is_lite(self):
        from core.summarizer import AVAILABLE_MODELS, DEFAULT_MODEL
        self.assertEqual(DEFAULT_MODEL, "gemini-flash-lite-latest")
        self.assertEqual(AVAILABLE_MODELS[0], "gemini-flash-lite-latest")

    def test_quota_exhausted_detection(self):
        from core.summarizer import (
            is_quota_exhausted_error,
            is_transient_error,
        )
        daily_quota_error = Exception(
            "429 RESOURCE_EXHAUSTED. Quota exceeded for metric: "
            "generativelanguage.googleapis.com/generate_content_free_tier_requests, limit: 20, "
            "model: gemini-3.8-flash. Please retry in 10h38m50s. "
            "quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier"
        )
        transient_429_error = Exception("429 RESOURCE_EXHAUSTED: Rate limit exceeded. Please wait a moment.")

        self.assertTrue(is_quota_exhausted_error(daily_quota_error))
        self.assertFalse(is_quota_exhausted_error(transient_429_error))

        # Daily quota error should NOT be treated as transient (should not retry)
        self.assertFalse(is_transient_error(daily_quota_error))
        # Transient 429 should be treated as transient
        self.assertTrue(is_transient_error(transient_429_error))

    @patch("core.summarizer.genai.Client")
    def test_summarize_quota_exhaustion_raises_immediately(self, mock_client_cls):
        from core.summarizer import GeminiQuotaExhaustedException, GeminiSummarizer

        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client
        mock_client.models.generate_content.side_effect = Exception(
            "429 RESOURCE_EXHAUSTED. Quota exceeded for metric: "
            "generativelanguage.googleapis.com/generate_content_free_tier_requests, limit: 20"
        )

        summarizer = GeminiSummarizer(api_key="fake-key")
        meta = VideoMetadata(
            video_id="abc123xyz",
            title="Test Video",
            url="https://www.youtube.com/watch?v=abc123xyz",
        )
        data = VideoTranscriptData(
            metadata=meta,
            subtitles=[SubtitleSnippet(start=0.0, duration=1.0, text="test")],
            language="ja",
            is_generated=False,
        )

        retry_count = 0
        def on_retry(att, wait, err):
            nonlocal retry_count
            retry_count += 1

        with self.assertRaises(GeminiQuotaExhaustedException):
            summarizer.summarize(data, max_retries=3, on_retry=on_retry)

        # Should raise immediately without transient retries
        self.assertEqual(retry_count, 0)
        self.assertEqual(mock_client.models.generate_content.call_count, 1)

    def test_get_audio_mime_type(self):
        from core.summarizer import get_audio_mime_type
        self.assertEqual(get_audio_mime_type("test.webm"), "audio/webm")
        self.assertEqual(get_audio_mime_type("test.m4a"), "audio/mp4")
        self.assertEqual(get_audio_mime_type("test.mp3"), "audio/mp3")
        self.assertEqual(get_audio_mime_type("test.ogg"), "audio/ogg")
        self.assertEqual(get_audio_mime_type("test.unknown"), "audio/webm")


class TestExporter(unittest.TestCase):
    def test_sanitize_filename(self):
        self.assertEqual(sanitize_filename("valid_name"), "valid_name")
        self.assertEqual(sanitize_filename('invalid:name/test"'), "invalid_name_test_")

    def test_generate_filename(self):
        meta = VideoMetadata(
            video_id="dQw4w9WgXcQ",
            title="Never Gonna Give You Up",
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            upload_date="20091025",
        )
        self.assertEqual(generate_filename(meta, prefix_date=True), "20091025_dQw4w9WgXcQ.md")
        self.assertEqual(generate_filename(meta, prefix_date=False), "dQw4w9WgXcQ.md")

    def test_create_zip_archive(self):
        files = {
            "test1.md": "# Test 1 Content",
            "test2.md": "# Test 2 Content",
        }
        zip_bytes = MarkdownExporter.create_zip_archive(files)
        self.assertIsInstance(zip_bytes, bytes)

        # Verify ZIP content
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            self.assertEqual(set(zf.namelist()), {"test1.md", "test2.md"})
            self.assertEqual(zf.read("test1.md").decode("utf-8"), "# Test 1 Content")

    def test_format_duration(self):
        self.assertEqual(format_duration(0), "0秒")
        self.assertEqual(format_duration(45.2), "45秒")
        self.assertEqual(format_duration(59.9), "1分0秒")
        self.assertEqual(format_duration(60), "1分0秒")
        self.assertEqual(format_duration(125), "2分5秒")
        self.assertEqual(format_duration(3600), "1時間0分0秒")
        self.assertEqual(format_duration(3665), "1時間1分5秒")
        self.assertEqual(format_duration(-5), "0秒")

    def test_extract_video_id_from_markdown(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)

            # 1. Quoted video_id in frontmatter (renamed file)
            f1 = tmp / "my_custom_note.md"
            f1.write_text('---\ntitle: "Test"\nvideo_id: "dQw4w9WgXcQ"\n---\n# Body\n', encoding="utf-8")
            self.assertEqual(extract_video_id_from_markdown(f1), "dQw4w9WgXcQ")

            # 2. Unquoted video_id in frontmatter
            f2 = tmp / "another_note.md"
            f2.write_text("---\ntitle: Test\nvideo_id: abcDEF_1234\n---\n# Body\n", encoding="utf-8")
            self.assertEqual(extract_video_id_from_markdown(f2), "abcDEF_1234")

            # 3. No frontmatter, dated filename fallback
            f3 = tmp / "20260115_xyz12345678.md"
            f3.write_text("# No frontmatter\n", encoding="utf-8")
            self.assertEqual(extract_video_id_from_markdown(f3), "xyz12345678")

            # 4. No frontmatter, exact 11-char filename fallback
            f4 = tmp / "AbCdEfGhIjK.md"
            f4.write_text("# Plain\n", encoding="utf-8")
            self.assertEqual(extract_video_id_from_markdown(f4), "AbCdEfGhIjK")

            # 5. Unrelated markdown file should return None
            f5 = tmp / "notes.md"
            f5.write_text("# Random note\n", encoding="utf-8")
            self.assertIsNone(extract_video_id_from_markdown(f5))

    def test_build_video_id_index(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            root_dir = base / "knowledge"
            sub_dir = root_dir / "channel_a"
            target_dir = base / "custom_out"
            sub_dir.mkdir(parents=True)
            target_dir.mkdir(parents=True)

            # File in subfolder (renamed)
            renamed = sub_dir / "custom_name.md"
            renamed.write_text('---\nvideo_id: "vidAAAAAAA1"\n---\n# Sub\n', encoding="utf-8")

            # Duplicate video_id in both root_dir and target_dir -> target_dir must win
            in_root = root_dir / "20260101_vidBBBBBBB2.md"
            in_root.write_text('---\nvideo_id: "vidBBBBBBB2"\n---\n# Root\n', encoding="utf-8")
            in_target = target_dir / "vidBBBBBBB2.md"
            in_target.write_text('---\nvideo_id: "vidBBBBBBB2"\n---\n# Target\n', encoding="utf-8")

            # Unrelated file ignored
            (root_dir / "notes.md").write_text("# ignore me\n", encoding="utf-8")

            exporter = MarkdownExporter(output_dir=target_dir)
            index = exporter.build_video_id_index(search_roots=[target_dir, root_dir])

            self.assertEqual(len(index), 2)
            self.assertEqual(index["vidAAAAAAA1"], renamed.resolve())
            self.assertEqual(index["vidBBBBBBB2"], in_target.resolve())


if __name__ == "__main__":
    unittest.main()
