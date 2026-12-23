import os
import shutil
from pathlib import Path

import yt_dlp

BASE_DIR = Path(__file__).resolve().parent


def _resolve_data_dir() -> Path:
    env_dir = os.getenv("DATA_DIR")
    if env_dir:
        return Path(env_dir)
    # На Bothost постоянное хранилище всегда в /app/data, даже если DATA_DIR не задан в env
    bothost_data = Path("/app/data")
    if bothost_data.is_dir():
        return bothost_data
    return BASE_DIR


DATA_DIR = _resolve_data_dir()

# Путь по умолчанию (сохраняем совместимость, если где-то обращаются к search.COOKIES_FILE)
COOKIES_FILE = Path(os.getenv("YT_COOKIES_FILE", str(DATA_DIR / "cookies.txt")))


def get_cookies_file() -> Path | None:
    """Ищет cookies.txt: YT_COOKIES_FILE -> DATA_DIR/cookies.txt -> BASE_DIR/cookies.txt."""
    candidates = []
    env_cookies = os.getenv("YT_COOKIES_FILE")
    if env_cookies:
        candidates.append(Path(env_cookies))
    candidates.extend([
        COOKIES_FILE,
        DATA_DIR / "cookies.txt",
        BASE_DIR / "cookies.txt",
    ])
    for path in candidates:
        if path.is_file():
            return path
    return None


def find_deno_path() -> str | None:
    """Ищет бинарник Deno: DATA_DIR/bin -> PATH -> ~/.deno/bin."""
    exe_name = "deno.exe" if os.name == "nt" else "deno"
    candidates = [
        DATA_DIR / "bin" / exe_name,
        Path("/app/data/bin") / exe_name,
        Path.home() / ".deno" / "bin" / exe_name,
    ]
    for path in candidates:
        if path.is_file():
            return str(path)
    return shutil.which("deno")


def log_yt_env_status() -> None:
    """Печатает в лог, какие пути DATA_DIR, cookies.txt и Deno реально подхватились."""
    cookies = get_cookies_file()
    deno = find_deno_path()
    print(f"[YT ENV] DATA_DIR: {DATA_DIR}")
    if cookies:
        print(f"[YT ENV] cookies.txt: {cookies} ({cookies.stat().st_size} bytes)")
    else:
        print("[YT ENV] cookies.txt: НЕ НАЙДЕН (YouTube может требовать вход)")
    print(f"[YT ENV] deno: {deno or 'НЕ НАЙДЕН'}")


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
    deno_path = find_deno_path()
    opts["js_runtimes"] = {"deno": {"path": deno_path}}
    opts["remote_components"] = ["ejs:github"]
    cookies = get_cookies_file()
    if cookies:
        opts["cookiefile"] = str(cookies)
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
