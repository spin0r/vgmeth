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

function getVgDateStr(r) {
  if (r.timestamp) {
    const d = new Date(r.timestamp * 1000);
    const day = String(d.getDate()).padStart(2, '0');
    const month = String(d.getMonth() + 1).padStart(2, '0');
    const year = d.getFullYear();
    return ` [${day}/${month}/${year}]`;
  } else if (r.dateText) {
    const m = r.dateText.match(/(\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]+\s+\d{4})/);
    if (m) return ` [${m[1]}]`;
  }
  return "";
}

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
    const dateStr = getVgDateStr(r);
    const entry = `${idx + 1}. ${title}${dateStr}\n/sgen${sgenId}\n\n`;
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
    const pageStart = idx;
    while (idx < allResults.length) {
      const r = allResults[idx];
      const prefix = r.prefix ? `[${r.prefix}] ` : "";
      const sgenId = md5(r.url).slice(0, 6);
      const dateStr = getVgDateStr(r);
      const entry = `${idx + 1}. ${prefix}${r.title}${dateStr}\n/sgen${sgenId}\n\n`;
      if (text.length + entry.length > TELEGRAM_LIMIT) break;
      text += entry;
      idx++;
    }
    // Add offset for next page if there are more results and we processed at least one item
    if (idx < allResults.length) {
      offsets.push(idx);
    }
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
    // Search sequentially with mandatory 16s flood-control delays between each!
    const targetForums = [302, 303, 304];
    const allResults = [];
    const sleep = (ms) => new Promise(r => setTimeout(r, ms));

    for (let i = 0; i < targetForums.length; i++) {
      if (i > 0) {
        await ctx.telegram.editMessageText(
          msg.chat.id,
          msg.message_id,
          null,
          `Searching forum ${targetForums[i]}... (Waiting 16s for flood limit)`,
        );
        await sleep(16000);
      } else {
        await ctx.telegram.editMessageText(
          msg.chat.id,
          msg.message_id,
          null,
          `Searching forum ${targetForums[i]}...`,
        );
      }

      const [res, searchid, totalPages, perPage] = await downloader.searchForum(queryText, [targetForums[i]]);
      if (res.length) allResults.push(...res);

      for (let apiPage = 2; apiPage <= totalPages; apiPage++) {
        try {
          const [more] = await downloader.searchForumPage(searchid, apiPage, perPage);
          if (more.length) allResults.push(...more);
        } catch {
          break;
        }
      }
    }

    if (!allResults.length) {
      return ctx.telegram.editMessageText(
        msg.chat.id,
        msg.message_id,
        null,
        `No results for: ${queryText}`,
      );
    }



    // Sort all results by timestamp (newest first)
    allResults.sort((a, b) => (b.timestamp || 0) - (a.timestamp || 0));

    // Pre-populate sgenLinks for ALL results so IDs never appear expired
    for (const r of allResults) {
      const prefix = r.prefix ? `[${r.prefix}] ` : "";
      const title = prefix + r.title;
      const sId = md5(r.url).slice(0, 6);
      sgenLinks.set(sId, { url: r.url, title });
    }

    // Save all results strictly in a .txt file alongside the JSON
    const fs = require("fs");
    const path = require("path");
    const safeQuery = queryText.replace(/[^a-zA-Z0-9]/g, "_");
    const txtPath = path.join(__dirname, "..", "..", "..", "data", `search_vg_${safeQuery}.txt`);
    let rawOutput = `VG Search: ${queryText}\nTotal Unique Results: ${allResults.length}\n\n`;
    allResults.forEach((r, idx) => {
      const prefix = r.prefix ? `[${r.prefix}] ` : "";
      const sId = md5(r.url).slice(0, 6);
      rawOutput += `${idx + 1}. ${prefix}${r.title}${getVgDateStr(r)}\nID: /sgen${sId}\nURL: ${r.url}\n\n`;
    });
    fs.writeFileSync(txtPath, rawOutput, "utf8");

    const searchKey = md5(queryText).slice(0, 8);
    const offsets = computeOffsets(allResults, queryText);
    const totalMsgPages = Math.max(1, offsets.length);

    const sess = {
      query: queryText,
      searchid: null,
      api_total_pages: 1,
      per_page: 50,
      next_api_page: 2,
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
    const pageStart = idx;
    while (idx < allResults.length) {
      const r = allResults[idx];
      const apsId = md5(r.url).slice(0, 6);
      const cat = r.category ? ` [${r.category}]` : "";
      const entry = `${idx + 1}. ${r.title}${cat}\n/aps${apsId}\n\n`;
      if (text.length + entry.length > TELEGRAM_LIMIT) break;
      text += entry;
      idx++;
    }
    // Add offset for next page if there are more results
    if (idx < allResults.length) {
      offsets.push(idx);
    }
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

    // Save all results strictly in a .txt file alongside the JSON
    const fs = require("fs");
    const path = require("path");
    const safeQuery = queryText.replace(/[^a-zA-Z0-9]/g, "_");
    const txtPath = path.join(__dirname, "..", "..", "..", "data", `search_aps_${safeQuery}.txt`);
    let rawOutput = `APS Search: ${queryText}\nTotal Unique Results: ${allResults.length}\n\n`;
    allResults.forEach((r, idx) => {
      const cat = r.category ? ` [${r.category}]` : "";
      const aId = md5(r.url).slice(0, 6);
      rawOutput += `${idx + 1}. ${r.title}${cat}\nID: /aps${aId}\nURL: ${r.url}\n\n`;
    });
    fs.writeFileSync(txtPath, rawOutput, "utf8");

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
