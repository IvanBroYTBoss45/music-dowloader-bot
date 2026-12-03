🎵 Music Downloader Bot

A Telegram bot built with Aiogram 3 that allows users to search and download music from YouTube and SoundCloud directly in Telegram.

Features

* 🔍 Search tracks by name
* 🎵 Download audio from YouTube
* ☁️ Download audio from SoundCloud
* 📦 Send downloaded tracks individually or as a ZIP archive
* 🎧 Automatic MP3 conversion using FFmpeg
* 🗂 SQLite database for user and statistics storage
* 👤 Administrator panel with bot statistics
* ⚡ Asynchronous architecture based on Aiogram 3
* 🧹 Automatic cleanup of temporary files
* 📏 File size validation before sending
* 🎼 Support for downloading multiple tracks in a single request (up to 7)

Technologies

* Python 3
* Aiogram 3
* yt-dlp
* FFmpeg (via static_ffmpeg)
* SQLite
* asyncio

Installation

Clone the repository:

git clone https://github.com/IvanBroYTBoss45/music-dowloader-bot.git
cd music-dowloader-bot

Install dependencies:

pip install -r requirements.txt

Configuration

Create an environment variable:

BOT_TOKEN=your_telegram_bot_token

Or configure the bot token in the source code for development purposes.

If you want to use the administrator panel, add your Telegram user ID to the administrator list inside the source code.

Running

python test.py

How It Works

1. The user sends the name of a song.
2. The bot searches YouTube and SoundCloud.
3. Matching tracks are displayed.
4. The user selects one or more tracks.
5. Audio is downloaded and converted to MP3.
6. Files are sent either individually or as a ZIP archive.
7. Temporary files are removed automatically after sending.

Limitations

* Maximum of 7 tracks per request.
* Telegram file size restrictions apply.
* Internet connection is required.
* FFmpeg is downloaded and configured automatically via static_ffmpeg.

Project Structure

.
├── test.py              # Main bot source
├── requirements.txt     # Python dependencies
├── README.md
└── bot_database.db      # Created automatically on first launch

Notes

* User information and statistics are stored locally in SQLite.
* The bot uses asynchronous operations for better performance.
* Temporary download folders are deleted automatically after each request.

License

This project is provided for educational purposes.