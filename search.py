import os
from pathlib import Path

import yt_dlp

# Путь к cookies.txt для YouTube (можно переопределить через переменную окружения YT_COOKIES_FILE)
COOKIES_FILE = Path(os.getenv("YT_COOKIES_FILE", Path(__file__).resolve().parent / "cookies.txt"))

# Профили клиентов YouTube.
# yt-dlp default идёт первым, т.к. отдаёт все аудиоформаты (включая чистый audio-only 251).
# У yt-dlp нет отдельных player_client с именами "windows", "macos" или "firefox",
# поэтому резервные профили эмулируем через валидные клиенты yt-dlp + User-Agent в http_headers.
YT_CLIENT_PROFILES = [
    {
        "name": "yt-dlp default",
        "player_client": None,
        "http_headers": None,
    },
    {
        "name": "Windows Firefox",
        "player_client": ["web"],
        "http_headers": {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
            "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
        },
    },
    {
        "name": "macOS Safari",
        "player_client": ["web_safari"],
        "http_headers": {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_7_1) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15",
            "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
        },
    },
    {
        "name": "Windows Chrome",
        "player_client": ["web"],
        "http_headers": {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
        },
    },
    {
        "name": "macOS Firefox",
        "player_client": ["web"],
        "http_headers": {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14.7; rv:133.0) Gecko/20100101 Firefox/133.0",
            "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
        },
    },
]


def add_yt_common_opts(base_ydl_opts: dict) -> dict:
    """Добавляет общие параметры YouTube: Deno JS runtime, ejs:github и cookies.txt."""
    opts = dict(base_ydl_opts)
    opts["js_runtimes"] = {"deno": {"path": None}}
    opts["remote_components"] = ["ejs:github"]
    if COOKIES_FILE.is_file():
        opts["cookiefile"] = str(COOKIES_FILE)
    return opts


def apply_yt_profile(ydl_opts: dict, profile: dict) -> dict:
    """Возвращает копию настроек yt-dlp с применённым YouTube-профилем."""
    opts = dict(ydl_opts)
    if profile["player_client"]:
        opts["extractor_args"] = {
            "youtube": {
                "player_client": profile["player_client"],
            }
        }
    else:
        opts.pop("extractor_args", None)

    if profile["http_headers"]:
        opts["http_headers"] = dict(profile["http_headers"])
    else:
        opts.pop("http_headers", None)
    return opts


def search_candidates(query: str, source: str = "yt", limit: int = 5) -> list[dict]:
    """Ищет варианты треков на YouTube ('yt') или SoundCloud ('sc')."""
    is_sc = source == "sc"
    prefix = f"scsearch{limit}:" if is_sc else f"ytsearch{limit}:"

    base_ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "socket_timeout": 15,
    }
    if not is_sc:
        base_ydl_opts = add_yt_common_opts(base_ydl_opts)

    profiles = [None] if is_sc else YT_CLIENT_PROFILES
    candidates = []

    for profile in profiles:
        ydl_opts = dict(base_ydl_opts) if profile is None else apply_yt_profile(base_ydl_opts, profile)
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            try:
                res = ydl.extract_info(f"{prefix}{query}", download=False)
                if res and "entries" in res:
                    for entry in res["entries"]:
                        if not entry:
                            continue
                        duration_sec = entry.get("duration")
                        if duration_sec:
                            mins = int(duration_sec // 60)
                            secs = int(duration_sec % 60)
                            dur_str = f"{mins}:{secs:02d}"
                        else:
                            dur_str = "N/A"

                        target = entry.get("url") or entry.get("webpage_url") or entry.get("id")
                        if not target:
                            continue

                        title = entry.get("title", "Без названия")
                        uploader = entry.get("uploader")
                        label = f"{uploader} - {title}" if is_sc and uploader else title

                        candidates.append({
                            "target": str(target),
                            "title": label,
                            "duration": dur_str,
                        })
                if candidates:
                    return candidates
            except Exception as e:
                profile_name = profile["name"] if profile else "SoundCloud"
                print(f"[ОШИБКА ПОИСКА {source} | {profile_name}] {query}: {e}")
    return candidates
