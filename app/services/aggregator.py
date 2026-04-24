from __future__ import annotations

from dataclasses import dataclass
import re
import subprocess
import urllib.request


USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) "
    "Gecko/20100101 Firefox/115.0"
)

WEIBO_STATUS_RE = re.compile(
    r"https?://(?:www\.)?weibo\.com/(\d+)/([A-Za-z0-9]+)",
    re.IGNORECASE,
)
WEIBO_FALLBACK_RE = re.compile(
    r"https?://(?:www\.)?(?:weibo\.com|weibo\.cn)/[\w./%-]+",
    re.IGNORECASE,
)


@dataclass(slots=True)
class AggregatorPage:
    page_url: str
    title: str
    weibo_urls: list[str]


def _decode_html(raw: bytes) -> str:
    for enc in ("utf-8", "gb18030", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def fetch_html(url: str, timeout: int = 30) -> str:
    """Use curl first because some aggregator sites block basic clients."""
    try:
        result = subprocess.run(
            [
                "curl",
                "-sL",
                "-A",
                USER_AGENT,
                "--connect-timeout",
                str(min(30, timeout)),
                "-m",
                str(timeout + 20),
                url,
            ],
            capture_output=True,
            timeout=timeout + 35,
            check=False,
        )
        if result.returncode == 0 and result.stdout:
            return _decode_html(result.stdout)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": (
                "text/html,application/xhtml+xml,application/xml;q=0.9,"
                "*/*;q=0.8"
            ),
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = response.read()
        content_charset = response.headers.get_content_charset()
        if content_charset:
            try:
                return payload.decode(content_charset)
            except (UnicodeDecodeError, LookupError):
                pass
        return _decode_html(payload)


def _clean_title(raw: str) -> str:
    text = re.sub(r"\s+", " ", raw.strip())
    for sep in (" - 直播吧", " - 新浪", " _ ", " | "):
        if sep in text:
            text = text.split(sep)[0].strip()
    return text or "untitled"


def extract_title(html: str) -> str:
    matched = re.search(
        r"<meta[^>]+property=[\"']og:title[\"'][^>]+content=[\"']([^\"']+)[\"']",
        html,
        re.IGNORECASE,
    )
    if matched:
        return _clean_title(matched.group(1))

    matched = re.search(r"<title[^>]*>([^<]+)</title>", html, re.IGNORECASE)
    if matched:
        return _clean_title(matched.group(1))
    return "untitled"


def extract_weibo_urls(html: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()

    for matched in WEIBO_STATUS_RE.finditer(html):
        uid, status_id = matched.group(1), matched.group(2)
        url = f"https://weibo.com/{uid}/{status_id}"
        if url not in seen:
            seen.add(url)
            found.append(url)

    if found:
        return found

    for matched in WEIBO_FALLBACK_RE.finditer(html):
        url = matched.group(0).rstrip(").,;\"'").split("?")[0]
        if "weibo.com" not in url:
            continue
        if url not in seen:
            seen.add(url)
            found.append(url)
    return found


def parse_aggregator_page(url: str, timeout: int = 30) -> AggregatorPage:
    html = fetch_html(url, timeout=timeout)
    return AggregatorPage(
        page_url=url,
        title=extract_title(html),
        weibo_urls=extract_weibo_urls(html),
    )
