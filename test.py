import os
import time
import shutil
import asyncio
import zipfile
import subprocess
import sqlite3
from pathlib import Path

import static_ffmpeg
# Прописываем путь к ffmpeg в систему автоматически
static_ffmpeg.add_paths()

from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, FSInputFile, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.client.session.aiohttp import AiohttpSession
import yt_dlp

BOT_TOKEN = os.getenv("BOT_TOKEN", "8815241508:AAHt-iNsD7I6rfnx154jBceq2uKGM65zw2U")
COOKIES_PATH = Path(os.getenv("YTDL_COOKIES_FILE", "cookies.txt"))

YT_CLIENT_PROFILES: list[list[str]] = [
    ["mweb", "web_embedded"],
    ["tv_embedded", "web"],
    ["web_safari", "mweb"],
]

YT_FORMAT_CANDIDATES: list[str] = [
    "bestaudio/best",
    "ba*/b",
]

# ⚠️ СПИСОК USER ID ВСЕХ АДМИНОВ (добавляй сюда айдишники через запятую)
ADMIN_IDS = [7381026134, 8536141131]

MAX_TRACKS_LIMIT = 7
MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024  # Лимит Telegram Bot API (50 MB)

storage = MemoryStorage()
dp = Dispatcher(storage=storage)
DB_PATH = "bot_database.db"


class DownloadState(StatesGroup):
    waiting_for_source = State()
    waiting_for_mode_choice = State()
    selecting_tracks = State()
    waiting_for_delivery_mode = State()


# ==================== РАБОТА С БАЗОЙ ДАННЫХ ====================
def init_db():
    """Создает таблицы, если их еще нет"""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS stats (
                key TEXT PRIMARY KEY,
                value INTEGER
            )
        """)
        cursor.execute("INSERT OR IGNORE INTO stats (key, value) VALUES ('total_tracks', 0)")
        conn.commit()


def log_user_and_tracks(user_id: int, username: str, tracks_count: int):
    """Записывает юзера в БД и увеличивает счетчик скачанных треков"""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute("INSERT OR IGNORE INTO users (user_id, username) VALUES (?, ?)", (user_id, username or ""))
        cursor.execute("UPDATE stats SET value = value + ? WHERE key = 'total_tracks'", (tracks_count,))
        conn.commit()


def get_stats():
    """Возвращает количество юзеров и скачанных треков"""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM users")
        total_users = cursor.fetchone()[0]

        cursor.execute("SELECT value FROM stats WHERE key = 'total_tracks'")
        total_tracks = cursor.fetchone()[0]
        return total_users, total_tracks
# ==============================================================


def apply_yt_cookies_if_present(ydl_opts: dict, is_sc: bool):
    """Подключает cookies.txt для YouTube, если файл существует."""
    if not is_sc and COOKIES_PATH.is_file():
        ydl_opts["cookiefile"] = str(COOKIES_PATH)


def build_base_ydl_opts(
    is_sc: bool,
    music_dir: Path | None = None,
    clients: list[str] | None = None,
    fmt: str = "bestaudio/best",
) -> dict:
    """Собирает базовый конфиг yt-dlp под источник, клиент и формат."""
    opts: dict = {
        "format": fmt,
        "socket_timeout": 30,
        "retries": 2,
        "fragment_retries": 2,
        "restrictfilenames": False,
        "windowsfilenames": True,
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
    }

    if music_dir is not None:
        opts["outtmpl"] = str(music_dir / "%(title).120B.%(ext)s")

    if not is_sc and clients:
        opts["extractor_args"] = {
            "youtube": {
                "player_client": clients,
            }
        }

    apply_yt_cookies_if_present(opts, is_sc)

    postprocessors: list[dict] = [{
        "key": "FFmpegExtractAudio",
        "preferredcodec": "mp3",
        "preferredquality": "320",
    }]

    if is_sc:
        opts["writethumbnail"] = True
        postprocessors.extend([
            {
                "key": "FFmpegThumbnailsConvertor",
                "format": "jpg",
            },
            {
                "key": "FFmpegMetadata",
                "add_metadata": True,
            },
            {
                "key": "EmbedThumbnail",
                "already_have_thumbnail": False,
            },
        ])

    opts["postprocessors"] = postprocessors
    return opts


def search_candidates(query: str, source: str = "yt", limit: int = 5) -> list[dict]:
    """Ищет варианты треков на YouTube ('yt') или SoundCloud ('sc') с перебором клиентов."""
    is_sc = source == "sc"
    prefix = f"scsearch{limit}:" if is_sc else f"ytsearch{limit}:"
    client_batches = [None] if is_sc else YT_CLIENT_PROFILES

    for clients in client_batches:
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": "in_playlist",
            "socket_timeout": 15,
        }
        if not is_sc and clients:
            ydl_opts["extractor_args"] = {
                "youtube": {
                    "player_client": clients,
                }
            }
        apply_yt_cookies_if_present(ydl_opts, is_sc)

        candidates = []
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

                        if is_sc:
                            target = entry.get("webpage_url") or entry.get("url") or entry.get("id")
                        else:
                            vid_id = entry.get("id")
                            if vid_id and len(str(vid_id)) == 11:
                                target = f"https://www.youtube.com/watch?v={vid_id}"
                            else:
                                target = entry.get("webpage_url") or entry.get("url") or vid_id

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
                print(f"[ОШИБКА ПОИСКА {source} {clients}] {query}: {e}")

    return []


def _cleanup_partial_files(music_dir: Path, before_files: set[Path]):
    """Удаляет недокачанные/временные файлы неудачной попытки, чтобы не мешали следующему клиенту."""
    for p in music_dir.iterdir():
        if p.is_file() and p not in before_files and p.suffix.lower() != ".mp3":
            try:
                p.unlink(missing_ok=True)
            except Exception:
                pass


def download_tracks_to_dir(
    targets: list[str],
    music_dir: Path,
    source: str,
    bot: Bot,
    chat_id: int,
    status_msg_id: int,
    loop: asyncio.AbstractEventLoop,
) -> tuple[list[Path], list[str]]:
    """Скачивает треки с YouTube или SoundCloud в MP3 (с перебором клиентов и форматов для YT)."""
    music_dir.mkdir(parents=True, exist_ok=True)
    is_sc = source == "sc"
    errors: list[str] = []
    client_batches = [None] if is_sc else YT_CLIENT_PROFILES
    format_batches = ["bestaudio/best"] if is_sc else YT_FORMAT_CANDIDATES

    for index, target in enumerate(targets, start=1):
        status_text = f"⏳ Скачиваю трек {index} из {len(targets)}..."
        asyncio.run_coroutine_threadsafe(
            bot.edit_message_text(status_text, chat_id=chat_id, message_id=status_msg_id),
            loop,
        )

        if target.startswith("http://") or target.startswith("https://"):
            download_target = target
        elif not is_sc and len(target) == 11 and " " not in target:
            download_target = f"https://www.youtube.com/watch?v={target}"
        else:
            prefix = "scsearch1:" if is_sc else "ytsearch1:"
            download_target = f"{prefix}{target}"

        downloaded_this_track = False
        last_err = ""

        for clients in client_batches:
            for fmt in format_batches:
                before_mp3 = {f for f in music_dir.iterdir() if f.is_file() and f.suffix.lower() == ".mp3"}
                before_all = {f for f in music_dir.iterdir() if f.is_file()}
                ydl_opts = build_base_ydl_opts(is_sc=is_sc, music_dir=music_dir, clients=clients, fmt=fmt)

                try:
                    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                        ydl.download([download_target])

                    after_mp3 = {f for f in music_dir.iterdir() if f.is_file() and f.suffix.lower() == ".mp3"}
                    if len(after_mp3) > len(before_mp3):
                        downloaded_this_track = True
                        break

                    _cleanup_partial_files(music_dir, before_all)
                    last_err = "Поток не вернулся для выбранного клиента/формата"
                except Exception as e:
                    _cleanup_partial_files(music_dir, before_all)
                    last_err = str(e).splitlines()[0]
                    print(f"[ОШИБКА] Скачивание '{target}' ({clients}, {fmt}): {e}")

            if downloaded_this_track:
                break

        if not downloaded_this_track and last_err:
            errors.append(f"{target}: {last_err}")

        if index < len(targets):
            time.sleep(1.5)

    files = [f for f in sorted(music_dir.iterdir()) if f.is_file() and f.suffix.lower() == ".mp3"]
    return files, errors


async def execute_download_pipeline(
    chat_id: int,
    user_id: int,
    username: str,
    targets: list[str],
    source: str,
    delivery: str,
    bot: Bot,
):
    """Единый пайплайн скачивания и отправки архивом (.zip) или отдельными файлами."""
    if not targets:
        await bot.send_message(chat_id, "Нет треков для скачивания!")
        return

    status_msg = await bot.send_message(chat_id, f"Принято! Начинаю обработку {len(targets)} треков...")
    user_dir = Path(f"downloads/user_{user_id}_{status_msg.message_id}")
    music_dir = user_dir / "music"
    loop = asyncio.get_running_loop()

    try:
        downloaded_files, errors = await asyncio.to_thread(
            download_tracks_to_dir, targets, music_dir, source, bot, chat_id, status_msg.message_id, loop
        )

        if not downloaded_files:
            cookie_hint = ""
            if source == "yt" and not COOKIES_PATH.is_file():
                cookie_hint = (
                    f"\n\n💡 Если YouTube продолжает резать форматы без JS-рантайма или кук, "
                    f"понадобится `{COOKIES_PATH}` или установленный `deno`/`node` на машине с ботом."
                )
            err_details = f"\n\nПричина: {errors[0][:250]}" if errors else ""
            await status_msg.edit_text(
                f"Ни одного трека не удалось скачать. Возможно, источник заблокировал запрос.{err_details}{cookie_hint}"
            )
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
                log_user_and_tracks(user_id, username, sent_count)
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

            log_user_and_tracks(user_id, username, len(downloaded_files))
            await status_msg.edit_text("✅ Архив отправлен!")

    except Exception as err:
        await bot.send_message(chat_id, f"Ошибка при обработке: {err}")
    finally:
        if user_dir.exists():
            shutil.rmtree(user_dir, ignore_errors=True)


@dp.message(CommandStart())
async def start_cmd(message: Message):
    text = (
        "Здорово, зайка! Закидывай список треков текстом (каждый с новой строки) "
        f"или присылай .txt файл. Максимум {MAX_TRACKS_LIMIT} треков за раз.\n"
        "Помогу выбрать источник (YouTube / SoundCloud), режим и формат выдачи (архив или файлы)!"
    )
    await message.answer(text)


@dp.message(Command("admin"), F.from_user.id.in_(ADMIN_IDS))
async def admin_stats(message: Message):
    users_count, tracks_count = get_stats()
    cookie_status = "✅ найден" if COOKIES_PATH.is_file() else "❌ не найден"
    admin_text = (
        "📊 **Статистика бота:**\n\n"
        f"👥 Всего пользователей в БД: `{users_count}`\n"
        f"🎵 Всего скачано треков: `{tracks_count}`\n"
        f"🍪 `cookies.txt`: {cookie_status}"
    )
    await message.answer(admin_text, parse_mode="Markdown")


@dp.message(Command("check"))
async def check_ffmpeg(message: Message):
    try:
        result = subprocess.run(["ffmpeg", "-version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if result.returncode == 0:
            first_line = result.stdout.splitlines()[0]
            await message.answer(f"✅ FFmpeg работает:\n`{first_line}`")
        else:
            await message.answer("❌ FFmpeg отвалился с ошибкой.")
    except Exception as e:
        await message.answer(f"❌ FFmpeg не найден: {e}")


async def ask_delivery_mode(chat_id: int, state: FSMContext, bot: Bot):
    await state.set_state(DownloadState.waiting_for_delivery_mode)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📦 Архивом (.zip)", callback_data="deliv:zip"),
            InlineKeyboardButton(text="🎵 Файлами", callback_data="deliv:files"),
        ]
    ])
    await bot.send_message(chat_id, "Как скинуть готовые треки?", reply_markup=kb)


async def show_interactive_selection_step(chat_id: int, state: FSMContext, bot: Bot):
    """Показывает варианты выбора для очередного трека из списка."""
    data = await state.get_data()
    raw_tracks = data.get("raw_tracks", [])
    current_index = data.get("current_index", 0)
    source = data.get("source", "yt")

    if current_index >= len(raw_tracks):
        selected_targets = data.get("selected_targets", [])
        await state.update_data(selected_targets=selected_targets)
        await bot.send_message(chat_id, "✅ Все треки отобраны!")
        await ask_delivery_mode(chat_id, state, bot)
        return

    track_query = raw_tracks[current_index]
    src_label = "SoundCloud" if source == "sc" else "YouTube"
    status_msg = await bot.send_message(
        chat_id,
        f"🔍 Ищу варианты ({src_label}) для трека `{track_query}`...",
        parse_mode="Markdown",
    )

    candidates = await asyncio.to_thread(search_candidates, track_query, source, 5)

    if not candidates:
        selected_targets = data.get("selected_targets", [])
        selected_targets.append(track_query)
        await state.update_data(selected_targets=selected_targets, current_index=current_index + 1, current_candidates=[])
        await bot.delete_message(chat_id, status_msg.message_id)
        await show_interactive_selection_step(chat_id, state, bot)
        return

    await state.update_data(current_candidates=candidates)

    keyboard_builder = []
    for idx, cand in enumerate(candidates):
        title_short = f"{cand['title'][:38]}..." if len(cand["title"]) > 38 else cand["title"]
        btn_text = f"{title_short} ({cand['duration']})"
        keyboard_builder.append([InlineKeyboardButton(text=btn_text, callback_data=f"sel:{idx}")])

    keyboard_builder.append([InlineKeyboardButton(text="⏭ Пропустить трек", callback_data="sel:skip")])

    kb = InlineKeyboardMarkup(inline_keyboard=keyboard_builder)
    await bot.delete_message(chat_id, status_msg.message_id)
    await bot.send_message(
        chat_id,
        f"🎵 **Трек {current_index + 1} из {len(raw_tracks)}** [{src_label}]:\n"
        f"Запрос: `{track_query}`\nВыберите подходящий вариант:",
        reply_markup=kb,
        parse_mode="Markdown",
    )


async def initiate_tracks_flow(message: Message, tracks: list[str], state: FSMContext):
    if not tracks:
        await message.answer("Список треков пустой!")
        return

    if len(tracks) > MAX_TRACKS_LIMIT:
        await message.answer(
            f"❌ Превышен лимит треков! Максимально можно заказать {MAX_TRACKS_LIMIT} треков за один раз.\n"
            "Это ограничение связано с лимитом размера файла Telegram Bot API (50 МБ)."
        )
        return

    await state.set_state(DownloadState.waiting_for_source)
    await state.update_data(
        raw_tracks=tracks,
        selected_targets=[],
        current_index=0,
        current_candidates=[],
        source="yt",
        mode="auto",
        delivery="zip",
        user_id=message.from_user.id,
        username=message.from_user.username,
    )

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="▶️ YouTube", callback_data="src:yt"),
            InlineKeyboardButton(text="☁️ SoundCloud", callback_data="src:sc"),
        ]
    ])

    await message.answer(
        f"Принято {len(tracks)} треков, зайка! Откуда будем тянуть?",
        reply_markup=kb,
    )


@dp.callback_query(DownloadState.waiting_for_source, F.data.startswith("src:"))
async def handle_source_choice(callback: CallbackQuery, state: FSMContext):
    source = callback.data.split(":")[1]
    await state.update_data(source=source)
    await state.set_state(DownloadState.waiting_for_mode_choice)

    src_name = "SoundCloud" if source == "sc" else "YouTube"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🎯 Выбрать каждый трек вручную", callback_data="mode:manual"),
            InlineKeyboardButton(text="⚡ Скачать автоматически", callback_data="mode:auto"),
        ]
    ])

    await callback.message.edit_text(
        f"Источник: **{src_name}**.\nВыбрать конкретные версии вручную через кнопки или скачать автоматически?",
        reply_markup=kb,
        parse_mode="Markdown",
    )
    await callback.answer()


@dp.callback_query(DownloadState.waiting_for_mode_choice, F.data.startswith("mode:"))
async def handle_mode_choice(callback: CallbackQuery, state: FSMContext, bot: Bot):
    choice = callback.data.split(":")[1]
    chat_id = callback.message.chat.id
    await bot.delete_message(chat_id, callback.message.message_id)

    data = await state.get_data()
    raw_tracks = data.get("raw_tracks", [])

    if choice == "auto":
        await state.update_data(mode="auto", selected_targets=raw_tracks)
        await ask_delivery_mode(chat_id, state, bot)
    else:
        await state.update_data(mode="manual", selected_targets=[], current_index=0)
        await state.set_state(DownloadState.selecting_tracks)
        await show_interactive_selection_step(chat_id, state, bot)

    await callback.answer()


@dp.callback_query(DownloadState.selecting_tracks, F.data.startswith("sel:"))
async def handle_track_selection(callback: CallbackQuery, state: FSMContext, bot: Bot):
    action = callback.data.split(":")[1]
    chat_id = callback.message.chat.id
    await bot.delete_message(chat_id, callback.message.message_id)

    data = await state.get_data()
    selected_targets = data.get("selected_targets", [])
    current_index = data.get("current_index", 0)
    current_candidates = data.get("current_candidates", [])

    if action != "skip":
        try:
            idx = int(action)
            if 0 <= idx < len(current_candidates):
                selected_targets.append(current_candidates[idx]["target"])
        except ValueError:
            pass

    await state.update_data(selected_targets=selected_targets, current_index=current_index + 1)
    await callback.answer()

    await show_interactive_selection_step(chat_id, state, bot)


@dp.callback_query(DownloadState.waiting_for_delivery_mode, F.data.startswith("deliv:"))
async def handle_delivery_choice(callback: CallbackQuery, state: FSMContext, bot: Bot):
    delivery = callback.data.split(":")[1]
    chat_id = callback.message.chat.id
    await bot.delete_message(chat_id, callback.message.message_id)

    data = await state.get_data()
    user_id = data.get("user_id")
    username = data.get("username")
    source = data.get("source", "yt")
    targets = data.get("selected_targets") or data.get("raw_tracks", [])

    await state.clear()
    await callback.answer()

    await execute_download_pipeline(chat_id, user_id, username, targets, source, delivery, bot)


@dp.message(F.text & ~F.text.startswith("/"))
async def handle_text_tracks(message: Message, state: FSMContext):
    tracks = [line.strip() for line in message.text.split("\n") if line.strip()]
    await initiate_tracks_flow(message, tracks, state)


@dp.message(F.document)
async def handle_file_tracks(message: Message, state: FSMContext, bot: Bot):
    if not message.document.file_name.endswith(".txt"):
        await message.answer("Принимаю только .txt файлы!")
        return

    file_info = await bot.get_file(message.document.file_id)
    file_bytes = await bot.download_file(file_info.file_path)
    content = file_bytes.getvalue().decode("utf-8", errors="ignore")

    tracks = [line.strip() for line in content.split("\n") if line.strip()]
    await initiate_tracks_flow(message, tracks, state)


async def main():
    init_db()

    async with AiohttpSession(timeout=60) as session:
        bot = Bot(token=BOT_TOKEN, session=session)
        await bot.delete_webhook(drop_pending_updates=True)
        print("Бот запущен...")
        await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())