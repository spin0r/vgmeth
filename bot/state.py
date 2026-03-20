"""Shared in-memory state for the bot."""

# thread_id -> {url, pages, total_website_pages}
stored_threads = {}

# gen_id -> (thread_id, global_post_index)
post_links = {}

# search_key -> {query, searchid, total_pages, per_page}
search_sessions = {}

# sgen_id -> thread_url
sgen_links = {}

# aps_search_key -> {query, page, total_pages}
aps_search_sessions = {}

# aps_id -> post_url  (adultphotosets.best post page)
aps_links = {}

# user_id -> BotSession
user_sessions = {}
