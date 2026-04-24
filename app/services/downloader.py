from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import shlex
import subprocess
from typing import Callable

from app.config import Settings


INVALID_PATH_CHARS = re.compile(r'[\/\\:*?"<>|]+')
WHITESPACE_RE = re.compile(r"\s+")


@dataclass(slots=True)
class DownloadSummary:
    total: int
    success: int
    failed_urls: list[str]


def sanitize_title(title: str, max_len: int = 120) -> str:
    cleaned = INVALID_PATH_CHARS.sub("_", title.strip())
    cleaned = WHITESPACE_RE.sub(" ", cleaned).strip()
    if not cleaned:
        return "untitled"
    return cleaned[:max_len]


def _build_http_args(settings: Settings) -> list[str]:
    args = [
        "--add-header",
        f"User-Agent:{settings.ytdlp_weibo_ua}",
        "--add-header",
        "Referer:https://weibo.com/",
    ]
    cookie_file = settings.weibo_cookie_file
    if cookie_file.is_file():
        cookie = cookie_file.read_text(encoding="utf-8").strip()
        if cookie:
            args.extend(["--add-header", f"Cookie:{cookie}"])
    return args


def _trim_output(text: str, max_chars: int = 2400) -> str:
    if len(text) <= max_chars:
        return text
    return text[-max_chars:]


def download_weibo_urls(
    urls: list[str],
    destination: Path,
    settings: Settings,
    log: Callable[[str], None],
) -> DownloadSummary:
    if not urls:
        return DownloadSummary(total=0, success=0, failed_urls=[])

    destination.mkdir(parents=True, exist_ok=True)
    ytdlp_extra_args = shlex.split(settings.ytdlp_extra) if settings.ytdlp_extra else []
    http_args = _build_http_args(settings)

    success = 0
    failed_urls: list[str] = []

    for index, url in enumerate(urls, start=1):
        subdir = destination / f"part{index:02d}"
        subdir.mkdir(parents=True, exist_ok=True)

        command = [
            "yt-dlp",
            "-S",
            "res:1080",
            "--merge-output-format",
            "mp4",
            "-o",
            str(subdir / "%(title)s [%(id)s].%(ext)s"),
            *http_args,
            *ytdlp_extra_args,
            url,
        ]
        log(f"[{index}/{len(urls)}] downloading: {url}")
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=False,
            )
        except FileNotFoundError as exc:
            raise RuntimeError("yt-dlp is not installed in container") from exc

        combined_output = f"{result.stdout}\n{result.stderr}".strip()
        if combined_output:
            log(_trim_output(combined_output))

        if result.returncode == 0:
            success += 1
        else:
            failed_urls.append(url)
            log(f"yt-dlp failed: {url}")

    return DownloadSummary(total=len(urls), success=success, failed_urls=failed_urls)
