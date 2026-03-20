"""Bot application setup and entry point."""
import os
import logging
from telegram import Update
from telegram.error import Conflict, NetworkError
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters

from health_server import start_health_server
from bot.handlers.misc import start, help_command, list_threads, button_callback
from bot.handlers.thread import handle_url, handle_gen_command
from bot.handlers.search import search_command, handle_sgen_command, aps_search_command, handle_aps_command

BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
if not BOT_TOKEN:
    raise ValueError("TELEGRAM_BOT_TOKEN not set!")

logger = logging.getLogger(__name__)


async def error_handler(update, context):
    err = context.error
    if isinstance(err, Conflict):
        logger.warning("Telegram conflict: another bot instance running")
    elif isinstance(err, NetworkError):
        logger.warning("Network error: %s", err)
    else:
        logger.error("Unhandled error: %s", err, exc_info=err)


def main():
    log_level = os.getenv('LOG_LEVEL', 'INFO')
    logging.basicConfig(
        format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
        datefmt='%H:%M:%S',
        level=getattr(logging, log_level)
    )
    # Silence noisy third-party loggers
    for lib in ('httpx', 'telegram', 'apscheduler', 'urllib3', 'aiohttp'):
        logging.getLogger(lib).setLevel(logging.WARNING)

    start_health_server(port=int(os.getenv('PORT', 10000)))

    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("list", list_threads))
    app.add_handler(CommandHandler("v", search_command))
    app.add_handler(CommandHandler("a", aps_search_command))
    app.add_handler(MessageHandler(filters.Regex(r'^/sgen[a-f0-9]{6}'), handle_sgen_command))
    app.add_handler(MessageHandler(filters.Regex(r'^/aps[a-f0-9]{6}'), handle_aps_command))
    app.add_handler(MessageHandler(filters.Regex(r'^/gen[a-f0-9]{6}'), handle_gen_command))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_url))
    app.add_handler(CallbackQueryHandler(button_callback))
    app.add_error_handler(error_handler)

    logger.info("Bot started (log level: %s)", log_level)
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)
