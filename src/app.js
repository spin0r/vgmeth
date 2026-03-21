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

function createBot(token) {
  const bot = new Telegraf(token);

  bot.command("start", start);
  bot.command("help", helpCommand);
  bot.command("list", listThreads);
  bot.command("v", searchCommand);
  bot.command("a", apsSearchCommand);

  // Dynamic /genXXXXXX, /sgenXXXXXX, /apsXXXXXX commands
  bot.hears(/^\/sgen([a-f0-9]{6})/, handleSgenCommand);
  bot.hears(/^\/aps([a-f0-9]{6})/, handleApsCommand);
  bot.hears(/^\/gen([a-f0-9]{6})/, handleGenCommand);

  // Plain text (thread URLs)
  bot.on("text", handleUrl);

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
