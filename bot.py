#!/usr/bin/env python3
"""
ViperGirls Telegram Bot - Extract and download images from ViperGirls threads
Deployable on Render.com free plan
"""

import os
import re
import logging
import hashlib
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters
from telegram.constants import ParseMode
import asyncio
import aiohttp
from vp import ViperGirlsDownloader, ImageHostExtractor
from health_server import start_health_server

# Load environment variables from .env file
load_dotenv()

# Configure logging
log_level = os.getenv('LOG_LEVEL', 'INFO')
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=getattr(logging, log_level)
)
logger = logging.getLogger(__name__)

# Reduce noise from other loggers
logging.getLogger('httpx').setLevel(logging.WARNING)
logging.getLogger('telegram').setLevel(logging.WARNING)
logging.getLogger('apscheduler').setLevel(logging.WARNING)

# Get bot token from environment
BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
if not BOT_TOKEN:
    raise ValueError("TELEGRAM_BOT_TOKEN environment variable not set!")

# Store user sessions and thread data
user_sessions = {}
stored_threads = {}  # Store threads by thread_id
post_links = {}  # Map gen_id to (thread_id, post_index)

class BotSession:
    def __init__(self):
        self.thread_url = None
        self.thread_id = None
        self.posts = []
        self.current_page = 0
        self.posts_per_page = 10

def escape_markdown(text: str) -> str:
    """Escape special characters for Markdown"""
    special_chars = ['_', '*', '[', ']', '(', ')', '~', '`', '>', '#', '+', '-', '=', '|', '{', '}', '.', '!']
    for char in special_chars:
        text = text.replace(char, f'\\{char}')
    return text

def generate_thread_id(url):
    """Generate unique thread ID from URL"""
    return hashlib.md5(url.encode()).hexdigest()[:8]

def generate_post_id(thread_id, post_index):
    """Generate unique post ID"""
    combined = f"{thread_id}_{post_index}"
    return hashlib.md5(combined.encode()).hexdigest()[:6]

async def upload_to_paste(content: str, expiry_days: int = 1, service: str = "pb") -> dict:
    """Upload content to paste service and return the URL"""
    try:
        # Calculate expiry in days
        expiry = f"{expiry_days}d"
        
        # Choose service
        url = "https://pb.dotrhelvetican.workers.dev" if service == "pb" else "https://shz.al"
        
        logger.info(f"Uploading to {service}, content length: {len(content)}")
        
        # Create multipart form data manually to ensure proper encoding
        import io
        from aiohttp import FormData
        
        form = FormData()
        # Add fields as file-like objects to force multipart encoding
        form.add_field('c', io.BytesIO(content.encode('utf-8')), 
                      filename='paste.txt',
                      content_type='text/plain')
        form.add_field('e', expiry)
        
        # Create session and upload
        async with aiohttp.ClientSession() as session:
            async with session.post(
                url, 
                data=form,
                timeout=aiohttp.ClientTimeout(total=60)
            ) as response:
                response_text = await response.text()
                
                if response.status == 200:
                    try:
                        import json
                        result = json.loads(response_text)
                        logger.info(f"Upload successful: {result.get('url')}")
                        return {
                            'success': True,
                            'url': result.get('url'),
                            'manage_url': result.get('manageUrl'),
                            'expire_at': result.get('expireAt'),
                            'service': service
                        }
                    except Exception as json_error:
                        logger.error(f"JSON parse error: {json_error}")
                        return {'success': False, 'error': 'Invalid response format'}
                else:
                    error_msg = response_text[:100] if response_text else f'HTTP {response.status}'
                    logger.error(f"Upload failed: {error_msg}")
                    return {'success': False, 'error': error_msg}
                    
    except asyncio.TimeoutError:
        logger.error("Upload timeout")
        return {'success': False, 'error': 'Upload timeout'}
    except Exception as e:
        logger.error(f"Upload error: {e}")
        return {'success': False, 'error': str(e)}

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Send welcome message"""
    welcome_text = (
        "ViperGirls Image Extractor Bot\n\n"
        "Send me a ViperGirls thread URL and I'll generate direct links for each post.\n\n"
        "Commands:\n"
        "/start - Show this message\n"
        "/help - Get help\n"
        "/list - Show stored threads\n"
        "/genxxxxxx - Auto-extract and upload (24h expiry)\n\n"
        "Just paste a thread URL to begin."
    )
    await update.message.reply_text(welcome_text)

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Send help message"""
    help_text = (
        "How to use:\n\n"
        "1. Send me a ViperGirls thread URL\n"
        "2. I'll fetch all posts and generate /genxxxxxx links\n"
        "3. Click any /genxxxxxx link - auto extracts & uploads\n"
        "4. Get a paste link (expires in 24 hours)\n\n"
        "Supported hosts:\n"
        "- imx.to\n"
        "- imagebam.com\n"
        "- pixhost.to\n"
    )
    await update.message.reply_text(help_text)

async def list_threads(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """List all stored threads"""
    if not stored_threads:
        await update.message.reply_text("No threads stored yet. Send a thread URL to start.")
        return
    
    text = "Stored Threads:\n\n"
    for thread_id, data in stored_threads.items():
        text += f"Thread ID: {thread_id}\n"
        text += f"Posts: {len(data['posts'])}\n"
        text += f"URL: {data['url'][:50]}...\n\n"
    
    await update.message.reply_text(text)

async def handle_url(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle thread URL"""
    user_id = update.effective_user.id
    url = update.message.text.strip()
    
    # Validate URL
    if 'vipergirls' not in url.lower():
        await update.message.reply_text("Please send a valid ViperGirls thread URL")
        return
    
    # Generate thread ID
    thread_id = generate_thread_id(url)
    
    # Check if already stored
    if thread_id in stored_threads:
        await update.message.reply_text(
            f"Thread already stored\n"
            f"Thread ID: {thread_id}"
        )
        await show_thread_posts(update, context, thread_id, 0)
        return
    
    # Create session
    session = BotSession()
    session.thread_url = url
    session.thread_id = thread_id
    user_sessions[user_id] = session
    
    # Send processing message
    msg = await update.message.reply_text("Fetching thread, please wait...")
    
    try:
        logger.info(f"Fetching thread: {url}")
        
        # Progress tracking
        progress_data = {'current': 0, 'total': 0, 'last_update': 0}
        
        def progress_callback(current, total):
            progress_data['current'] = current
            progress_data['total'] = total
        
        # Scrape thread with progress updates
        downloader = ViperGirlsDownloader()
        
        # Run scraping in background thread
        scrape_task = asyncio.create_task(
            asyncio.to_thread(downloader.scrape_thread, url, None, progress_callback)
        )
        
        # Update progress periodically
        while not scrape_task.done():
            await asyncio.sleep(3)  # Update every 3 seconds (faster)
            if progress_data['total'] > 0:
                current = progress_data['current']
                total = progress_data['total']
                if current != progress_data['last_update']:
                    try:
                        await msg.edit_text(
                            f"Fetching thread, please wait...\n"
                            f"Page: {current}/{total}"
                        )
                        progress_data['last_update'] = current
                    except Exception:
                        pass  # Ignore rate limit errors
        
        pages_data, total_website_pages = await scrape_task
        
        if not pages_data:
            logger.warning("No posts found in thread")
            await msg.edit_text("No posts with images found in this thread.")
            del user_sessions[user_id]
            return
        
        # Count total posts across all pages
        total_posts = sum(len(page['posts']) for page in pages_data)
        logger.info(f"Found {total_posts} posts across {len(pages_data)} pages in thread {thread_id}")
        
        session.posts = pages_data
        
        # Store thread data with page structure
        stored_threads[thread_id] = {
            'url': url,
            'pages': pages_data,  # List of {page_num, posts}
            'total_website_pages': total_website_pages
        }
        
        # Generate post links for all posts across all pages
        global_post_index = 0
        for page_data in pages_data:
            for post in page_data['posts']:
                post_id = generate_post_id(thread_id, global_post_index)
                post_links[post_id] = (thread_id, global_post_index)
                global_post_index += 1
        
        # Show success and first page
        await msg.edit_text(
            f"Found {total_posts} posts across {total_website_pages} pages\n"
            f"Thread ID: {thread_id}"
        )
        
        await show_thread_posts(update, context, thread_id, 0)
        
    except Exception as e:
        logger.error(f"Error scraping thread: {e}")
        await msg.edit_text(f"Error: {str(e)}")
        if user_id in user_sessions:
            del user_sessions[user_id]

async def show_thread_posts(update: Update, context: ContextTypes.DEFAULT_TYPE, thread_id: str, page: int):
    """Show posts with /genxxxxxx links - matches website pagination exactly"""
    if thread_id not in stored_threads:
        if update.callback_query:
            await update.callback_query.answer("Thread not found!")
        return
    
    thread_data = stored_threads[thread_id]
    pages_data = thread_data['pages']  # List of {page_num, posts}
    total_website_pages = thread_data['total_website_pages']
    
    # Validate page number
    if page < 0 or page >= len(pages_data):
        if update.callback_query:
            await update.callback_query.answer("Invalid page!")
        return
    
    # Get the specific website page data
    current_page_data = pages_data[page]
    website_page_num = current_page_data['page_num']
    posts_on_page = current_page_data['posts']
    
    # Calculate global post indices for this page
    global_start_idx = sum(len(pages_data[i]['posts']) for i in range(page))
    
    # Build header
    header = f"Thread: {thread_id}\nWebsite Page: {website_page_num}/{total_website_pages}\n\n"
    
    # Build posts list for this website page
    post_lines = []
    for local_idx, post in enumerate(posts_on_page):
        global_idx = global_start_idx + local_idx
        post_id = generate_post_id(thread_id, global_idx)
        title = post['title'] if post['title'] else f"Post {global_idx+1}"
        
        # Clean format: number, title, image count, link
        post_line = f"{global_idx+1}. {title} ({post['count']} images)\n/gen{post_id}\n\n"
        post_lines.append(post_line)
    
    # Build footer - show posts on this page
    total_posts = sum(len(p['posts']) for p in pages_data)
    footer = f"\n\nPosts on this page: {len(posts_on_page)} | Total: {total_posts}"
    
    # Build final message (use plain text to avoid parsing errors)
    text = header + "".join(post_lines) + footer
    
    # Build keyboard
    keyboard = []
    nav_buttons = []
    
    if page > 0:
        nav_buttons.append(InlineKeyboardButton("<", callback_data=f"thread_{thread_id}_page_{page-1}"))
    nav_buttons.append(InlineKeyboardButton("Refresh", callback_data=f"refresh_{thread_id}_page_{page}"))
    if page < len(pages_data) - 1:
        nav_buttons.append(InlineKeyboardButton(">", callback_data=f"thread_{thread_id}_page_{page+1}"))
    
    if nav_buttons:
        keyboard.append(nav_buttons)
    keyboard.append([InlineKeyboardButton("Extract All Posts", callback_data=f"extract_all_{thread_id}")])
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    # Send or edit message (without parse_mode to avoid errors)
    try:
        if update.callback_query:
            await update.callback_query.edit_message_text(text, reply_markup=reply_markup)
        else:
            await context.bot.send_message(chat_id=update.effective_user.id, text=text, reply_markup=reply_markup)
    except Exception as e:
        logger.error(f"Error showing posts: {e}")
        # Fallback: send without formatting
        simple_text = f"Thread: {thread_id}\n\nWebsite Page {website_page_num}/{total_website_pages} | {total_posts} posts total"
        if update.callback_query:
            await update.callback_query.edit_message_text(simple_text, reply_markup=reply_markup)
        else:
            await context.bot.send_message(chat_id=update.effective_user.id, text=simple_text, reply_markup=reply_markup)

async def handle_gen_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /genxxxxxx commands - auto extract and upload"""
    command = update.message.text.strip()
    post_id = command.replace('/gen', '')
    
    if post_id not in post_links:
        await update.message.reply_text("Invalid post ID")
        return
    
    thread_id, global_post_index = post_links[post_id]
    thread_data = stored_threads[thread_id]
    
    # Find the post in the page structure
    post = None
    current_index = 0
    for page_data in thread_data['pages']:
        for p in page_data['posts']:
            if current_index == global_post_index:
                post = p
                break
            current_index += 1
        if post:
            break
    
    if not post:
        await update.message.reply_text("Post not found")
        return
    
    title = post['title'] if post['title'] else f"Post #{global_post_index+1}"
    
    logger.info(f"Extracting post {global_post_index+1}: {title[:50]}...")
    
    # Send title separately in monospace
    await update.message.reply_text(f"`{title}`", parse_mode=ParseMode.MARKDOWN)
    
    # Send processing message
    msg = await update.message.reply_text(
        f"Extracting from gallery, please wait...\n"
        f"Total images: {post['count']}"
    )
    
    try:
        # Extract direct URLs with progress
        downloader = ViperGirlsDownloader()
        url_results = {}  # Store results with index to maintain order
        total = len(post['links'])
        completed = 0
        
        # Use ThreadPoolExecutor for parallel extraction
        from concurrent.futures import ThreadPoolExecutor, as_completed
        
        with ThreadPoolExecutor(max_workers=15) as executor:
            # Submit all extraction tasks with their index
            future_to_index = {
                executor.submit(downloader.extractor.extract_direct_url, link): idx 
                for idx, link in enumerate(post['links'])
            }
            
            # Process results as they complete
            for future in as_completed(future_to_index):
                idx = future_to_index[future]
                completed += 1
                try:
                    url = future.result()
                    if url:
                        url_results[idx] = url
                except Exception as e:
                    logger.debug(f"Failed to extract URL {idx}: {e}")
                
                # Update progress every 10 images or on last image
                if completed % 10 == 0 or completed == total:
                    try:
                        await msg.edit_text(
                            f"Extracting from gallery, please wait...\n"
                            f"Progress: {completed}/{total}"
                        )
                    except Exception:
                        pass  # Ignore rate limit errors
        
        # Reconstruct URLs in original order
        direct_urls = [url_results[idx] for idx in sorted(url_results.keys())]
        
        if not direct_urls:
            await msg.edit_text(f"Could not extract URLs from gallery")
            return
        
        # Update status
        await msg.edit_text(
            f"Extraction complete: {len(direct_urls)}/{total}\n"
            f"Uploading to paste service..."
        )
        
        # Prepare content WITHOUT title
        content = "\n".join(direct_urls)
        
        # Upload to paste service (pb primary)
        upload_result = await upload_to_paste(content, expiry_days=1, service="pb")
        
        if not upload_result['success']:
            logger.warning(f"pb failed: {upload_result.get('error')}, trying shz.al")
            # Fallback to shz.al
            upload_result = await upload_to_paste(content, expiry_days=1, service="shz")
        
        if upload_result['success']:
            response_text = (
                f"Extraction complete\n\n"
                f"Images: {len(direct_urls)}/{total}\n"
                f"Expires: 24 hours\n"
                f"Service: {upload_result['service']}\n\n"
                f"Link: `{upload_result['url']}`"
            )
            await msg.edit_text(response_text, parse_mode=ParseMode.MARKDOWN)
        else:
            # Upload failed, send URLs directly
            logger.error(f"Both upload services failed: {upload_result.get('error')}")
            await msg.edit_text(f"Extracted {len(direct_urls)} images\nUpload failed: {upload_result.get('error', 'Unknown error')}\nSending directly...")
            chunk_size = 50
            for i in range(0, len(direct_urls), chunk_size):
                chunk_text = "\n".join(direct_urls[i:i+chunk_size])
                await context.bot.send_message(chat_id=update.effective_user.id, text=chunk_text)
        
    except Exception as e:
        logger.error(f"Error: {e}")
        await msg.edit_text(f"Error: {str(e)}")

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle button callbacks"""
    query = update.callback_query
    
    try:
        await query.answer()
    except Exception:
        pass  # Ignore answer errors
    
    data = query.data
    
    if data.startswith("thread_"):
        parts = data.split("_")
        if len(parts) >= 4 and parts[2] == "page":
            await show_thread_posts(update, context, parts[1], int(parts[3]))
    elif data.startswith("refresh_"):
        parts = data.split("_")
        if len(parts) >= 4:
            try:
                await query.answer("Refreshed")
            except Exception:
                pass
            await show_thread_posts(update, context, parts[1], int(parts[3]))
    elif data.startswith("extract_all_"):
        await extract_all_posts(update, context, data.replace("extract_all_", ""))

async def extract_all_posts(update: Update, context: ContextTypes.DEFAULT_TYPE, thread_id: str):
    """Extract all posts with parallel processing"""
    query = update.callback_query
    
    if thread_id not in stored_threads:
        await query.edit_message_text("Thread not found")
        return
    
    thread_data = stored_threads[thread_id]
    
    # Collect all posts from all pages
    all_posts = []
    for page_data in thread_data['pages']:
        all_posts.extend(page_data['posts'])
    
    await query.edit_message_text(f"Extracting all {len(all_posts)} posts, please wait...")
    
    try:
        all_links = []
        for post in all_posts:
            all_links.extend(post['links'])
        
        # Extract with progress and parallel processing
        downloader = ViperGirlsDownloader()
        direct_urls = []
        url_results = {}
        total = len(all_links)
        
        from concurrent.futures import ThreadPoolExecutor, as_completed
        
        with ThreadPoolExecutor(max_workers=15) as executor:
            # Submit all tasks with index for order preservation
            future_to_index = {
                executor.submit(downloader.extractor.extract_direct_url, link): idx
                for idx, link in enumerate(all_links)
            }
            
            completed = 0
            for future in as_completed(future_to_index):
                idx = future_to_index[future]
                completed += 1
                
                # Update progress every 20 images
                if completed % 20 == 0 or completed == total:
                    try:
                        await context.bot.send_message(
                            chat_id=update.effective_user.id,
                            text=f"Extracting: {completed}/{total}"
                        )
                    except Exception:
                        pass
                
                try:
                    url = future.result()
                    if url:
                        url_results[idx] = url
                except Exception:
                    pass
        
        # Reconstruct in original order
        for idx in sorted(url_results.keys()):
            direct_urls.append(url_results[idx])
        
        if not direct_urls:
            await context.bot.send_message(chat_id=update.effective_user.id, text="No URLs extracted")
            return
        
        # Upload to paste service
        content = "\n".join(direct_urls)
        upload_result = await upload_to_paste(content, expiry_days=1, service="pb")
        
        if not upload_result['success']:
            upload_result = await upload_to_paste(content, expiry_days=1, service="shz")
        
        if upload_result['success']:
            await context.bot.send_message(
                chat_id=update.effective_user.id,
                text=f"All posts extracted\n\nImages: {len(direct_urls)}/{total}\nExpires: 24h\n\nLink: `{upload_result['url']}`",
                parse_mode=ParseMode.MARKDOWN
            )
        else:
            # Fallback
            chunk_size = 50
            for i in range(0, len(direct_urls), chunk_size):
                chunk_text = "\n".join(direct_urls[i:i+chunk_size])
                await context.bot.send_message(chat_id=update.effective_user.id, text=chunk_text)
        
    except Exception as e:
        logger.error(f"Error: {e}")
        await context.bot.send_message(chat_id=update.effective_user.id, text=f"Error: {str(e)}")

def main():
    """Start the bot"""
    import asyncio
    
    # Fix for Python 3.14+ event loop issue
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    
    start_health_server(port=int(os.getenv('PORT', 10000)))
    application = Application.builder().token(BOT_TOKEN).build()
    
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("list", list_threads))
    application.add_handler(MessageHandler(filters.Regex(r'^/gen[a-f0-9]{6}$'), handle_gen_command))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_url))
    application.add_handler(CallbackQueryHandler(button_callback))
    
    logger.info("Bot starting...")
    application.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)

if __name__ == "__main__":
    main()
