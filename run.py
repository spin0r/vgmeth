#!/usr/bin/env python3
"""
Quick launcher for the bot - uses .env file or prompts for token
"""
import os
import sys
from dotenv import load_dotenv

# Load .env file
load_dotenv()

# Check if token is set
token = os.getenv('TELEGRAM_BOT_TOKEN')

if not token:
    print("=" * 60)
    print("TELEGRAM BOT TOKEN NOT SET")
    print("=" * 60)
    print("\nTo get your bot token:")
    print("1. Open Telegram and message @BotFather")
    print("2. Send /newbot and follow instructions")
    print("3. Copy the token (looks like: 123456789:ABCdefGHI...)")
    print("\nYou can also create a .env file with:")
    print("TELEGRAM_BOT_TOKEN=your_token_here")
    print("\n" + "=" * 60)
    
    token = input("\nPaste your bot token here (or press Enter to exit): ").strip()
    
    if not token:
        print("\n❌ No token provided. Exiting.")
        sys.exit(1)
    
    # Set environment variable for this session
    os.environ['TELEGRAM_BOT_TOKEN'] = token
    print("\n✅ Token set! Starting bot...\n")
else:
    print("✅ Token loaded from .env file")
    print("🚀 Starting bot...\n")

# Import and run bot
from bot import main

if __name__ == "__main__":
    main()
