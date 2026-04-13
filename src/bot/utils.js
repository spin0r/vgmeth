"use strict";

const crypto = require("crypto");
const { Markup } = require("telegraf");
const { sgenLinks } = require("./state");

function md5(str) {
  return crypto.createHash("md5").update(str).digest("hex");
}

function generateThreadId(url) {
  return md5(url).slice(0, 8);
}

function generatePostId(threadId, postIndex) {
  return md5(`${threadId}_${postIndex}`).slice(0, 6);
}

function buildSearchKeyboard(searchKey, page, totalPages) {
  const buttons = [];
  if (page > 1)
    buttons.push(
      Markup.button.callback("◀ Prev", `srch_${searchKey}_${page - 1}`),
    );
  buttons.push(Markup.button.callback(`${page}/${totalPages}`, "noop"));
  if (page < totalPages)
    buttons.push(
      Markup.button.callback("Next ▶", `srch_${searchKey}_${page + 1}`),
    );
  buttons.push(
    Markup.button.callback("🔄", `srch_ref_${searchKey}_${page}`),
  );
  return buttons.length ? Markup.inlineKeyboard([buttons]) : null;
}

module.exports = { md5, generateThreadId, generatePostId, buildSearchKeyboard };
