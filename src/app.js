"use strict";

const { Telegraf } = require("telegraf");
const {
  start,
  helpCommand,
  listThreads,
  buttonCallback,
} = require("./bot/handlers/misc");
const { handleUrl, handleGenCommand } = require("./bot/handlers/thread");
const {
  searchCommand,
  handleSgenCommand,
  apsSearchCommand,
  handleApsCommand,
} = require("./bot/handlers/search");
const {
  handleImxLinks,
  handlePbUrl,
  handlePhotoUpload,
} = require("./bot/handlers/imx");

function createBot(token) {
  const bot = new Telegraf(token);

  bot.command("start", start);
  bot.command("help", helpCommand);
  bot.command("list", listThreads);
  bot.command("v", searchCommand);
  bot.command("a", apsSearchCommand);
  bot.command("imx", handlePbUrl);

  // Dynamic /genXXXXXX, /sgenXXXXXX, /apsXXXXXX commands
  bot.hears(/^\/sgen([a-f0-9]{6})/, handleSgenCommand);
  bot.hears(/^\/aps([a-f0-9]{6})/, handleApsCommand);
  bot.hears(/^\/gen([a-f0-9]{6})/, handleGenCommand);

  // IMX-specific text handlers (must be before generic text handler)
  bot.hears(/imx\.to\/i\//, handleImxLinks);
  bot.hears(/pb\.dotrhelvetican\.workers\.dev/, handlePbUrl);

  // Plain text (thread URLs)
  bot.on("text", handleUrl);

  // Photo & image document uploads → IMX
  bot.on("photo", handlePhotoUpload);
  bot.on("document", handlePhotoUpload);

  // Inline keyboard callbacks
  bot.on("callback_query", buttonCallback);

  bot.catch((err, ctx) => {
    const msg = err.message || String(err);
    if (msg.includes("409") || msg.includes("Conflict")) {
      console.warn("[Bot] Conflict: another instance running");
    } else if (msg.includes("NetworkError") || msg.includes("ECONNRESET")) {
      console.warn("[Bot] Network error:", msg);
    } else {
      console.error("[Bot] Unhandled error:", err);
    }
  });

  return bot;
}

module.exports = { createBot };
