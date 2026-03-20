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
        logger.warning("Conflict: another bot instance is running. Stop it and restart.")
    elif isinstance(err, NetworkError):
        logger.warning(f"Network error: {err}")
    else:
        logger.error(f"Unhandled error: {err}", exc_info=err)


def main():
    log_level = os.getenv('LOG_LEVEL', 'INFO')
    logging.basicConfig(
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        level=getattr(logging, log_level)
    )
    logging.getLogger('httpx').setLevel(logging.WARNING)
    logging.getLogger('telegram').setLevel(logging.WARNING)
    logging.getLogger('apscheduler').setLevel(logging.WARNING)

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

    logger.info("Bot starting...")
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)
