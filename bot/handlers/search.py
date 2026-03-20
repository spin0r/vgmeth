"""Search handlers: /v command, /sgenXXXXXX, pagination callback."""
import asyncio
import hashlib
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from core import ViperGirlsDownloader
from core.uploader import upload_to_paste
from ..state import search_sessions, sgen_links
from ..utils import build_search_keyboard

logger = logging.getLogger(__name__)

_TELEGRAM_LIMIT = 4096


def _build_vg_text(query, all_results, msg_page, total_msg_pages, page_offsets):
    """Build text for msg_page using pre-computed offsets. Returns (text, end_idx)."""
    start = page_offsets[msg_page - 1]
    header = f"Search: {query}\nPage {msg_page}/{total_msg_pages}\n\n"
    text = header
    idx = start
    while idx < len(all_results):
        r = all_results[idx]
        prefix = f"[{r['prefix']}] " if r.get('prefix') else ''
        title = prefix + r['title']
        url = r['url']
        sgen_id = hashlib.md5(url.encode()).hexdigest()[:6]
        sgen_links[sgen_id] = {'url': url, 'title': title}
        entry = f"{idx + 1}. {title}\n/sgen{sgen_id}\n\n"
        if len(text) + len(entry) > _TELEGRAM_LIMIT:
            break
        text += entry
        idx += 1
    return text.rstrip(), idx


def _compute_offsets(all_results, query):
    """Compute where each message page starts in all_results.
    Uses a worst-case header (page 99/99) so offsets are stable regardless of total page count."""
    HEADER_TEMPLATE = f"Search: {query}\nPage 99/99\n\n"
    offsets = [0]
    idx = 0
    while idx < len(all_results):
        text = HEADER_TEMPLATE
        while idx < len(all_results):
            r = all_results[idx]
            prefix = f"[{r['prefix']}] " if r.get('prefix') else ''
            title = prefix + r['title']
            url = r['url']
            sgen_id = hashlib.md5(url.encode()).hexdigest()[:6]
            entry = f"{idx + 1}. {title}\n/sgen{sgen_id}\n\n"
            if len(text) + len(entry) > _TELEGRAM_LIMIT:
                break
            text += entry
            idx += 1
        if idx < len(all_results):
            offsets.append(idx)
    return offsets


async def _vg_fetch_next_api_page(sess):
    """Fetch one more API page and append to session results. No-op if nothing more."""
    if not sess.get('has_more', False) or sess.get('fetching', False):
        return
    sess['fetching'] = True
    try:
        next_api = sess['next_api_page']
        downloader = ViperGirlsDownloader()
        new_results, total_pages_new, _ = await asyncio.to_thread(
            downloader.search_forum_page, sess['searchid'], next_api, sess['per_page']
        )
        sess['next_api_page'] = next_api + 1
        if total_pages_new > sess['api_total_pages']:
            sess['api_total_pages'] = total_pages_new
        if not new_results or next_api >= sess['api_total_pages']:
            sess['has_more'] = False
        sess['results'].extend(new_results)
        offsets = _compute_offsets(sess['results'], sess['query'])
        # Only count confirmed pages — add +1 only if more API pages remain
        total_msg = len(offsets) + (1 if sess['has_more'] and new_results else 0)
        sess['page_offsets'] = offsets
        sess['total_msg_pages'] = max(1, total_msg)
    except Exception as e:
        logger.warning(f"VG prefetch error: {e}")
    finally:
        sess['fetching'] = False


def _vg_prefetch(sess):
    """Fire-and-forget: fetch next API page in background."""
    if sess.get('has_more') and not sess.get('fetching'):
        asyncio.ensure_future(_vg_fetch_next_api_page(sess))


async def _vg_ensure_results(sess, up_to_msg_page: int):
    """Block until we have enough results to cover up_to_msg_page."""
    deadline = asyncio.get_event_loop().time() + 25  # hard 25s timeout
    while sess.get('has_more', False):
        offsets = sess.get('page_offsets', [0])
        if len(offsets) > up_to_msg_page:
            break
        if asyncio.get_event_loop().time() > deadline:
            logger.warning("_vg_ensure_results timed out")
            break
        if sess.get('fetching'):
            # wait for in-flight fetch, but don't spin forever
            waited = 0
            while sess.get('fetching') and waited < 20:
                await asyncio.sleep(0.1)
                waited += 0.1
            sess['fetching'] = False  # force-clear if still stuck
            continue
        await _vg_fetch_next_api_page(sess)


async def search_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query_text = ' '.join(context.args).strip() if context.args else ''
    if not query_text:
        await update.message.reply_text("Usage: /v <query>\nExample: /v blake blossom")
        return

    user = update.effective_user.username or update.effective_user.id
    logger.info("[VG] search '%s' by %s", query_text, user)
    msg = await update.message.reply_text(f"Searching: {query_text}...")
    try:
        downloader = ViperGirlsDownloader()
        results, searchid, total_pages, per_page = await asyncio.to_thread(
            downloader.search_forum, query_text, 304
        )
        if not results:
            logger.info("[VG] no results for '%s'", query_text)
            await msg.edit_text(f"No results for: {query_text}")
            return

        all_results = list(results)
        logger.debug("[VG] page 1/%d → %d results (searchid=%s)", total_pages, len(results), searchid)
        for api_page in range(2, total_pages + 1):
            try:
                more, _, _ = await asyncio.to_thread(
                    downloader.search_forum_page, searchid, api_page, per_page
                )
                if more:
                    all_results.extend(more)
                    logger.debug("[VG] page %d/%d → +%d results", api_page, total_pages, len(more))
            except Exception as e:
                logger.warning("[VG] page %d fetch failed: %s", api_page, e)
                break

        search_key = hashlib.md5(query_text.encode()).hexdigest()[:8]
        offsets = _compute_offsets(all_results, query_text)
        total_msg_pages = max(1, len(offsets))
        logger.info("[VG] '%s' → %d results, %d msg pages", query_text, len(all_results), total_msg_pages)

        sess = {
            'query': query_text, 'searchid': searchid,
            'api_total_pages': total_pages, 'per_page': per_page,
            'next_api_page': total_pages + 1, 'has_more': False, 'fetching': False,
            'results': all_results,
            'page_offsets': offsets,
            'total_msg_pages': total_msg_pages,
        }
        search_sessions[search_key] = sess
        text, _ = _build_vg_text(query_text, all_results, 1, sess['total_msg_pages'], offsets)
        keyboard = build_search_keyboard(search_key, 1, sess['total_msg_pages'])
        await msg.edit_text(text, reply_markup=keyboard, disable_web_page_preview=True)
    except Exception as e:
        logger.error("[VG] search error for '%s': %s", query_text, e)
        await msg.edit_text(f"Search failed: {e}")


async def handle_search_page(query, search_key: str, page: int):
    if search_key not in search_sessions:
        await query.answer("Session expired, run /v again")
        return
    sess = search_sessions[search_key]
    logger.debug("[VG] page nav → %d/%d (key=%s)", page, sess['total_msg_pages'], search_key)
    try:
        await asyncio.wait_for(_vg_ensure_results(sess, page), timeout=25)
    except asyncio.TimeoutError:
        logger.warning("[VG] ensure_results timed out for page %d", page)
    try:
        offsets = sess['page_offsets']
        if page - 1 >= len(offsets):
            await query.answer("No results on this page")
            return
        text, _ = _build_vg_text(sess['query'], sess['results'], page, sess['total_msg_pages'], offsets)
        keyboard = build_search_keyboard(search_key, page, sess['total_msg_pages'])
        await query.edit_message_text(text, reply_markup=keyboard, disable_web_page_preview=True)
        _vg_prefetch(sess)
    except Exception as e:
        logger.error("[VG] page nav error (page=%d): %s", page, e)
        try:
            await query.answer(f"Error: {str(e)[:50]}")
        except Exception:
            pass


async def handle_sgen_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    sgen_id = update.message.text.strip().replace('/sgen', '')
    if sgen_id not in sgen_links:
        await update.message.reply_text("Invalid or expired sgen ID. Run /v again.")
        return

    entry = sgen_links[sgen_id]
    thread_url = entry['url']
    thread_title = entry['title']
    user = update.effective_user.username or update.effective_user.id
    logger.info("[VG] /sgen%s → '%s' by %s", sgen_id, thread_title[:60], user)
    msg = await update.message.reply_text("Fetching thread...")

    try:
        downloader = ViperGirlsDownloader()
        pages_data, _ = await asyncio.to_thread(downloader.scrape_thread, thread_url, None, None)

        if not pages_data:
            await msg.edit_text("No image posts found in this thread.")
            return

        all_links = [l for pd in pages_data for post in pd['posts'] for l in post['links']]
        total = len(all_links)
        logger.info("[VG] thread has %d image links across %d pages", total, len(pages_data))
        await msg.edit_text(f"Extracting {total} images...")

        url_results = {}
        completed = 0
        with ThreadPoolExecutor(max_workers=15) as ex:
            fmap = {ex.submit(downloader.extractor.extract_direct_url, l): i for i, l in enumerate(all_links)}
            for fut in as_completed(fmap):
                i = fmap[fut]
                completed += 1
                try:
                    u = fut.result()
                    if u:
                        url_results[i] = u
                except Exception:
                    pass
                if completed % 20 == 0 or completed == total:
                    try:
                        await msg.edit_text(f"Extracting: {completed}/{total}")
                    except Exception:
                        pass

        direct_urls = [url_results[i] for i in sorted(url_results)]
        logger.info("[VG] extracted %d/%d direct URLs", len(direct_urls), total)
        if not direct_urls:
            await msg.edit_text("Could not extract any direct URLs.")
            return

        await msg.edit_text(f"Uploading {len(direct_urls)} URLs...")
        content = "\n".join(direct_urls)
        result = await upload_to_paste(content, expiry_days=1, service="pb")
        if not result['success']:
            logger.warning("[VG] pb upload failed, trying shz")
            result = await upload_to_paste(content, expiry_days=1, service="shz")

        if result['success']:
            logger.info("[VG] uploaded → %s", result['url'])
            await msg.edit_text(
                f"`{thread_title}`\n\nImages: {len(direct_urls)}/{total}\nExpires: 24h\n\nLink: `{result['url']}`",
                parse_mode=ParseMode.MARKDOWN
            )
        else:
            await msg.edit_text(f"Upload failed: {result.get('error')}")
    except Exception as e:
        logger.error("[VG] sgen error: %s", e)
        await msg.edit_text(f"Error: {e}")


# ------------------------------------------------------------------ #
#  adultphotosets.best search  (/a command)
# ------------------------------------------------------------------ #

from core.scraper import AdultPhotoSetsScraper
from ..state import aps_search_sessions, aps_links


def _build_aps_text(query, all_results, msg_page, total_msg_pages, page_offsets):
    """Pack as many APS entries as fit within Telegram's limit."""
    start = page_offsets[msg_page - 1]
    header = f"APS Search: {query}\nPage {msg_page}/{total_msg_pages}\n\n"
    text = header
    idx = start
    while idx < len(all_results):
        r = all_results[idx]
        title = r['title']
        url = r['url']
        aps_id = hashlib.md5(url.encode()).hexdigest()[:6]
        aps_links[aps_id] = {'url': url, 'title': title}
        cat = f" [{r['category']}]" if r.get('category') else ''
        entry = f"{idx + 1}. {title}{cat}\n/aps{aps_id}\n\n"
        if len(text) + len(entry) > _TELEGRAM_LIMIT:
            break
        text += entry
        idx += 1
    return text.rstrip(), idx


def _compute_aps_offsets(all_results, query):
    """Compute where each message page starts. Uses worst-case header for stable offsets."""
    HEADER_TEMPLATE = f"APS Search: {query}\nPage 99/99\n\n"
    offsets = [0]
    idx = 0
    while idx < len(all_results):
        text = HEADER_TEMPLATE
        while idx < len(all_results):
            r = all_results[idx]
            title = r['title']
            url = r['url']
            aps_id = hashlib.md5(url.encode()).hexdigest()[:6]
            cat = f" [{r['category']}]" if r.get('category') else ''
            entry = f"{idx + 1}. {title}{cat}\n/aps{aps_id}\n\n"
            if len(text) + len(entry) > _TELEGRAM_LIMIT:
                break
            text += entry
            idx += 1
        if idx < len(all_results):
            offsets.append(idx)
    return offsets


async def aps_search_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query_text = ' '.join(context.args).strip() if context.args else ''
    if not query_text:
        await update.message.reply_text("Usage: /a <query>\nExample: /a blake blossom")
        return

    user = update.effective_user.username or update.effective_user.id
    logger.info("[APS] search '%s' by %s", query_text, user)
    msg = await update.message.reply_text(f"Searching APS: {query_text}...")
    try:
        scraper = AdultPhotoSetsScraper()
        all_results = await asyncio.to_thread(scraper.search_all, query_text)
        if not all_results:
            logger.info("[APS] no results for '%s'", query_text)
            await msg.edit_text(f"No results for: {query_text}")
            return

        search_key = hashlib.md5(query_text.lower().encode()).hexdigest()[:8]
        offsets = _compute_aps_offsets(all_results, query_text)
        total_msg_pages = max(1, len(offsets))
        logger.info("[APS] '%s' → %d results, %d msg pages", query_text, len(all_results), total_msg_pages)

        sess = {
            'query': query_text,
            'results': all_results,
            'page_offsets': offsets,
            'total_msg_pages': total_msg_pages,
        }
        aps_search_sessions[search_key] = sess

        text, _ = _build_aps_text(query_text, all_results, 1, sess['total_msg_pages'], offsets)
        keyboard = _build_aps_keyboard(search_key, 1, sess['total_msg_pages'])
        await msg.edit_text(text, reply_markup=keyboard, disable_web_page_preview=True)
    except Exception as e:
        logger.error("[APS] search error for '%s': %s", query_text, e)
        await msg.edit_text(f"Search failed: {e}")


async def handle_aps_search_page(query, search_key: str, page: int):
    if search_key not in aps_search_sessions:
        await query.answer("Session expired, run /a again")
        return
    sess = aps_search_sessions[search_key]
    logger.debug("[APS] page nav → %d/%d (key=%s)", page, sess['total_msg_pages'], search_key)
    try:
        offsets = sess['page_offsets']
        if page - 1 >= len(offsets):
            await query.answer("No results on this page")
            return
        text, _ = _build_aps_text(sess['query'], sess['results'], page, sess['total_msg_pages'], offsets)
        keyboard = _build_aps_keyboard(search_key, page, sess['total_msg_pages'])
        await query.edit_message_text(text, reply_markup=keyboard, disable_web_page_preview=True)
    except Exception as e:
        logger.error("[APS] page nav error (page=%d): %s", page, e)
        try:
            await query.answer(f"Error: {str(e)[:50]}")
        except Exception:
            pass


async def handle_aps_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /aps<id> — fetch post links and upload."""
    text = update.message.text.strip()
    aps_id = text.replace('/aps', '')
    if aps_id not in aps_links:
        await update.message.reply_text("Invalid or expired ID. Run /a again.")
        return

    post_info = aps_links[aps_id]
    post_url = post_info['url']
    post_title = post_info['title']
    user = update.effective_user.username or update.effective_user.id
    logger.info("[APS] /aps%s → '%s' by %s", aps_id, post_title[:60], user)
    msg = await update.message.reply_text("Fetching post links...")

    try:
        scraper = AdultPhotoSetsScraper()
        links = await asyncio.to_thread(scraper.get_post_links, post_url)
        if not links:
            await msg.edit_text("No image links found in this post.")
            return

        total = len(links)
        logger.info("[APS] post has %d image host links", total)
        await msg.edit_text(f"Extracting {total} images...")

        from core import ViperGirlsDownloader
        downloader = ViperGirlsDownloader()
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
                        await msg.edit_text(f"Extracting: {completed}/{total}")
                    except Exception:
                        pass

        direct_urls = [url_results[i] for i in sorted(url_results)]
        logger.info("[APS] extracted %d/%d direct URLs", len(direct_urls), total)
        if not direct_urls:
            await msg.edit_text("Could not extract any direct URLs.")
            return

        await msg.edit_text(f"Uploading {len(direct_urls)} URLs...")
        from core.uploader import upload_to_paste
        content = "\n".join(direct_urls)
        result = await upload_to_paste(content, expiry_days=1, service="pb")
        if not result['success']:
            logger.warning("[APS] pb upload failed, trying shz")
            result = await upload_to_paste(content, expiry_days=1, service="shz")

        if result['success']:
            logger.info("[APS] uploaded → %s", result['url'])
            from telegram.constants import ParseMode
            await msg.edit_text(
                f"`{post_title}`\n\nImages: {len(direct_urls)}/{total}\nExpires: 24h\n\nLink: `{result['url']}`",
                parse_mode=ParseMode.MARKDOWN
            )
        else:
            await msg.edit_text(f"Upload failed: {result.get('error')}")
    except Exception as e:
        logger.error("[APS] extract error: %s", e)
        await msg.edit_text(f"Error: {e}")


def _build_aps_keyboard(search_key, page, total_pages):
    buttons = []
    if page > 1:
        buttons.append(InlineKeyboardButton("◀ Prev", callback_data=f"aps_{search_key}_{page-1}"))
    buttons.append(InlineKeyboardButton(f"{page}/{total_pages}", callback_data="noop"))
    if page < total_pages:
        buttons.append(InlineKeyboardButton("Next ▶", callback_data=f"aps_{search_key}_{page+1}"))
    return InlineKeyboardMarkup([buttons]) if buttons else None
