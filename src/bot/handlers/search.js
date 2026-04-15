"use strict";

const crypto = require("crypto");
const { Markup } = require("telegraf");
const {
  ViperGirlsDownloader,
  AdultPhotoSetsScraper,
} = require("../../core/scraper");
const {
  searchSessions,
  sgenLinks,
  apsSearchSessions,
  apsLinks,
} = require("../state");
const { buildSearchKeyboard } = require("../utils");
const { extractAndUpload } = require("./thread");

const TELEGRAM_LIMIT = 4096;

function md5(str) {
  return crypto.createHash("md5").update(str).digest("hex");
}

// ------------------------------------------------------------------ //
//  VG Search helpers
// ------------------------------------------------------------------ //

function buildVgText(query, allResults, msgPage, totalMsgPages, pageOffsets) {
  const start = pageOffsets[msgPage - 1];
  const header = `Search: ${query}\nPage ${msgPage}/${totalMsgPages}\n\n`;
  let text = header;
  let idx = start;
  while (idx < allResults.length) {
    const r = allResults[idx];
    const prefix = r.prefix ? `[${r.prefix}] ` : "";
    const title = prefix + r.title;
    const sgenId = md5(r.url).slice(0, 6);
    sgenLinks.set(sgenId, { url: r.url, title });
    const entry = `${idx + 1}. ${title}\n/sgen${sgenId}\n\n`;
    if (text.length + entry.length > TELEGRAM_LIMIT) break;
    text += entry;
    idx++;
  }
  return [text.trimEnd(), idx];
}

function computeOffsets(allResults, query) {
  const HEADER = `Search: ${query}\nPage 99/99\n\n`;
  const offsets = [0];
  let idx = 0;
  while (idx < allResults.length) {
    let text = HEADER;
    while (idx < allResults.length) {
      const r = allResults[idx];
      const prefix = r.prefix ? `[${r.prefix}] ` : "";
      const sgenId = md5(r.url).slice(0, 6);
      const entry = `${idx + 1}. ${prefix}${r.title}\n/sgen${sgenId}\n\n`;
      if (text.length + entry.length > TELEGRAM_LIMIT) break;
      text += entry;
      idx++;
    }
    if (idx < allResults.length) offsets.push(idx);
  }
  return offsets;
}

async function searchCommand(ctx) {
  const queryText = ctx.message.text.split(" ").slice(1).join(" ").trim();
  if (!queryText)
    return ctx.reply("Usage: /v <query>\nExample: /v blake blossom");

  const msg = await ctx.reply(`Searching: ${queryText}...`);
  try {
    const downloader = new ViperGirlsDownloader();
    const [results, searchid, totalPages, perPage] =
      await downloader.searchForum(queryText, 304);
    if (!results.length) {
      return ctx.telegram.editMessageText(
        msg.chat.id,
        msg.message_id,
        null,
        `No results for: ${queryText}`,
      );
    }

    const allResults = [...results];
    for (let apiPage = 2; apiPage <= totalPages; apiPage++) {
      try {
        const [more] = await downloader.searchForumPage(
          searchid,
          apiPage,
          perPage,
        );
        if (more.length) allResults.push(...more);
      } catch {
        break;
      }
    }

    // Pre-populate sgenLinks for ALL results so IDs never appear expired
    for (const r of allResults) {
      const prefix = r.prefix ? `[${r.prefix}] ` : "";
      const title = prefix + r.title;
      const sId = md5(r.url).slice(0, 6);
      sgenLinks.set(sId, { url: r.url, title });
    }

    const searchKey = md5(queryText).slice(0, 8);
    const offsets = computeOffsets(allResults, queryText);
    const totalMsgPages = Math.max(1, offsets.length);

    const sess = {
      query: queryText,
      searchid,
      api_total_pages: totalPages,
      per_page: perPage,
      next_api_page: totalPages + 1,
      has_more: false,
      fetching: false,
      results: allResults,
      page_offsets: offsets,
      total_msg_pages: totalMsgPages,
    };
    searchSessions.set(searchKey, sess);

    const [text] = buildVgText(
      queryText,
      allResults,
      1,
      totalMsgPages,
      offsets,
    );
    const keyboard = buildSearchKeyboard(searchKey, 1, totalMsgPages);
    await ctx.telegram.editMessageText(
      msg.chat.id,
      msg.message_id,
      null,
      text,
      {
        reply_markup: keyboard?.reply_markup,
        disable_web_page_preview: true,
      },
    );
  } catch (e) {
    await ctx.telegram.editMessageText(
      msg.chat.id,
      msg.message_id,
      null,
      `Search failed: ${e.message}`,
    );
  }
}

async function handleSearchPage(ctx, searchKey, page) {
  if (!searchSessions.has(searchKey)) {
    return ctx.answerCbQuery("Session expired, run /v again");
  }
  const sess = searchSessions.get(searchKey);
  const offsets = sess.page_offsets;
  if (page - 1 >= offsets.length)
    return ctx.answerCbQuery("No results on this page");

  try {
    const [text] = buildVgText(
      sess.query,
      sess.results,
      page,
      sess.total_msg_pages,
      offsets,
    );
    const keyboard = buildSearchKeyboard(searchKey, page, sess.total_msg_pages);
    await ctx.editMessageText(text, {
      reply_markup: keyboard?.reply_markup,
      disable_web_page_preview: true,
    });
  } catch (e) {
    try {
      await ctx.answerCbQuery(`Error: ${e.message.slice(0, 50)}`);
    } catch {}
  }
}

async function handleSgenCommand(ctx) {
  // Use the regex capture group — ctx.message.text may contain @BotName suffix
  const sgenId =
    (ctx.match && ctx.match[1]) ||
    ctx.message.text
      .trim()
      .replace(/^\/sgen/, "")
      .replace(/@\S+/, "")
      .trim();

  if (!sgenLinks.has(sgenId)) {
    // Fallback: try to recover from stored search sessions
    for (const sess of searchSessions.values()) {
      for (const r of sess.results) {
        const prefix = r.prefix ? `[${r.prefix}] ` : "";
        const title = prefix + r.title;
        const id = md5(r.url).slice(0, 6);
        if (id === sgenId) {
          sgenLinks.set(id, { url: r.url, title });
          break;
        }
      }
      if (sgenLinks.has(sgenId)) break;
    }
  }

  if (!sgenLinks.has(sgenId)) {
    return ctx.reply("Invalid or expired sgen ID. Run /v again.");
  }

  const { url: threadUrl, title: threadTitle } = sgenLinks.get(sgenId);
  const msg = await ctx.reply("Fetching thread...");

  try {
    const downloader = new ViperGirlsDownloader();
    const [pagesData] = await downloader.scrapeThread(threadUrl, null, null);
    if (!pagesData.length) {
      return ctx.telegram.editMessageText(
        msg.chat.id,
        msg.message_id,
        null,
        "No image posts found in this thread.",
      );
    }

    const allLinks = pagesData.flatMap((pd) =>
      pd.posts.flatMap((p) => p.links),
    );
    await ctx.telegram.editMessageText(
      msg.chat.id,
      msg.message_id,
      null,
      `Extracting ${allLinks.length} images...`,
    );
    await extractAndUpload(
      ctx,
      msg,
      allLinks,
      downloader,
      threadTitle,
      threadUrl,
    );
  } catch (e) {
    await ctx.telegram.editMessageText(
      msg.chat.id,
      msg.message_id,
      null,
      `Error: ${e.message}`,
    );
  }
}

// ------------------------------------------------------------------ //
//  APS Search helpers
// ------------------------------------------------------------------ //

function buildApsText(query, allResults, msgPage, totalMsgPages, pageOffsets) {
  const start = pageOffsets[msgPage - 1];
  const header = `APS Search: ${query}\nPage ${msgPage}/${totalMsgPages}\n\n`;
  let text = header;
  let idx = start;
  while (idx < allResults.length) {
    const r = allResults[idx];
    const apsId = md5(r.url).slice(0, 6);
    apsLinks.set(apsId, { url: r.url, title: r.title });
    const cat = r.category ? ` [${r.category}]` : "";
    const entry = `${idx + 1}. ${r.title}${cat}\n/aps${apsId}\n\n`;
    if (text.length + entry.length > TELEGRAM_LIMIT) break;
    text += entry;
    idx++;
  }
  return [text.trimEnd(), idx];
}

function computeApsOffsets(allResults, query) {
  const HEADER = `APS Search: ${query}\nPage 99/99\n\n`;
  const offsets = [0];
  let idx = 0;
  while (idx < allResults.length) {
    let text = HEADER;
    while (idx < allResults.length) {
      const r = allResults[idx];
      const apsId = md5(r.url).slice(0, 6);
      const cat = r.category ? ` [${r.category}]` : "";
      const entry = `${idx + 1}. ${r.title}${cat}\n/aps${apsId}\n\n`;
      if (text.length + entry.length > TELEGRAM_LIMIT) break;
      text += entry;
      idx++;
    }
    if (idx < allResults.length) offsets.push(idx);
  }
  return offsets;
}

function buildApsKeyboard(searchKey, page, totalPages) {
  const buttons = [];
  if (page > 1)
    buttons.push(
      Markup.button.callback("◀ Prev", `aps_${searchKey}_${page - 1}`),
    );
  buttons.push(Markup.button.callback(`${page}/${totalPages}`, "noop"));
  if (page < totalPages)
    buttons.push(
      Markup.button.callback("Next ▶", `aps_${searchKey}_${page + 1}`),
    );
  buttons.push(Markup.button.callback("🔄", `aps_ref_${searchKey}_${page}`));
  return buttons.length ? Markup.inlineKeyboard([buttons]) : null;
}

async function apsSearchCommand(ctx) {
  const queryText = ctx.message.text.split(" ").slice(1).join(" ").trim();
  if (!queryText)
    return ctx.reply(
      "Usage: /a <query or URL>\nExample: /a blake blossom\nOr: /a https://adultphotosets.best/tags/Eve%20Sweet/",
    );

  const msg = await ctx.reply(`Searching APS: ${queryText}...`);
  try {
    const scraper = new AdultPhotoSetsScraper();
    let allResults;

    // Check if input is a tag URL
    if (queryText.includes("adultphotosets.best/tags/")) {
      // Scrape directly from the URL
      await ctx.telegram.editMessageText(
        msg.chat.id,
        msg.message_id,
        null,
        `Fetching from URL...`,
      );
      allResults = await scraper.getTagResultsFromUrl(queryText);
    } else {
      // Regular search
      allResults = await scraper.searchAll(queryText);
    }

    if (!allResults.length) {
      return ctx.telegram.editMessageText(
        msg.chat.id,
        msg.message_id,
        null,
        `No results for: ${queryText}`,
      );
    }

    // Pre-populate apsLinks for ALL results so IDs never appear expired
    for (const r of allResults) {
      const aId = md5(r.url).slice(0, 6);
      apsLinks.set(aId, { url: r.url, title: r.title });
    }

    const searchKey = md5(queryText.toLowerCase()).slice(0, 8);
    const offsets = computeApsOffsets(allResults, queryText);
    const totalMsgPages = Math.max(1, offsets.length);

    apsSearchSessions.set(searchKey, {
      query: queryText,
      results: allResults,
      page_offsets: offsets,
      total_msg_pages: totalMsgPages,
    });

    const [text] = buildApsText(
      queryText,
      allResults,
      1,
      totalMsgPages,
      offsets,
    );
    const keyboard = buildApsKeyboard(searchKey, 1, totalMsgPages);
    await ctx.telegram.editMessageText(
      msg.chat.id,
      msg.message_id,
      null,
      text,
      {
        reply_markup: keyboard?.reply_markup,
        disable_web_page_preview: true,
      },
    );
  } catch (e) {
    await ctx.telegram.editMessageText(
      msg.chat.id,
      msg.message_id,
      null,
      `Search failed: ${e.message}`,
    );
  }
}

async function handleApsSearchPage(ctx, searchKey, page) {
  if (!apsSearchSessions.has(searchKey)) {
    return ctx.answerCbQuery("Session expired, run /a again");
  }
  const sess = apsSearchSessions.get(searchKey);
  const offsets = sess.page_offsets;
  if (page - 1 >= offsets.length)
    return ctx.answerCbQuery("No results on this page");

  try {
    const [text] = buildApsText(
      sess.query,
      sess.results,
      page,
      sess.total_msg_pages,
      offsets,
    );
    const keyboard = buildApsKeyboard(searchKey, page, sess.total_msg_pages);
    await ctx.editMessageText(text, {
      reply_markup: keyboard?.reply_markup,
      disable_web_page_preview: true,
    });
  } catch (e) {
    try {
      await ctx.answerCbQuery(`Error: ${e.message.slice(0, 50)}`);
    } catch {}
  }
}

async function handleApsCommand(ctx) {
  const apsId =
    (ctx.match && ctx.match[1]) ||
    ctx.message.text
      .trim()
      .replace(/^\/aps/, "")
      .replace(/@\S+/, "")
      .trim();

  if (!apsLinks.has(apsId)) {
    // Fallback: try to recover from stored APS sessions
    for (const sess of apsSearchSessions.values()) {
      for (const r of sess.results) {
        const id = md5(r.url).slice(0, 6);
        if (id === apsId) {
          apsLinks.set(id, { url: r.url, title: r.title });
          break;
        }
      }
      if (apsLinks.has(apsId)) break;
    }
  }

  if (!apsLinks.has(apsId)) {
    return ctx.reply("Invalid or expired ID. Run /a again.");
  }

  const { url: postUrl, title: postTitle } = apsLinks.get(apsId);
  const msg = await ctx.reply("Fetching post links...");

  try {
    const scraper = new AdultPhotoSetsScraper();
    const links = await scraper.getPostLinks(postUrl);
    if (!links.length) {
      return ctx.telegram.editMessageText(
        msg.chat.id,
        msg.message_id,
        null,
        "No image links found in this post.",
      );
    }

    await ctx.telegram.editMessageText(
      msg.chat.id,
      msg.message_id,
      null,
      `Extracting ${links.length} images...`,
    );
    const { ViperGirlsDownloader } = require("../../core/scraper");
    await extractAndUpload(
      ctx,
      msg,
      links,
      new ViperGirlsDownloader(),
      postTitle,
      postUrl,
    );
  } catch (e) {
    await ctx.telegram.editMessageText(
      msg.chat.id,
      msg.message_id,
      null,
      `Error: ${e.message}`,
    );
  }
}

async function handleSearchRefresh(ctx, searchKey, page) {
  if (!searchSessions.has(searchKey)) {
    return ctx.answerCbQuery("Session expired, run /v again");
  }
  const sess = searchSessions.get(searchKey);

  // Re-populate ALL sgenLinks from stored results
  for (const r of sess.results) {
    const prefix = r.prefix ? `[${r.prefix}] ` : "";
    const title = prefix + r.title;
    const sId = md5(r.url).slice(0, 6);
    sgenLinks.set(sId, { url: r.url, title });
  }

  const offsets = sess.page_offsets;
  const safePage = Math.min(page, sess.total_msg_pages);

  try {
    const [text] = buildVgText(
      sess.query,
      sess.results,
      safePage,
      sess.total_msg_pages,
      offsets,
    );
    const keyboard = buildSearchKeyboard(
      searchKey,
      safePage,
      sess.total_msg_pages,
    );
    await ctx.editMessageText(text, {
      reply_markup: keyboard?.reply_markup,
      disable_web_page_preview: true,
    });
    await ctx.answerCbQuery("✅ Refreshed");
  } catch (e) {
    try {
      await ctx.answerCbQuery(`Error: ${e.message.slice(0, 50)}`);
    } catch {}
  }
}

async function handleApsSearchRefresh(ctx, searchKey, page) {
  if (!apsSearchSessions.has(searchKey)) {
    return ctx.answerCbQuery("Session expired, run /a again");
  }
  const sess = apsSearchSessions.get(searchKey);

  // Re-populate ALL apsLinks from stored results
  for (const r of sess.results) {
    const aId = md5(r.url).slice(0, 6);
    apsLinks.set(aId, { url: r.url, title: r.title });
  }

  const offsets = sess.page_offsets;
  const safePage = Math.min(page, sess.total_msg_pages);

  try {
    const [text] = buildApsText(
      sess.query,
      sess.results,
      safePage,
      sess.total_msg_pages,
      offsets,
    );
    const keyboard = buildApsKeyboard(
      searchKey,
      safePage,
      sess.total_msg_pages,
    );
    await ctx.editMessageText(text, {
      reply_markup: keyboard?.reply_markup,
      disable_web_page_preview: true,
    });
    await ctx.answerCbQuery("✅ Refreshed");
  } catch (e) {
    try {
      await ctx.answerCbQuery(`Error: ${e.message.slice(0, 50)}`);
    } catch {}
  }
}

module.exports = {
  searchCommand,
  handleSearchPage,
  handleSearchRefresh,
  handleSgenCommand,
  apsSearchCommand,
  handleApsSearchPage,
  handleApsSearchRefresh,
  handleApsCommand,
};
