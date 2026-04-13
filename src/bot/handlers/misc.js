"use strict";

const { storedThreads } = require("../state");
const { showThreadPosts } = require("./thread");
const { handleSearchPage, handleSearchRefresh, handleApsSearchPage, handleApsSearchRefresh } = require("./search");
const { extractAllPosts } = require("./thread");

async function start(ctx) {
  await ctx.reply(
    "ViperGirls Image Extractor Bot\n\n" +
      "Send me a ViperGirls thread URL and I'll generate direct links for each post.\n\n" +
      "Commands:\n" +
      "/start - Show this message\n" +
      "/help - Get help\n" +
      "/list - Show stored threads\n" +
      "/v <query> - Search ViperGirls Hardcore forum\n" +
      "/a <query> - Search AdultPhotoSets.best\n" +
      "/genxxxxxx - Extract & upload a post (7d expiry)\n" +
      "/imx <pb_url> - Rehost a paste of URLs to IMX\n\n" +
      "IMX Features:\n" +
      "• Send a photo to upload to IMX\n" +
      "• Send imx.to links to extract direct URLs\n\n" +
      "Just paste a thread URL to begin.",
  );
}

async function helpCommand(ctx) {
  await ctx.reply(
    "How to use:\n\n" +
      "1. Send a ViperGirls thread URL\n" +
      "2. I'll fetch all posts and show /genxxxxxx links\n" +
      "3. Tap any /genxxxxxx — extracts & uploads to paste\n" +
      "4. Get a link (expires 24h)\n\n" +
      "Or use /v <query> to search, then tap /sgenxxxxxx to extract directly.\n\n" +
      "IMX Upload:\n" +
      "• Send a photo → uploads to IMX\n" +
      "• Send imx.to/i/xxx links → extracts direct URLs\n" +
      "• /imx <pb_url> → rehosts image list on IMX\n\n" +
      "Supported image hosts:\n" +
      "imx.to · imagebam · pixhost · imgbox · vipr.im\n" +
      "postimg · imagetwist · turboimagehost · imgur",
  );
}

async function listThreads(ctx) {
  if (!storedThreads.size) return ctx.reply("No threads stored yet.");
  const lines = ["Stored threads:\n"];
  for (const [tid, data] of storedThreads) {
    const total = data.pages.reduce((s, p) => s + p.posts.length, 0);
    lines.push(`${tid} — ${total} posts\n${data.url.slice(0, 60)}\n`);
  }
  await ctx.reply(lines.join("\n"));
}

async function buttonCallback(ctx) {
  try {
    await ctx.answerCbQuery();
  } catch {}

  const data = ctx.callbackQuery.data;

  try {
    if (data === "noop") return;

    if (data.startsWith("aps_ref_")) {
      // aps_ref_<searchKey>_<page>
      const parts = data.split("_");
      if (parts.length === 4) {
        return Promise.race([
          handleApsSearchRefresh(ctx, parts[2], parseInt(parts[3])),
          new Promise((_, rej) =>
            setTimeout(() => rej(new Error("timeout")), 25000),
          ),
        ]);
      }
    } else if (data.startsWith("aps_")) {
      const parts = data.split("_");
      if (parts.length === 3) {
        return Promise.race([
          handleApsSearchPage(ctx, parts[1], parseInt(parts[2])),
          new Promise((_, rej) =>
            setTimeout(() => rej(new Error("timeout")), 25000),
          ),
        ]);
      }
    } else if (data.startsWith("srch_ref_")) {
      // srch_ref_<searchKey>_<page>
      const parts = data.split("_");
      if (parts.length === 4) {
        return Promise.race([
          handleSearchRefresh(ctx, parts[2], parseInt(parts[3])),
          new Promise((_, rej) =>
            setTimeout(() => rej(new Error("timeout")), 25000),
          ),
        ]);
      }
    } else if (data.startsWith("srch_")) {
      const parts = data.split("_");
      if (parts.length === 3) {
        return Promise.race([
          handleSearchPage(ctx, parts[1], parseInt(parts[2])),
          new Promise((_, rej) =>
            setTimeout(() => rej(new Error("timeout")), 25000),
          ),
        ]);
      }
    } else if (data.startsWith("thread_")) {
      // thread_<id>_page_<n>
      const parts = data.split("_");
      if (parts.length >= 4 && parts[2] === "page") {
        return showThreadPosts(ctx, parts[1], parseInt(parts[3]));
      }
    } else if (data.startsWith("refresh_")) {
      // refresh_<id>_page_<n>
      const parts = data.split("_");
      if (parts.length >= 4) {
        return showThreadPosts(ctx, parts[1], parseInt(parts[3]));
      }
    } else if (data.startsWith("extract_all_")) {
      return extractAllPosts(ctx, data.replace("extract_all_", ""));
    }
  } catch (e) {
    if (e.message === "timeout") {
      try {
        await ctx.answerCbQuery("Timed out, please try again");
      } catch {}
    } else {
      console.error("buttonCallback error:", e.message);
      try {
        await ctx.answerCbQuery("Something went wrong");
      } catch {}
    }
  }
}

module.exports = { start, helpCommand, listThreads, buttonCallback };
