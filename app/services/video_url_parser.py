# app/services/video_url_parser.py
"""Парсинг URL видео: определение платформы и извлечение ID."""

import re
from typing import Optional, Tuple
from urllib.parse import urlparse

_YT_HOSTS = {"youtube.com", "youtu.be", "m.youtube.com", "music.youtube.com"}
_VK_HOSTS = {
    "vk.com", "vk.ru", "m.vk.com", "m.vk.ru", "video.vk.com",
    "vkvideo.ru", "www.vkvideo.ru", "vkvideo.com", "www.vkvideo.com",
}
_RUTUBE_HOSTS = {"rutube.ru", "m.rutube.ru"}


def _host(url: str) -> str:
    """Возвращает lowercase hostname без префикса ``www.``."""
    host = (urlparse(url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def extract_youtube_id(url: str) -> Optional[str]:
    """Извлекает ID видео YouTube из URL.

    Args:
        url: Ссылка на видео.

    Returns:
        Optional[str]: ID видео или ``None``, если URL не подходит.
    """
    if _host(url) not in _YT_HOSTS:
        return None
    patterns = (
        r"(?:youtu\.be/)([A-Za-z0-9_-]{11})",
        r"[?&]v=([A-Za-z0-9_-]{11})",
        r"(?:embed|v|e)/([A-Za-z0-9_-]{11})",
    )
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    return None


def extract_vk_id(url: str) -> Optional[str]:
    """Извлекает ID видео VK из URL.

    Args:
        url: Ссылка на видео.

    Returns:
        Optional[str]: ID в формате ``oid_id[_hash]`` или ``None``.
    """
    if _host(url) not in _VK_HOSTS:
        return None

    match = re.search(r"video(-?\d+)_(\d+)(?:_([a-f0-9]+))?", url)
    if match:
        oid, vid, hash_part = match.group(1), match.group(2), match.group(3)
        return f"{oid}_{vid}_{hash_part}" if hash_part else f"{oid}_{vid}"

    oid_match = re.search(r"[?&]oid=(-?\d+)", url)
    id_match = re.search(r"[?&]id=(\d+)", url)
    if oid_match and id_match:
        hash_match = re.search(r"[?&]hash=([a-f0-9]+)", url)
        base = f"{oid_match.group(1)}_{id_match.group(1)}"
        return f"{base}_{hash_match.group(1)}" if hash_match else base

    return None


def extract_rutube_id(url: str) -> Optional[str]:
    """Извлекает ID видео Rutube из URL.

    Args:
        url: Ссылка на видео.

    Returns:
        Optional[str]: ID видео или ``None``.
    """
    if _host(url) not in _RUTUBE_HOSTS:
        return None
    match = re.search(r"([a-f0-9]{32})", url)
    return match.group(1) if match else None


def parse_video_url(url: str) -> Tuple[Optional[str], Optional[str]]:
    """Определяет платформу и ID видео по ссылке.

    Args:
        url: Ссылка на видео.

    Returns:
        Tuple[Optional[str], Optional[str]]: ``(video_id, platform)``
        или ``(None, None)``, если ссылка не распознана.
    """
    for extractor, platform in (
        (extract_vk_id, "vk"),
        (extract_rutube_id, "rutube"),
        (extract_youtube_id, "youtube"),
    ):
        video_id = extractor(url)
        if video_id:
            return video_id, platform
    return None, None