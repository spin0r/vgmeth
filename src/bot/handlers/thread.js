"use strict";

const { Markup } = require("telegraf");
const { ViperGirlsDownloader } = require("../../core/scraper");
const { uploadToPaste } = require("../../core/uploader");
const { storedThreads, postLinks, userSessions } = require("../state");
const { generateThreadId, generatePostId } = require("../utils");

const CONCURRENCY = 15;

async function handleUrl(ctx) {
  const userId = ctx.from.id;
  const url = ctx.message.text.trim();

  if (!url.toLowerCase().includes("viper")) {
    return ctx.reply("Please send a valid ViperGirls thread URL");
  }

  const threadId = generateThreadId(url);

  if (storedThreads.has(threadId)) {
    await ctx.reply(`Thread already stored — ID: ${threadId}`);
    return showThreadPosts(ctx, threadId, 0);
  }

  userSessions.set(userId, { thread_url: url, thread_id: threadId, posts: [] });

  const msg = await ctx.reply("Fetching thread, please wait...");
  const progressData = { current: 0, total: 0, last: 0 };

  const downloader = new ViperGirlsDownloader();

  // Start scrape with progress updates
  const scrapePromise = downloader.scrapeThread(url, null, (cur, tot) => {
    progressData.current = cur;
    progressData.total = tot;
  });

  // Progress update loop
  const progressInterval = setInterval(async () => {
    if (progressData.total > 0 && progressData.current !== progressData.last) {
      try {
        await ctx.telegram.editMessageText(
          msg.chat.id,
          msg.message_id,
          null,
          `Fetching... page ${progressData.current}/${progressData.total}`,
        );
        progressData.last = progressData.current;
      } catch {}
    }
  }, 3000);

  let pagesData, totalWebsitePages;
  try {
    [pagesData, totalWebsitePages] = await scrapePromise;
  } catch (e) {
    clearInterval(progressInterval);
    await ctx.telegram.editMessageText(
      msg.chat.id,
      msg.message_id,
      null,
      `Error: ${e.message}`,
    );
    userSessions.delete(userId);
    return;
  }
  clearInterval(progressInterval);

  if (!pagesData || !pagesData.length) {
    await ctx.telegram.editMessageText(
      msg.chat.id,
      msg.message_id,
      null,
      "No posts with images found in this thread.",
    );
    userSessions.delete(userId);
    return;
  }

  const totalPosts = pagesData.reduce((s, p) => s + p.posts.length, 0);
  storedThreads.set(threadId, {
    url,
    pages: pagesData,
    total_website_pages: totalWebsitePages,
  });

  let idx = 0;
  for (const pageData of pagesData) {
    for (const _post of pageData.posts) {
      postLinks.set(generatePostId(threadId, idx), [threadId, idx]);
      idx++;
    }
  }

  await ctx.telegram.editMessageText(
    msg.chat.id,
    msg.message_id,
    null,
    `Found ${totalPosts} posts across ${totalWebsitePages} pages\nThread ID: ${threadId}`,
  );
  return showThreadPosts(ctx, threadId, 0);
}

async function showThreadPosts(ctx, threadId, page) {
  if (!storedThreads.has(threadId)) {
    if (ctx.callbackQuery) await ctx.answerCbQuery("Thread not found!");
    return;
  }

  const data = storedThreads.get(threadId);
  const { pages: pagesData, total_website_pages: totalWebsitePages } = data;

  if (page < 0 || page >= pagesData.length) {
    if (ctx.callbackQuery) await ctx.answerCbQuery("Invalid page!");
    return;
  }

  const cur = pagesData[page];
  const globalStart = pagesData
    .slice(0, page)
    .reduce((s, p) => s + p.posts.length, 0);
  const totalPosts = pagesData.reduce((s, p) => s + p.posts.length, 0);

  const lines = [
    `Thread: ${threadId}\nPage: ${cur.page_num}/${totalWebsitePages}\n`,
  ];
  for (let i = 0; i < cur.posts.length; i++) {
    const gidx = globalStart + i;
    const pid = generatePostId(threadId, gidx);
    const title = cur.posts[i].title || `Post ${gidx + 1}`;
    lines.push(
      `${gidx + 1}. ${title} (${cur.posts[i].count} images)\n/gen${pid}\n`,
    );
  }
  lines.push(`\nPage posts: ${cur.posts.length} | Total: ${totalPosts}`);
  const text = lines.join("\n");

  const nav = [];
  if (page > 0)
    nav.push(
      Markup.button.callback("◀", `thread_${threadId}_page_${page - 1}`),
    );
  nav.push(Markup.button.callback("↺", `refresh_${threadId}_page_${page}`));
  if (page < pagesData.length - 1)
    nav.push(
      Markup.button.callback("▶", `thread_${threadId}_page_${page + 1}`),
    );
  const keyboard = Markup.inlineKeyboard([
    nav,
    [Markup.button.callback("Extract All", `extract_all_${threadId}`)],
  ]);

  try {
    if (ctx.callbackQuery) {
      await ctx.editMessageText(text, keyboard);
    } else {
      await ctx.telegram.sendMessage(ctx.from.id, text, keyboard);
    }
  } catch (e) {
    console.error("showThreadPosts error:", e.message);
  }
}

async function handleGenCommand(ctx) {
  const postId = (ctx.match && ctx.match[1]) || ctx.message.text.trim().replace(/^\/gen/, "").replace(/@\S+/, "").trim();
  if (!postLinks.has(postId)) {
    return ctx.reply("Invalid post ID");
  }

  const [threadId, globalIdx] = postLinks.get(postId);
  const threadData = storedThreads.get(threadId);

  let post = null,
    cur = 0;
  outer: for (const pageData of threadData.pages) {
    for (const p of pageData.posts) {
      if (cur === globalIdx) {
        post = p;
        break outer;
      }
      cur++;
    }
  }

  if (!post) return ctx.reply("Post not found");

  const title = post.title || `Post #${globalIdx + 1}`;
  await ctx.reply(`\`${title}\``, { parse_mode: "Markdown" });
  const msg = await ctx.reply(`Extracting ${post.count} images...`);

  await extractAndUpload(
    ctx,
    msg,
    post.links,
    new ViperGirlsDownloader(),
    title,
  );
}

async function extractAllPosts(ctx, threadId) {
  if (!storedThreads.has(threadId)) {
    return ctx.editMessageText("Thread not found");
  }
  const allPosts = storedThreads.get(threadId).pages.flatMap((pd) => pd.posts);
  const allLinks = allPosts.flatMap((p) => p.links);
  await ctx.editMessageText(`Extracting all ${allLinks.length} images...`);
  await extractAndUpload(
    ctx,
    ctx.callbackQuery.message,
    allLinks,
    new ViperGirlsDownloader(),
  );
}

async function extractAndUpload(
  ctx,
  msg,
  links,
  downloader,
  title = null,
  sourceUrl = null,
) {
  const total = links.length;
  const urlResults = {};
  const hostCounts = {};
  let completed = 0;

  // Process in batches of CONCURRENCY
  const chunks = [];
  for (let i = 0; i < links.length; i += CONCURRENCY)
    chunks.push(links.slice(i, i + CONCURRENCY));

  for (const chunk of chunks) {
    const results = await Promise.allSettled(
      chunk.map((link, ci) =>
        downloader.extractor.extractDirectUrl(link).then((u) => {
          // Track which host was used
          if (u) {
            for (const host of require("../../core/hosts").IMAGE_HOSTS) {
              if (link.includes(host)) {
                hostCounts[host] = (hostCounts[host] || 0) + 1;
                break;
              }
            }
          }
          return { i: completed + ci, u };
        }),
      ),
    );
    for (const r of results) {
      if (r.status === "fulfilled" && r.value.u)
        urlResults[r.value.i] = r.value.u;
    }
    completed += chunk.length;
    try {
      await ctx.telegram.editMessageText(
        msg.chat.id,
        msg.message_id,
        null,
        `Extracting: ${completed}/${total}`,
      );
    } catch {}
  }

  const directUrls = Object.keys(urlResults)
    .map(Number)
    .sort((a, b) => a - b)
    .map((i) => urlResults[i]);

  // Build service list
  const services = Object.entries(hostCounts)
    .sort((a, b) => b[1] - a[1])
    .map(([host, count]) => {
      const shortName = host.split(".")[0];
      return count > 1 ? `${shortName}(${count})` : shortName;
    })
    .join(", ");

  if (!directUrls.length) {
    if (sourceUrl && title) {
      const titleLine = `\`${title}\`\n\n`;
      const serviceLine = services ? `Service: ${services}\n` : "";
      return ctx.telegram.editMessageText(
        msg.chat.id,
        msg.message_id,
        null,
        `${titleLine}Images: 0/${total}\nExpires: N/A\n${serviceLine}Source: \`${sourceUrl}\``,
        { parse_mode: "Markdown" },
      );
    }
    return ctx.telegram.editMessageText(
      msg.chat.id,
      msg.message_id,
      null,
      "Could not extract any URLs.",
    );
  }

  await ctx.telegram.editMessageText(
    msg.chat.id,
    msg.message_id,
    null,
    `Uploading ${directUrls.length} URLs...`,
  );
  const content = directUrls.join("\n");
  let result = await uploadToPaste(content, 7, "pb");
  if (!result.success) result = await uploadToPaste(content, 7, "shz");

  if (result.success) {
    const titleLine = title ? `\`${title}\`\n\n` : "";
    const serviceLine = services ? `Service: ${services}\n` : "";
    const sourceLine = sourceUrl ? `Source: \`${sourceUrl}\`\n` : "";
    const commands = title
      ? `\`\`\`\n/send ${title}\n/dl ${result.url}\`\`\``
      : `\`/dl ${result.url}\``;
      
    const topUrls = directUrls
      .slice(0, 5)
      .map((url) => url.replace(/_/g, "\\_").replace(/\*/g, "\\*"))
      .join("\n");
    const previewLine = topUrls ? `\n\n${topUrls}` : "";

    await ctx.telegram.editMessageText(
      msg.chat.id,
      msg.message_id,
      null,
      `${titleLine}Images: ${directUrls.length}/${total}\nExpires: 7 days\n${serviceLine}${sourceLine}\nLink: \`${result.url}\`\n\n${commands}${previewLine}`,
      { parse_mode: "Markdown", disable_web_page_preview: true },
    );
  } else {
    await ctx.telegram.editMessageText(
      msg.chat.id,
      msg.message_id,
      null,
      `Upload failed: ${result.error}\nSending directly...`,
    );
    for (let i = 0; i < directUrls.length; i += 50) {
      await ctx.telegram.sendMessage(
        msg.chat.id,
        directUrls.slice(i, i + 50).join("\n"),
      );
    }
  }
}

module.exports = {
  handleUrl,
  showThreadPosts,
  handleGenCommand,
  extractAllPosts,
  extractAndUpload,
};
