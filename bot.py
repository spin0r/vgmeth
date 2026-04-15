#!/usr/bin/env python3
"""Python wrapper to install Node.js and run the bot"""

import os
import sys
import subprocess
import urllib.request
import tarfile
import shutil

def install_nodejs():
    """Install Node.js if not present"""
    nodejs_dir = os.path.expanduser("~/.nodejs")
    node_bin = os.path.join(nodejs_dir, "bin", "node")
    
    if os.path.exists(node_bin):
        print(f"Node.js already installed at {nodejs_dir}")
        return nodejs_dir
    
    print("Installing Node.js v20.11.1...")
    os.makedirs(nodejs_dir, exist_ok=True)
    
    # Download Node.js
    node_url = "https://nodejs.org/dist/v20.11.1/node-v20.11.1-linux-x64.tar.xz"
    tar_path = "/tmp/node.tar.xz"
    
    print(f"Downloading from {node_url}...")
    urllib.request.urlretrieve(node_url, tar_path)
    
    print("Extracting...")
    with tarfile.open(tar_path, 'r:xz') as tar:
        # Extract and strip the top-level directory
        for member in tar.getmembers():
            if member.name.startswith('node-v20.11.1-linux-x64/'):
                member.name = member.name.replace('node-v20.11.1-linux-x64/', '', 1)
                tar.extract(member, nodejs_dir)
    
    os.remove(tar_path)
    print(f"Node.js installed to {nodejs_dir}")
    return nodejs_dir

def main():
    print("=== Starting Telegram Bot ===")
    
    # Install Node.js
    nodejs_dir = install_nodejs()
    
    # Add Node.js to PATH
    node_bin_dir = os.path.join(nodejs_dir, "bin")
    os.environ["PATH"] = f"{node_bin_dir}:{os.environ.get('PATH', '')}"
    
    # Verify installation
    try:
        node_version = subprocess.check_output(["node", "--version"], text=True).strip()
        npm_version = subprocess.check_output(["npm", "--version"], text=True).strip()
        print(f"Node.js: {node_version}")
        print(f"npm: {npm_version}")
    except Exception as e:
        print(f"Error verifying Node.js installation: {e}")
        sys.exit(1)
    
    # Change to the viper directory where the bot files are
    bot_dir = "/home/container/viper"
    if os.path.exists(bot_dir):
        os.chdir(bot_dir)
        print(f"Changed to directory: {bot_dir}")
    else:
        # Try to find the directory with package.json
        for root, dirs, files in os.walk("/home/container"):
            if "package.json" in files and "index.js" in files:
                os.chdir(root)
                print(f"Found bot directory: {root}")
                break
        else:
            print("Error: Could not find bot directory with package.json and index.js")
            sys.exit(1)
    
    # Auto-update from git
    if os.path.exists(".git") and os.environ.get("AUTO_UPDATE") == "1":
        print("Updating from git...")
        subprocess.run(["git", "pull"], check=False)
    
    # Install npm dependencies
    print("Installing npm dependencies...")
    result = subprocess.run(["npm", "install", "--production"], check=False)
    if result.returncode != 0:
        print("Warning: npm install had issues, continuing anyway...")
    
    # Start the bot
    print("Starting bot...")
    try:
        subprocess.run(["node", "index.js"], check=True)
    except KeyboardInterrupt:
        print("\nBot stopped by user")
        sys.exit(0)
    except subprocess.CalledProcessError as e:
        print(f"Bot crashed with exit code {e.returncode}")
        sys.exit(e.returncode)

if __name__ == "__main__":
    main()
