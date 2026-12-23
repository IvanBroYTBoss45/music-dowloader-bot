from __future__ import annotations

import asyncio
import shutil
import zipfile
from pathlib import Path
from typing import Callable, TYPE_CHECKING

import yt_dlp

from search import YT_CLIENT_PROFILES, add_yt_common_opts, apply_yt_profile

if TYPE_CHECKING:
    from aiogram import Bot

MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024  # Лимит Telegram Bot API (50 MB)


def download_tracks_to_dir(
    targets: list[str],
    music_dir: Path,
    source: str,
    bot: Bot,
    chat_id: int,
    status_msg_id: int,
    loop: asyncio.AbstractEventLoop,
) -> list[Path]:
    """Скачивает треки с YouTube или SoundCloud в MP3 и возвращает список файлов."""
    music_dir.mkdir(parents=True, exist_ok=True)
    is_sc = source == "sc"

    # Базовые настройки скачивания
    base_ydl_opts = {
        "format": "bestaudio[ext=m4a]/bestaudio/best",
        "socket_timeout": 30,
        "outtmpl": str(music_dir / "%(title)s.%(ext)s"),
        "quiet": True,
        "no_warnings": True,
        "http_headers": {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
        },
    }
    if not is_sc:
        base_ydl_opts = add_yt_common_opts(base_ydl_opts)

    # Базовые постпроцессоры (конвертация в MP3)
    postprocessors = [{
        "key": "FFmpegExtractAudio",
        "preferredcodec": "mp3",
        "preferredquality": "320",
    }]

    # ⚠️ МАГИЯ ДЛЯ SOUNDCLOUD (Обложки и Теги)
    if is_sc:
        base_ydl_opts["writethumbnail"] = True  # Скачиваем обложку
        postprocessors.extend([
            {
                "key": "FFmpegMetadata",  # Вшиваем исполнителя и название
                "add_metadata": True,
            },
            {
                "key": "EmbedThumbnail",  # Вшиваем саму картинку в MP3
                "already_have_thumbnail": False,
            }
        ])

    base_ydl_opts["postprocessors"] = postprocessors
    profiles = [None] if is_sc else YT_CLIENT_PROFILES

    for index, target in enumerate(targets, start=1):
        status_text = f"⏳ Скачиваю трек {index} из {len(targets)}..."
        asyncio.run_coroutine_threadsafe(
            bot.edit_message_text(status_text, chat_id=chat_id, message_id=status_msg_id, parse_mode="Markdown"),
            loop,
        )

        if target.startswith("http://") or target.startswith("https://"):
            download_target = target
        elif not is_sc and len(target) == 11 and " " not in target:
            download_target = f"https://www.youtube.com/watch?v={target}"
        else:
            prefix = "scsearch1:" if is_sc else "ytsearch1:"
            download_target = f"{prefix}{target}"

        for profile in profiles:
            ydl_opts = dict(base_ydl_opts) if profile is None else apply_yt_profile(base_ydl_opts, profile)
            profile_name = profile["name"] if profile else "SoundCloud"
            try:
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    ydl.download([download_target])
                break
            except Exception as e:
                print(f"[ОШИБКА | {profile_name}] Скачивание '{target}': {e}")

    # Возвращаем только MP3 файлы (чтобы случайно не запаковать .webp обложки в архив, если они остались)
    return [f for f in sorted(music_dir.iterdir()) if f.is_file() and f.suffix.lower() == '.mp3']


async def execute_download_pipeline(
    chat_id: int,
    user_id: int,
    username: str,
    targets: list[str],
    source: str,
    delivery: str,
    bot: Bot,
    on_success: Callable[[int, str, int], None] | None = None,
):
    """Единый пайплайн скачивания и отправки архивом (.zip) или отдельными файлами."""
    from aiogram.types import FSInputFile

    if not targets:
        await bot.send_message(chat_id, "Нет треков для скачивания!")
        return

    status_msg = await bot.send_message(chat_id, f"Принято! Начинаю обработку {len(targets)} треков...")
    user_dir = Path(f"downloads/user_{user_id}_{status_msg.message_id}")
    music_dir = user_dir / "music"
    loop = asyncio.get_running_loop()

    try:
        downloaded_files = await asyncio.to_thread(
            download_tracks_to_dir, targets, music_dir, source, bot, chat_id, status_msg.message_id, loop
        )

        if not downloaded_files:
            await status_msg.edit_text("Ни одного трека не удалось скачать. Возможно, источник заблокировал запрос.")
            return

        if delivery == "files":
            await status_msg.edit_text(f"🎵 Отправляю треки файлами ({len(downloaded_files)} шт.)...")
            sent_count = 0
            for file in downloaded_files:
                file_size = file.stat().st_size
                if file_size > MAX_FILE_SIZE_BYTES:
                    size_mb = round(file_size / (1024 * 1024), 2)
                    await bot.send_message(
                        chat_id,
                        f"⚠️ Файл `{file.name}` весит {size_mb} МБ и превышает лимит Telegram Bot API (50 МБ) — пропущен.",
                        parse_mode="Markdown",
                    )
                    continue

                await bot.send_document(chat_id, FSInputFile(file, filename=file.name))
                sent_count += 1

            if sent_count > 0:
                if on_success:
                    on_success(user_id, username, sent_count)
                await status_msg.edit_text(f"✅ Готово! Отправлено файлов: {sent_count}.")
            else:
                await status_msg.edit_text("❌ Не удалось отправить ни один файл из-за лимита размера.")
        else:
            zip_path = user_dir / "tracks.zip"
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zip_file:
                for file in downloaded_files:
                    zip_file.write(file, arcname=file.name)

            if not zip_path.exists() or zip_path.stat().st_size <= 22:
                await status_msg.edit_text("Архив получился пустым.")
                return

            zip_size = zip_path.stat().st_size
            if zip_size > MAX_FILE_SIZE_BYTES:
                size_mb = round(zip_size / (1024 * 1024), 2)
                await status_msg.edit_text(
                    f"❌ Итоговый архив весит {size_mb} МБ, что превышает лимит Telegram Bot API (50 МБ).\n"
                    "Попробуйте уменьшить количество треков или выбрать менее длительные аудиозаписи."
                )
                return

            await status_msg.edit_text("🤐 Упаковываю в архив и отправляю...")
            document = FSInputFile(zip_path, filename="music_archive.zip")
            await bot.send_document(chat_id, document)

            if on_success:
                on_success(user_id, username, len(downloaded_files))
            await status_msg.edit_text("✅ Архив отправлен!")

    except Exception as err:
        await bot.send_message(chat_id, f"Ошибка при обработке: {err}")
    finally:
        if user_dir.exists():
            shutil.rmtree(user_dir, ignore_errors=True)
