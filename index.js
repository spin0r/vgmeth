#!/usr/bin/env node
"use strict";

require("dotenv").config();

const token = process.env.TELEGRAM_BOT_TOKEN;
if (!token) {
  console.error(
    "TELEGRAM_BOT_TOKEN is not set. Create a .env file or set the environment variable.",
  );
  process.exit(1);
}

const { createBot } = require("./src/app");
const { startHealthServer } = require("./src/healthServer");

const port = parseInt(process.env.PORT || "10000");
startHealthServer(port);

const bot = createBot(token);

console.log(`Bot starting (LOG_LEVEL: ${process.env.LOG_LEVEL || "INFO"})...`);
bot.launch({ dropPendingUpdates: true }).then(() => {
  console.log("Bot is running.");
});

// Graceful shutdown
process.once("SIGINT", () => bot.stop("SIGINT"));
process.once("SIGTERM", () => bot.stop("SIGTERM"));
