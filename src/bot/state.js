"use strict";

// thread_id -> { url, pages, total_website_pages }
const storedThreads = new Map();

// gen_id -> [thread_id, global_post_index]
const postLinks = new Map();

// search_key -> { query, searchid, api_total_pages, per_page, results, page_offsets, total_msg_pages, has_more, fetching, next_api_page }
const searchSessions = new Map();

// sgen_id -> { url, title }
const sgenLinks = new Map();

// aps_search_key -> { query, results, page_offsets, total_msg_pages }
const apsSearchSessions = new Map();

// aps_id -> { url, title }
const apsLinks = new Map();

// user_id -> { thread_url, thread_id, posts }
const userSessions = new Map();

module.exports = {
  storedThreads,
  postLinks,
  searchSessions,
  sgenLinks,
  apsSearchSessions,
  apsLinks,
  userSessions,
};
