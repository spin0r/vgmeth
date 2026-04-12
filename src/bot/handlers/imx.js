"use strict";

const {
  downloadFile,
  getImxDirectUrl,
  uploadToImx,
  batchExtractDirectUrls,
  batchUploadToImx,
} = require("../../core/imx");
const { uploadToPaste } = require("../../core/uploader");

// ------------------------------------------------------------------ //
//  /imx  — Extract direct URLs from imx.to viewer links
//  User sends text containing imx.to/i/XXXX links
// ------------------------------------------------------------------ //
async function handleImxLinks(ctx) {
  const text = ctx.message.text || "";
  const imxLinks = text.match(/https?:\/\/imx\.to\/i\/[a-zA-Z0-9]+/g);

  if (!imxLinks || imxLinks.length === 0) {
    return ctx.reply("❌ No valid imx.to links found");
  }

  const msg = await ctx.reply(
    `🔄 Extracting direct URLs from ${imxLinks.length} imx.to links...`,
  );

  try {
    const { directUrls } = await batchExtractDirectUrls(
      imxLinks,
      async (done, total, found) => {
        try {
          await ctx.telegram.editMessageText(
            msg.chat.id,
            msg.message_id,
            null,
            `🔍 Extracting direct URLs...\n\nProgress: ${done}/${total}\n✓ Found: ${found}`,
          );
        } catch {}
      },
    );

    if (directUrls.length === 0) {
      return ctx.telegram.editMessageText(
        msg.chat.id,
        msg.message_id,
        null,
        "❌ Could not extract any direct URLs",
      );
    }

    // Upload to paste
    await ctx.telegram.editMessageText(
      msg.chat.id,
      msg.message_id,
      null,
      "📤 Uploading to paste...",
    );

    const content = directUrls.join("\n");
    let result = await uploadToPaste(content, 7, "pb");
    if (!result.success) result = await uploadToPaste(content, 7, "shz");

    if (result.success) {
      const topUrls = directUrls.slice(0, 5).join("\n");
      const previewLine = topUrls ? `\n\n${topUrls}` : "";

      await ctx.telegram.editMessageText(
        msg.chat.id,
        msg.message_id,
        null,
        `✅ <b>Extraction Complete!</b>\n\n` +
          `📊 Extracted: ${directUrls.length}/${imxLinks.length}\n` +
          `🔗 Paste: ${result.url}\n` +
          `⏰ Expires in 7 days${previewLine}`,
        { parse_mode: "HTML", disable_web_page_preview: true },
      );
    } else {
      // Fallback: send directly
      await ctx.telegram.editMessageText(
        msg.chat.id,
        msg.message_id,
        null,
        `✅ Extracted ${directUrls.length} URLs (paste upload failed)`,
      );
      for (let i = 0; i < directUrls.length; i += 50) {
        await ctx.telegram.sendMessage(
          msg.chat.id,
          directUrls.slice(i, i + 50).join("\n"),
        );
      }
    }
  } catch (error) {
    try {
      await ctx.telegram.editMessageText(
        msg.chat.id,
        msg.message_id,
        null,
        `❌ Error: ${error.message}`,
      );
    } catch {}
  }
}

// ------------------------------------------------------------------ //
//  Handle pb paste URL → download images → upload to IMX → extract
// ------------------------------------------------------------------ //
async function handlePbUrl(ctx) {
  let pbUrl = (ctx.message.text || "").trim();

  // If invoked via /imx command, clean the prefix
  if (pbUrl.startsWith("/imx")) {
    pbUrl = pbUrl.replace(/^\/imx\s*/i, "").trim();
  }

  if (!pbUrl) {
    return ctx.reply(
      "Usage: /imx <pb_url>\nExample: /imx https://pb.dotrhelvetican.workers.dev/abcd"
    );
  }

  if (!pbUrl.includes("pb.dotrhelvetican.workers.dev")) {
    return ctx.reply("❌ Please provide a valid pb.dotrhelvetican.workers.dev URL");
  }

  const msg = await ctx.reply("🔄 Fetching image URLs...");

  try {
    // Fetch paste content
    const axios = require("axios");
    const { data } = await axios.get(pbUrl, { timeout: 30000 });
    const imageUrls = data
      .split("\n")
      .map((l) => l.trim())
      .filter((l) => l && /\.(jpg|jpeg|png|gif|webp|bmp)$/i.test(l));

    if (imageUrls.length === 0) {
      return ctx.telegram.editMessageText(
        msg.chat.id,
        msg.message_id,
        null,
        "❌ No image URLs found in the paste",
      );
    }

    await ctx.telegram.editMessageText(
      msg.chat.id,
      msg.message_id,
      null,
      `✅ Found ${imageUrls.length} images. Starting upload...`,
    );

    // Upload all images to IMX
    const { results, galleryId } = await batchUploadToImx(
      imageUrls,
      async (done, total, success, fail, gid) => {
        try {
          let text = `✅ Found ${total} images\n\n📤 Uploading to IMX...\n`;
          text += `Progress: ${done}/${total}\n`;
          text += `✓ Success: ${success}\n`;
          if (fail > 0) text += `✗ Failed: ${fail}\n`;
          if (gid) text += `🖼 Gallery: ${gid}`;
          await ctx.telegram.editMessageText(
            msg.chat.id,
            msg.message_id,
            null,
            text,
          );
        } catch {}
      },
    );

    const successResults = results.filter((r) => r.imx_url);

    if (successResults.length === 0) {
      return ctx.telegram.editMessageText(
        msg.chat.id,
        msg.message_id,
        null,
        "❌ All uploads failed",
      );
    }

    // Extract direct URLs from the new IMX viewer pages
    await ctx.telegram.editMessageText(
      msg.chat.id,
      msg.message_id,
      null,
      `✅ Upload complete!\n\n🔍 Extracting direct URLs from ${successResults.length} imx.to links...`,
    );

    const imxViewerLinks = successResults.map((r) => r.imx_url);
    const { directUrls } = await batchExtractDirectUrls(
      imxViewerLinks,
      async (done, total, found) => {
        try {
          await ctx.telegram.editMessageText(
            msg.chat.id,
            msg.message_id,
            null,
            `✅ Upload complete!\n\n🔍 Extracting direct URLs...\nProgress: ${done}/${total}\n✓ Extracted: ${found}`,
          );
        } catch {}
      },
      25,
    );

    // Upload results to paste
    await ctx.telegram.editMessageText(
      msg.chat.id,
      msg.message_id,
      null,
      "📤 Uploading results to paste...",
    );

    const galleryUrl = galleryId ? `https://imx.to/g/${galleryId}` : null;
    const content = directUrls.join("\n");
    let pbResult = await uploadToPaste(content, 7, "pb");
    if (!pbResult.success) pbResult = await uploadToPaste(content, 7, "shz");

    if (pbResult.success) {
      const topUrls = directUrls.slice(0, 5).join("\n");
      const previewLine = topUrls ? `\n\n${topUrls}` : "";

      let finalMessage = `✅ <b>Upload Complete!</b>\n\n`;
      finalMessage += `📊 Success: ${successResults.length}/${imageUrls.length}\n`;
      finalMessage += `🔗 Extracted: ${directUrls.length}\n`;
      if (galleryUrl) finalMessage += `🖼 Gallery: ${galleryUrl}\n`;
      finalMessage += `📋 Paste: ${pbResult.url}\n`;
      finalMessage += `⏰ Expires in 7 days${previewLine}`;

      await ctx.telegram.editMessageText(
        msg.chat.id,
        msg.message_id,
        null,
        finalMessage,
        { parse_mode: "HTML", disable_web_page_preview: true },
      );
    } else {
      await ctx.telegram.editMessageText(
        msg.chat.id,
        msg.message_id,
        null,
        `✅ Uploaded ${successResults.length} images (paste failed)\n${galleryUrl || ""}`,
      );
    }
  } catch (error) {
    try {
      await ctx.telegram.editMessageText(
        msg.chat.id,
        msg.message_id,
        null,
        `❌ Error: ${error.message}`,
      );
    } catch {}
  }
}

// ------------------------------------------------------------------ //
//  Handle photo / image document upload to IMX
// ------------------------------------------------------------------ //
async function handlePhotoUpload(ctx) {
  let fileId;
  if (ctx.message.photo) {
    // Telegram sends multiple sizes — pick the largest
    fileId = ctx.message.photo[ctx.message.photo.length - 1].file_id;
  } else if (
    ctx.message.document &&
    ctx.message.document.mime_type?.startsWith("image/")
  ) {
    fileId = ctx.message.document.file_id;
  } else {
    return; // not an image
  }

  const msg = await ctx.reply("🔄 Uploading to IMX...");

  try {
    // Get Telegram file URL
    const fileLink = await ctx.telegram.getFileLink(fileId);
    const imageBuffer = await downloadFile(fileLink.href || fileLink);
    const filename = `telegram_${Date.now()}.jpg`;

    const imxResult = await uploadToImx(imageBuffer, filename);

    let finalMessage = `✅ <b>Upload Successful!</b>\n\n`;
    finalMessage += `🔗 Viewer: <code>${imxResult.image_url}</code>\n\n`;
    finalMessage += `🖼 Thumbnail: <code>${imxResult.thumbnail_url}</code>`;

    // Try to also extract the direct URL
    try {
      const directUrl = await getImxDirectUrl(imxResult.image_url);
      if (directUrl) {
        finalMessage += `\n\n📎 Direct: <code>${directUrl}</code>`;
      }
    } catch {}

    await ctx.telegram.editMessageText(
      msg.chat.id,
      msg.message_id,
      null,
      finalMessage,
      { parse_mode: "HTML" },
    );
  } catch (error) {
    try {
      await ctx.telegram.editMessageText(
        msg.chat.id,
        msg.message_id,
        null,
        `❌ Error: ${error.message}`,
      );
    } catch {}
  }
}

module.exports = { handleImxLinks, handlePbUrl, handlePhotoUpload };
