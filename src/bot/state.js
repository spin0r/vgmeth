"use strict";

const fs = require("fs");
const path = require("path");

// ---- Persistent Map (JSON-backed, survives restarts) ---- //

const DATA_DIR = path.join(__dirname, "..", "..", "data");

class PersistentMap extends Map {
  constructor(filename) {
    super();
    this._file = path.join(DATA_DIR, filename);
    this._saveTimer = null;
    this._load();
  }

  _load() {
    try {
      if (!fs.existsSync(DATA_DIR)) fs.mkdirSync(DATA_DIR, { recursive: true });
      if (fs.existsSync(this._file)) {
        const raw = fs.readFileSync(this._file, "utf8");
        const entries = JSON.parse(raw);
        for (const [k, v] of entries) super.set(k, v);
        console.log(`[State] Loaded ${this.size} entries from ${path.basename(this._file)}`);
      }
    } catch (e) {
      console.warn(`[State] Failed to load ${path.basename(this._file)}: ${e.message}`);
    }
  }

  _scheduleSave() {
    if (this._saveTimer) return;
    this._saveTimer = setTimeout(() => {
      this._saveTimer = null;
      try {
        if (!fs.existsSync(DATA_DIR)) fs.mkdirSync(DATA_DIR, { recursive: true });
        fs.writeFileSync(this._file, JSON.stringify([...this.entries()]), "utf8");
      } catch (e) {
        console.warn(`[State] Failed to save ${path.basename(this._file)}: ${e.message}`);
      }
    }, 2000); // debounce 2s
  }

  set(key, value) {
    super.set(key, value);
    this._scheduleSave();
    return this;
  }

  delete(key) {
    const result = super.delete(key);
    if (result) this._scheduleSave();
    return result;
  }

  clear() {
    super.clear();
    this._scheduleSave();
  }
}

// ---- In-memory Maps (transient session data) ---- //

// thread_id -> { url, pages, total_website_pages }
const storedThreads = new Map();

// gen_id -> [thread_id, global_post_index]
const postLinks = new Map();

// search_key -> { query, searchid, api_total_pages, per_page, results, page_offsets, total_msg_pages, has_more, fetching, next_api_page }
const searchSessions = new Map();

// aps_search_key -> { query, results, page_offsets, total_msg_pages }
const apsSearchSessions = new Map();

// user_id -> { thread_url, thread_id, posts }
const userSessions = new Map();

// ---- Persistent Maps (survive restarts) ---- //

// sgen_id -> { url, title }
const sgenLinks = new PersistentMap("sgen_links.json");

// aps_id -> { url, title }
const apsLinks = new PersistentMap("aps_links.json");

module.exports = {
  storedThreads,
  postLinks,
  searchSessions,
  sgenLinks,
  apsSearchSessions,
  apsLinks,
  userSessions,
};
