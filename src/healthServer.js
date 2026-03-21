"use strict";

const http = require("http");
const axios = require("axios");

const startTime = Date.now();
let botName = "unknown";

async function fetchBotName(token) {
  try {
    const res = await axios.get(`https://api.telegram.org/bot${token}/getMe`, {
      timeout: 10000,
    });
    if (res.data.ok) botName = res.data.result.username || "unknown";
  } catch (e) {
    console.warn("Could not fetch bot name:", e.message);
  }
}

function startHealthServer(port = 10000) {
  const token = process.env.TELEGRAM_BOT_TOKEN || "";
  if (token) fetchBotName(token);

  const server = http.createServer((req, res) => {
    if (req.url === "/health") {
      const payload = JSON.stringify({
        status: "ok",
        bot: botName,
        connected: true,
        uptime: (Date.now() - startTime) / 1000,
      });
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(payload);
    } else {
      res.writeHead(404);
      res.end();
    }
  });

  server.listen(port, "0.0.0.0", () => {
    console.log(`Health check server started on port ${port}`);
  });

  return server;
}

module.exports = { startHealthServer };
