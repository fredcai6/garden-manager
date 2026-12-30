"""The garden bot on Telegram: its own bot, separate from any other bots you run.

Commands answer instantly from the garden files, with no model involved:
  /today [minutes]   what to do (the same plan as the Today page)
  /status            who needs some love, plus the site link
  /new               start a fresh conversation with the helper

Anything else (text, photos, albums, videos, voice notes) is saved to <garden>/inbox/ and
handed to the helper agent (agent.py), whose answer comes back as the reply.
One message is handled at a time, so two quick messages can't edit the same
files at once.

Only chats listed in GARDEN_BOT_CHATS get answers. Anyone else is told their
chat id, so the owner can add their own on first contact.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path

from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from ..cli import today_text
from ..model import load_garden
from .agent import AgentConfig, Sessions, build_prompt, run_agent

log = logging.getLogger("garden_manager.bot")
TELEGRAM_LIMIT = 4000
ALBUM_WAIT_S = 2.5
MAX_DOWNLOAD = 20 * 1024 * 1024  # Telegram's cloud Bot API download limit

HELP = """🌱 I'm your garden helper.

Tell me what you saw or did, send photos or a short walk-around video, or ask a question, and I'll keep the garden log and the status page up to date.

/today — what to do (add minutes: /today 30)
/status — who needs some love
/new — start a fresh conversation"""


@dataclass
class BotConfig:
    token: str
    chats: set[int]
    agent: AgentConfig
    state_dir: Path
    site_url: str = ""
    api_url: str = ""  # a local Bot API server, e.g. http://localhost:8081/bot (lifts the 20 MB limit)
    api_fetch: str = "cp {src} {dest}"  # how to copy a file from that server


def fetch_local(cfg: BotConfig, file_path: str, dest: Path) -> None:
    """Copy a file out of a local Bot API server, which names files by their path on its own disk."""
    src = file_path.removeprefix(f"{cfg.api_url.replace('/bot', '/file/bot')}{cfg.token}/")
    cmd = [part.format(src=src, dest=dest) for part in shlex.split(cfg.api_fetch)]
    subprocess.run(cmd, check=True, capture_output=True, timeout=600)


def chunks(text: str) -> list[str]:
    out = []
    while len(text) > TELEGRAM_LIMIT:
        cut = text.rfind("\n", 0, TELEGRAM_LIMIT)
        cut = cut if cut > 0 else TELEGRAM_LIMIT
        out.append(text[:cut])
        text = text[cut:].lstrip("\n")
    return out + [text] if text else out


def status_text(garden_dir: Path, site_url: str) -> str:
    g = load_garden(garden_dir)
    worried = [p for p in g.plants if p.status in ("struggling", "watch") or p.open_issues]
    worried.sort(key=lambda p: (p.status != "struggling", p.name))
    lines = [f"{g.name}: {len([p for p in g.plants if p.active])} plants."]
    if not worried:
        lines.append("Everyone's happy today! 🌈")
    for p in worried:
        face = "🆘" if p.status == "struggling" else "👀"
        lines.append(f"{face} {p.name}: {p.summary.split('. ')[0].rstrip('.')}.")
        for i in p.open_issues:
            if i.next_check:
                lines.append(f"    🩺 {i.title} (check {i.next_check:%b} {i.next_check.day})")
    if site_url:
        lines.append(f"\n{site_url}")
    return "\n".join(lines)


def build(cfg: BotConfig) -> Application:
    builder = Application.builder().token(cfg.token).concurrent_updates(True)
    if cfg.api_url:
        builder = builder.base_url(cfg.api_url).base_file_url(cfg.api_url.replace("/bot", "/file/bot"))
        # the local server fetches the whole file from Telegram before it answers getFile
        builder = builder.local_mode(True).read_timeout(600)
    app = builder.build()
    sessions = Sessions(cfg.state_dir / "sessions.json")
    lock = asyncio.Lock()
    albums: dict[str, dict] = {}

    def allowed(update: Update) -> bool:
        return bool(update.effective_chat) and update.effective_chat.id in cfg.chats

    async def refuse(update: Update) -> None:
        cid = update.effective_chat.id if update.effective_chat else "?"
        await update.effective_message.reply_text(
            f"Hi! I only talk to my gardener. Your chat id is {cid}; add it to GARDEN_BOT_CHATS if that's you."
        )

    async def reply(update: Update, text: str) -> None:
        for part in chunks(text):
            await update.effective_message.reply_text(part, disable_web_page_preview=True)

    async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not allowed(update):
            return await refuse(update)
        await reply(update, HELP + (f"\n\nThe garden page: {cfg.site_url}" if cfg.site_url else ""))

    async def today(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not allowed(update):
            return await refuse(update)
        minutes = int(context.args[0]) if context.args and context.args[0].isdigit() else None
        text = await asyncio.to_thread(today_text, load_garden(cfg.agent.garden_dir), minutes)
        await reply(update, text)

    async def status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not allowed(update):
            return await refuse(update)
        await reply(update, await asyncio.to_thread(status_text, cfg.agent.garden_dir, cfg.site_url))

    async def new(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not allowed(update):
            return await refuse(update)
        sessions.reset(update.effective_chat.id)
        await reply(update, "Fresh start. 🌱 What's happening in the garden?")

    def inbox_path(kind: str, n: int, ext: str) -> Path:
        now = dt.datetime.now()
        folder = cfg.agent.garden_dir / "inbox" / f"{now:%Y-%m-%d}"
        folder.mkdir(parents=True, exist_ok=True)
        return folder / f"{now:%H%M%S}-{kind}-{n}.{ext}"

    async def download(context: ContextTypes.DEFAULT_TYPE, file_id: str, size: int | None, kind: str, n: int, ext: str) -> str | None:
        if size and size > MAX_DOWNLOAD and not cfg.api_url:
            return None
        path = inbox_path(kind, n, ext)
        tg_file = await context.bot.get_file(file_id)
        if cfg.api_url:
            await asyncio.to_thread(fetch_local, cfg, tg_file.file_path, path)
        else:
            await tg_file.download_to_drive(path)
        return str(path.relative_to(cfg.agent.garden_dir))

    async def keep_typing(chat_id: int, context: ContextTypes.DEFAULT_TYPE, stop: asyncio.Event) -> None:
        while not stop.is_set():
            try:
                await context.bot.send_chat_action(chat_id, ChatAction.TYPING)
            except Exception:  # typing dots are cosmetic
                pass
            try:
                await asyncio.wait_for(stop.wait(), timeout=4.5)
            except asyncio.TimeoutError:
                pass

    async def hand_to_agent(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str, attachments: list[str]) -> None:
        chat_id = update.effective_chat.id
        if lock.locked():
            await reply(update, "Got it. I'll get to this right after the last one. 🌱")
        async with lock:
            stop = asyncio.Event()
            typing = asyncio.create_task(keep_typing(chat_id, context, stop))
            try:
                now = dt.datetime.now()
                prompt = build_prompt(cfg.agent, text, attachments, now)
                result = await asyncio.to_thread(run_agent, cfg.agent, prompt, sessions.get(chat_id, now))
                sessions.put(chat_id, result.session_id if result.ok else None, dt.datetime.now())
            finally:
                stop.set()
                await typing
        await reply(update, result.text)

    async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not allowed(update):
            return await refuse(update)
        await hand_to_agent(update, context, update.effective_message.text or "", [])

    async def on_media(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not allowed(update):
            return await refuse(update)
        msg = update.effective_message
        saved: list[str] = []
        too_big = False
        if msg.video or msg.video_note or msg.document:
            await reply(update, "Got it, having a look. 🎥 Videos take me a few minutes.")
        if msg.photo:
            p = msg.photo[-1]  # largest size
            saved.append(await download(context, p.file_id, p.file_size, "photo", len(saved) + 1, "jpg"))
        elif msg.video or msg.video_note:
            v = msg.video or msg.video_note
            path = await download(context, v.file_id, v.file_size, "video", 1, "mp4")
            too_big = path is None
            saved.append(path)
        elif msg.voice or msg.audio:
            a = msg.voice or msg.audio
            path = await download(context, a.file_id, a.file_size, "voice", 1, "ogg" if msg.voice else "m4a")
            too_big = path is None
            saved.append(path)
        elif msg.document:
            d = msg.document
            ext = (d.file_name or "file").rsplit(".", 1)[-1].lower() if d.file_name and "." in d.file_name else "bin"
            path = await download(context, d.file_id, d.file_size, "file", 1, ext)
            too_big = path is None
            saved.append(path)
        saved = [s for s in saved if s]
        if too_big:
            await reply(update, "That file is over Telegram's 20 MB limit for bots. Try a shorter clip (about 15 seconds), or send it in pieces.")
            if not saved:
                return
        caption = msg.caption or ""

        group = msg.media_group_id
        if not group:
            return await hand_to_agent(update, context, caption, saved)
        # albums arrive as separate messages: gather them for a moment, then send once
        entry = albums.setdefault(group, {"files": [], "caption": "", "update": update})
        entry["files"] += saved
        entry["caption"] = entry["caption"] or caption
        if len(entry["files"]) == len(saved):  # first message of the album schedules the hand-off
            await asyncio.sleep(ALBUM_WAIT_S)
            done = albums.pop(group)
            await hand_to_agent(done["update"], context, done["caption"], done["files"])

    async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        log.error("handling a message failed", exc_info=context.error)
        if isinstance(update, Update) and update.effective_message and allowed(update):
            await reply(update, f"Something went wrong on my side ({type(context.error).__name__}). Please send that again.")

    app.add_error_handler(on_error)
    app.add_handler(CommandHandler(["start", "help"], start))
    app.add_handler(CommandHandler("today", today))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CommandHandler("new", new))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text, block=False))
    app.add_handler(MessageHandler(filters.PHOTO | filters.VIDEO | filters.VIDEO_NOTE | filters.VOICE | filters.AUDIO | filters.Document.ALL, on_media, block=False))
    return app
