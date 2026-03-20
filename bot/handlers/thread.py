"""Thread URL handler, post listing, gen extraction, extract-all."""
import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from core import ViperGirlsDownloader
from core.uploader import upload_to_paste
from ..state import stored_threads, post_links, user_sessions
from ..utils import generate_thread_id, generate_post_id

logger = logging.getLogger(__name__)


class BotSession:
    def __init__(self):
        self.thread_url = None
        self.thread_id = None
        self.posts = []


async def handle_url(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    url = update.message.text.strip()

    if 'viper' not in url.lower():
        await update.message.reply_text("Please send a valid ViperGirls thread URL")
        return

    thread_id = generate_thread_id(url)
    logger.info("[Thread] URL received: %s (id=%s) by %s", url[:80], thread_id, update.effective_user.username or user_id)

    if thread_id in stored_threads:
        await update.message.reply_text(f"Thread already stored — ID: {thread_id}")
        await show_thread_posts(update, context, thread_id, 0)
        return

    session = BotSession()
    session.thread_url = url
    session.thread_id = thread_id
    user_sessions[user_id] = session

    msg = await update.message.reply_text("Fetching thread, please wait...")
    progress_data = {'current': 0, 'total': 0, 'last': 0}

    def progress_callback(cur, tot):
        progress_data['current'] = cur
        progress_data['total'] = tot

    downloader = ViperGirlsDownloader()
    scrape_task = asyncio.create_task(
        asyncio.to_thread(downloader.scrape_thread, url, None, progress_callback)
    )

    while not scrape_task.done():
        await asyncio.sleep(3)
        if progress_data['total'] > 0 and progress_data['current'] != progress_data['last']:
            try:
                await msg.edit_text(f"Fetching... page {progress_data['current']}/{progress_data['total']}")
                progress_data['last'] = progress_data['current']
            except Exception:
                pass

    try:
        pages_data, total_website_pages = await scrape_task
    except Exception as e:
        logger.error("[Thread] scrape error: %s", e)
        await msg.edit_text(f"Error: {e}")
        user_sessions.pop(user_id, None)
        return

    if not pages_data:
        await msg.edit_text("No posts with images found in this thread.")
        user_sessions.pop(user_id, None)
        return

    total_posts = sum(len(p['posts']) for p in pages_data)
    logger.info("[Thread] %s → %d posts across %d pages", thread_id, total_posts, total_website_pages)
    session.posts = pages_data
    stored_threads[thread_id] = {'url': url, 'pages': pages_data, 'total_website_pages': total_website_pages}

    idx = 0
    for page_data in pages_data:
        for post in page_data['posts']:
            post_links[generate_post_id(thread_id, idx)] = (thread_id, idx)
            idx += 1

    await msg.edit_text(f"Found {total_posts} posts across {total_website_pages} pages\nThread ID: {thread_id}")
    await show_thread_posts(update, context, thread_id, 0)


async def show_thread_posts(update: Update, context: ContextTypes.DEFAULT_TYPE, thread_id: str, page: int):
    if thread_id not in stored_threads:
        if update.callback_query:
            await update.callback_query.answer("Thread not found!")
        return

    data = stored_threads[thread_id]
    pages_data = data['pages']
    total_website_pages = data['total_website_pages']

    if page < 0 or page >= len(pages_data):
        if update.callback_query:
            await update.callback_query.answer("Invalid page!")
        return

    cur = pages_data[page]
    global_start = sum(len(pages_data[i]['posts']) for i in range(page))
    total_posts = sum(len(p['posts']) for p in pages_data)

    lines = [f"Thread: {thread_id}\nPage: {cur['page_num']}/{total_website_pages}\n"]
    for i, post in enumerate(cur['posts']):
        gidx = global_start + i
        pid = generate_post_id(thread_id, gidx)
        title = post['title'] or f"Post {gidx+1}"
        lines.append(f"{gidx+1}. {title} ({post['count']} images)\n/gen{pid}\n")
    lines.append(f"\nPage posts: {len(cur['posts'])} | Total: {total_posts}")
    text = "\n".join(lines)

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("◀", callback_data=f"thread_{thread_id}_page_{page-1}"))
    nav.append(InlineKeyboardButton("↺", callback_data=f"refresh_{thread_id}_page_{page}"))
    if page < len(pages_data) - 1:
        nav.append(InlineKeyboardButton("▶", callback_data=f"thread_{thread_id}_page_{page+1}"))
    keyboard = InlineKeyboardMarkup([nav, [InlineKeyboardButton("Extract All", callback_data=f"extract_all_{thread_id}")]])

    try:
        if update.callback_query:
            await update.callback_query.edit_message_text(text, reply_markup=keyboard)
        else:
            await context.bot.send_message(chat_id=update.effective_user.id, text=text, reply_markup=keyboard)
    except Exception as e:
        logger.error(f"show_thread_posts error: {e}")


async def handle_gen_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    post_id = update.message.text.strip().replace('/gen', '')
    if post_id not in post_links:
        await update.message.reply_text("Invalid post ID")
        return

    thread_id, global_idx = post_links[post_id]
    thread_data = stored_threads[thread_id]

    post = None
    cur = 0
    for page_data in thread_data['pages']:
        for p in page_data['posts']:
            if cur == global_idx:
                post = p
                break
            cur += 1
        if post:
            break

    if not post:
        await update.message.reply_text("Post not found")
        return

    title = post['title'] or f"Post #{global_idx+1}"
    user = update.effective_user.username or update.effective_user.id
    logger.info("[Thread] /gen%s → '%s' (%d links) by %s", post_id, title[:60], post['count'], user)
    await update.message.reply_text(f"`{title}`", parse_mode=ParseMode.MARKDOWN)
    msg = await update.message.reply_text(f"Extracting {post['count']} images...")

    await _extract_and_upload(msg, post['links'], ViperGirlsDownloader(), context, update.effective_user.id)


async def extract_all_posts(update: Update, context: ContextTypes.DEFAULT_TYPE, thread_id: str):
    query = update.callback_query
    if thread_id not in stored_threads:
        await query.edit_message_text("Thread not found")
        return

    all_posts = [p for pd in stored_threads[thread_id]['pages'] for p in pd['posts']]
    all_links = [l for p in all_posts for l in p['links']]
    await query.edit_message_text(f"Extracting all {len(all_links)} images...")
    await _extract_and_upload(query, all_links, ViperGirlsDownloader(), context, update.effective_user.id)


async def _extract_and_upload(msg_or_query, links, downloader, context, chat_id):
    """Shared: parallel extract → upload → reply."""
    total = len(links)
    url_results = {}
    completed = 0

    with ThreadPoolExecutor(max_workers=15) as ex:
        fmap = {ex.submit(downloader.extractor.extract_direct_url, l): i for i, l in enumerate(links)}
        for fut in as_completed(fmap):
            i = fmap[fut]
            completed += 1
            try:
                u = fut.result()
                if u:
                    url_results[i] = u
            except Exception:
                pass
            if completed % 10 == 0 or completed == total:
                try:
                    await msg_or_query.edit_text(f"Extracting: {completed}/{total}")
                except Exception:
                    pass

    direct_urls = [url_results[i] for i in sorted(url_results)]
    logger.info("[Thread] extracted %d/%d direct URLs", len(direct_urls), total)
    if not direct_urls:
        await msg_or_query.edit_text("Could not extract any URLs.")
        return

    await msg_or_query.edit_text(f"Uploading {len(direct_urls)} URLs...")
    content = "\n".join(direct_urls)
    result = await upload_to_paste(content, expiry_days=1, service="pb")
    if not result['success']:
        logger.warning("[Thread] pb upload failed, trying shz")
        result = await upload_to_paste(content, expiry_days=1, service="shz")

    if result['success']:
        logger.info("[Thread] uploaded → %s", result['url'])
        await msg_or_query.edit_text(
            f"Done\n\nImages: {len(direct_urls)}/{total}\nExpires: 24h\n\nLink: `{result['url']}`",
            parse_mode=ParseMode.MARKDOWN
        )
    else:
        await msg_or_query.edit_text(f"Upload failed: {result.get('error')}\nSending directly...")
        for i in range(0, len(direct_urls), 50):
            await context.bot.send_message(chat_id=chat_id, text="\n".join(direct_urls[i:i+50]))
