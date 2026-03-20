"""Shared utilities and message builders."""
import hashlib
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from .state import sgen_links


def generate_thread_id(url: str) -> str:
    return hashlib.md5(url.encode()).hexdigest()[:8]


def generate_post_id(thread_id: str, post_index: int) -> str:
    return hashlib.md5(f"{thread_id}_{post_index}".encode()).hexdigest()[:6]


def build_search_text(query, results, page, total_pages, per_page):
    offset = (page - 1) * per_page
    header = f"Search: {query}\nPage {page}/{total_pages}\n\n"
    entries = []
    for idx, r in enumerate(results, offset + 1):
        prefix = f"[{r['prefix']}] " if r.get('prefix') else ''
        title = (prefix + r['title'])[:90]
        url = r['url']
        sgen_id = hashlib.md5(url.encode()).hexdigest()[:6]
        sgen_links[sgen_id] = url
        entries.append(f"{idx}. {title}\n/sgen{sgen_id}")

    # Build text without exceeding Telegram's 4096 limit
    text = header
    shown = 0
    for entry in entries:
        chunk = entry + "\n\n"
        if len(text) + len(chunk) > 4000:
            remaining = len(entries) - shown
            text += f"...and {remaining} more (use Next to see all)"
            break
        text += chunk
        shown += 1
    return text


def build_search_keyboard(search_key, page, total_pages):
    # Clamp — never show Next if we're at or past the last page
    at_last = page >= total_pages
    buttons = []
    if page > 1:
        buttons.append(InlineKeyboardButton("◀ Prev", callback_data=f"srch_{search_key}_{page-1}"))
    buttons.append(InlineKeyboardButton(f"{page}/{total_pages}", callback_data="noop"))
    if not at_last:
        buttons.append(InlineKeyboardButton("Next ▶", callback_data=f"srch_{search_key}_{page+1}"))
    return InlineKeyboardMarkup([buttons]) if buttons else None
