# 🎵 Music Downloader Bot

A Telegram bot built with **Aiogram 3**, **yt-dlp**, and **FFmpeg** that searches and downloads audio from YouTube directly in Telegram (with individual MP3 files or ZIP archive delivery).

> **Note:** Downloading from **SoundCloud is currently unavailable**. The project is under active rework after SoundCloud strengthened its protection (including DRM-encrypted streams).

## Features

- 🔍 Search tracks on YouTube (by text list, one per line, or `.txt` file upload)
- 🎯 Interactive manual track selection or ⚡ automatic mode
- 🔄 YouTube client profile fallback (`Windows Firefox`, `macOS Safari`, `Windows Chrome`, `macOS Firefox`, and `yt-dlp default`) with proper `http_headers`
- 🍪 YouTube authentication via `cookies.txt` (`YT_COOKIES_FILE`)
- 🦕 JS challenge solving via **Deno** runtime (`yt-dlp` EJS solver)
- 🎧 Automatic MP3 conversion (320 kbps) using FFmpeg (`static_ffmpeg`)
- 📦 Delivery as individual files or a `.zip` archive
- 🗂 SQLite database for users and download statistics
- 👤 Admin panel with bot statistics (`/admin`) and FFmpeg health check (`/check`)
- 🧹 Automatic cleanup of temporary download folders
- 📏 File size validation before sending (Telegram Bot API 50 MB limit)
- 🎼 Up to **7 tracks** per request

## Technologies

- Python 3.11+
- Aiogram 3
- `yt-dlp[default]`
- Deno (JavaScript runtime for YouTube extraction)
- FFmpeg (via `static-ffmpeg`)
- SQLite
- Docker
- `asyncio`

## Installation

Clone the repository:

```bash
git clone https://github.com/IvanBroYTBoss45/music-dowloader-bot.git
cd music-dowloader-bot
```

Install Python dependencies:

```bash
pip install -r requirements.txt
```

Install **Deno** (required by `yt-dlp` to solve YouTube JavaScript challenges):

- Follow the official instructions at https://deno.com/
- Local runs automatically check `~/.deno/bin` if Deno is not yet in `PATH`.
- When deploying with Docker, Deno is installed automatically inside the image.

## Configuration

Set the required environment variable for your Telegram bot token:

```bash
BOT_TOKEN=your_telegram_bot_token
```

*(Avoid committing your bot token to the repository — use environment variables instead.)*

### YouTube Cookies

YouTube blocks anonymous requests from many IPs with `Sign in to confirm you're not a bot`. Provide a Netscape-format `cookies.txt` file:

- Place `cookies.txt` in the project root, **or**
- Set the `YT_COOKIES_FILE` environment variable to its path:

```bash
YT_COOKIES_FILE=/path/to/cookies.txt
```

> Using a separate/secondary Google account is recommended when exporting cookies.

### Admin Panel

To access `/admin`, add your Telegram user ID to `ADMIN_IDS` in `test.py`.

## Running

### Locally

```bash
python test.py
```

### With Docker

Build the image:

```bash
docker build -t music-downloader-bot .
```

Run the container (passing your token and mounting `cookies.txt`):

```bash
docker run -d --name music-bot \
  -e BOT_TOKEN=your_telegram_bot_token \
  -e YT_COOKIES_FILE=/app/cookies.txt \
  -v /path/to/cookies.txt:/app/cookies.txt \
  music-downloader-bot
```

## Bot Commands

- `/start` — welcome message and usage instructions
- `/admin` — user and downloaded track statistics (admins only)
- `/check` — verify that FFmpeg is available and working

## How It Works

1. The user sends a list of track names (one per line) or uploads a `.txt` file (up to 7 tracks).
2. The bot asks which source to use (**YouTube**; SoundCloud is currently unavailable).
3. The user chooses a mode:
   - **Manual** — pick a specific match from search results for each track.
   - **Auto** — download the top match automatically.
4. The user chooses delivery format: **individual MP3 files** or a **ZIP archive**.
5. Audio is downloaded via `yt-dlp` (cycling through fallback client profiles if needed) and converted to 320 kbps MP3 via FFmpeg.
6. Size limits (50 MB) are checked, files are sent to Telegram, and statistics are saved to SQLite.
7. Temporary download directories are deleted automatically.

## Limitations & Current Status

- **SoundCloud:** currently unavailable while the project is being reworked after SoundCloud strengthened its protection (DRM).
- **Track limit:** maximum of 7 tracks per request.
- **File size limit:** 50 MB per file / archive (Telegram Bot API limit).
- **YouTube requirements:** requires valid `cookies.txt` and a JS runtime (Deno) for reliable downloads.
- **Internet connection:** required for search, downloads, and `static_ffmpeg` binary setup.

## Project Structure

```text
.
├── test.py           # Bot entry point, config, SQLite DB, FSM & Telegram handlers
├── search.py         # Search logic, YouTube client profiles, cookies & Deno options
├── downloader.py     # Track downloading, MP3 conversion, ZIP packing & sending
├── Dockerfile        # Container setup with Python 3.11 + Deno
├── requirements.txt  # Python dependencies
├── cookies.txt       # YouTube cookies (provide your own; do not publish)
├── README.md         # Project documentation
└── bot_database.db   # SQLite database (created automatically on first launch)
```

## License

This project is provided for educational purposes.
