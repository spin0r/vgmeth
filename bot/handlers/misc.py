"""Misc handlers: start, help, list, button_callback."""
import asyncio
import logging
from telegram import Update
from telegram.ext import ContextTypes
from ..state import stored_threads
from .thread import show_thread_posts
from .search import handle_search_page, handle_aps_search_page

logger = logging.getLogger(__name__)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "ViperGirls Image Extractor Bot\n\n"
        "Send me a ViperGirls thread URL and I'll generate direct links for each post.\n\n"
        "Commands:\n"
        "/start - Show this message\n"
        "/help - Get help\n"
        "/list - Show stored threads\n"
        "/v <query> - Search ViperGirls Hardcore forum\n"
        "/a <query> - Search AdultPhotoSets.best\n"
        "/genxxxxxx - Extract & upload a post (24h expiry)\n\n"
        "Just paste a thread URL to begin."
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "How to use:\n\n"
        "1. Send a ViperGirls thread URL\n"
        "2. I'll fetch all posts and show /genxxxxxx links\n"
        "3. Tap any /genxxxxxx — extracts & uploads to paste\n"
        "4. Get a link (expires 24h)\n\n"
        "Or use /v <query> to search, then tap /sgenxxxxxx to extract directly.\n\n"
        "Supported image hosts:\n"
        "imx.to · imagebam · pixhost · imgbox · vipr.im\n"
        "postimg · imagetwist · turboimagehost · imgur"
    )


async def list_threads(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not stored_threads:
        await update.message.reply_text("No threads stored yet.")
        return
    lines = ["Stored threads:\n"]
    for tid, data in stored_threads.items():
        total = sum(len(p['posts']) for p in data['pages'])
        lines.append(f"{tid} — {total} posts\n{data['url'][:60]}\n")
    await update.message.reply_text("\n".join(lines))


async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    try:
        await query.answer()
    except Exception:
        pass

    data = query.data

    try:
        if data == "noop":
            return
        elif data.startswith("aps_"):
            parts = data.split("_")
            if len(parts) == 3:
                await asyncio.wait_for(
                    handle_aps_search_page(query, parts[1], int(parts[2])), timeout=25
                )
        elif data.startswith("srch_"):
            parts = data.split("_")
            if len(parts) == 3:
                await asyncio.wait_for(
                    handle_search_page(query, parts[1], int(parts[2])), timeout=25
                )
        elif data.startswith("thread_"):
            parts = data.split("_")
            if len(parts) >= 4 and parts[2] == "page":
                await show_thread_posts(update, context, parts[1], int(parts[3]))
        elif data.startswith("refresh_"):
            parts = data.split("_")
            if len(parts) >= 4:
                await show_thread_posts(update, context, parts[1], int(parts[3]))
        elif data.startswith("extract_all_"):
            from .thread import extract_all_posts
            await extract_all_posts(update, context, data.replace("extract_all_", ""))
    except asyncio.TimeoutError:
        logger.warning(f"button_callback timed out for data={data}")
        try:
            await query.answer("Timed out, please try again")
        except Exception:
            pass
    except Exception as e:
        logger.error(f"button_callback error for data={data}: {e}")
        try:
            await query.answer("Something went wrong")
        except Exception:
            pass
