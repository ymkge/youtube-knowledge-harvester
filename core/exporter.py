"""Markdown file persistence and ZIP export module."""

from __future__ import annotations

import io
import logging
import os
import re
import zipfile
from pathlib import Path
from typing import Dict, List, Optional
from core.extractor import VideoMetadata

logger = logging.getLogger(__name__)


def sanitize_filename(name: str) -> str:
    """Sanitize string to be safe for filenames across operating systems."""
    # Replace dangerous characters with underscore
    cleaned = re.sub(r'[\\/*?:"<>|]', "_", name)
    # Strip leading/trailing spaces and dots
    return cleaned.strip(". ")


def generate_filename(metadata: VideoMetadata, prefix_date: bool = True) -> str:
    """Generate Markdown filename for a video.

    Format: {upload_date}_{video_id}.md or {video_id}.md
    """
    safe_video_id = sanitize_filename(metadata.video_id)
    if prefix_date and metadata.upload_date:
        safe_date = sanitize_filename(metadata.upload_date)
        return f"{safe_date}_{safe_video_id}.md"
    return f"{safe_video_id}.md"


def extract_video_id_from_markdown(file_path: Path) -> Optional[str]:
    """Extract video_id from a Markdown file's YAML frontmatter (or strict filename fallback)."""
    try:
        with file_path.open("r", encoding="utf-8", errors="ignore") as f:
            head = f.read(4096)
    except Exception:
        return None

    stripped = head.lstrip("\ufeff")
    if stripped.startswith("---"):
        end_idx = stripped.find("\n---", 3)
        if end_idx != -1:
            frontmatter = stripped[3:end_idx]
            match = re.search(
                r"""^video_id:\s*["']?([^"'\r\n]+?)["']?\s*$""",
                frontmatter,
                re.MULTILINE,
            )
            if match:
                vid = match.group(1).strip()
                if vid:
                    return vid

    # Strict filename fallback: YYYYMMDD_{video_id}.md or exact 11-char YouTube ID
    stem = file_path.stem
    dated_match = re.fullmatch(r"\d{8}_([A-Za-z0-9_-]{6,20})", stem)
    if dated_match:
        return dated_match.group(1)
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", stem):
        return stem
    return None


def format_duration(seconds: float) -> str:
    """Format duration in seconds to a human-readable Japanese string.

    Examples:
        45.0 -> '45秒'
        125.0 -> '2分5秒'
        3665.0 -> '1時間1分5秒'
    """
    total_sec = max(0, int(round(seconds)))
    if total_sec < 60:
        return f"{total_sec}秒"

    hours = total_sec // 3600
    rem = total_sec % 3600
    minutes = rem // 60
    sec = rem % 60

    if hours > 0:
        return f"{hours}時間{minutes}分{sec}秒"
    return f"{minutes}分{sec}秒"


class MarkdownExporter:
    """Handles saving markdown files and building zip archives."""

    def __init__(self, output_dir: str | Path = "./output/knowledge"):
        """Initialize exporter with target directory.

        Args:
            output_dir: Directory where markdown files will be saved.
        """
        self.output_dir = Path(output_dir).resolve()
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def save_markdown(self, filename: str, content: str) -> Path:
        """Save a single markdown content to the output directory.

        Args:
            filename: Target file name (e.g. '20240101_xxxx.md').
            content: Markdown content string.

        Returns:
            Path of the saved file.
        """
        file_path = self.output_dir / filename
        file_path.write_text(content, encoding="utf-8")
        logger.info(f"Saved knowledge markdown to {file_path}")
        return file_path

    def build_video_id_index(
        self, search_roots: Optional[List[str | Path]] = None
    ) -> Dict[str, Path]:
        """Scan markdown files recursively and build a {video_id: Path} index.

        Files located under self.output_dir take precedence over other roots.
        """
        roots = search_roots if search_roots is not None else [self.output_dir]
        index: Dict[str, Path] = {}
        seen_files: set[Path] = set()

        def scan_dir(root_path: Path, prefer: bool = False) -> None:
            if not root_path.exists() or not root_path.is_dir():
                return
            for md_path in sorted(root_path.rglob("*.md")):
                if not md_path.is_file():
                    continue
                resolved = md_path.resolve()
                if resolved in seen_files and not prefer:
                    continue
                seen_files.add(resolved)
                vid = extract_video_id_from_markdown(resolved)
                if not vid:
                    continue
                if prefer or vid not in index:
                    index[vid] = resolved

        # Scan non-target roots first, then self.output_dir with higher priority
        for root in roots:
            root_path = Path(root).resolve()
            if root_path == self.output_dir:
                continue
            scan_dir(root_path, prefer=False)

        scan_dir(self.output_dir, prefer=True)
        return index

    @staticmethod
    def create_zip_archive(files: Dict[str, str]) -> bytes:
        """Create an in-memory ZIP archive from a dictionary of filename -> content.

        Args:
            files: Dictionary mapping filename to markdown text.

        Returns:
            ZIP file contents as bytes.
        """
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for filename, content in files.items():
                zf.writestr(filename, content.encode("utf-8"))
        buf.seek(0)
        return buf.getvalue()

    def create_zip_from_dir(self, pattern: str = "*.md") -> bytes:
        """Create an in-memory ZIP archive from all matching files in output_dir.

        Args:
            pattern: Glob pattern for matching files.

        Returns:
            ZIP file contents as bytes.
        """
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for file_path in self.output_dir.glob(pattern):
                if file_path.is_file():
                    zf.write(file_path, arcname=file_path.name)
        buf.seek(0)
        return buf.getvalue()
