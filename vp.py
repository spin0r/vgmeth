#!/usr/bin/env python3
"""CLI entrypoint — thin wrapper kept for backwards compatibility."""
from core.scraper import ViperGirlsDownloader
from core.extractor import ImageHostExtractor, IMAGE_HOSTS

__all__ = ['ViperGirlsDownloader', 'ImageHostExtractor', 'IMAGE_HOSTS']

if __name__ == "__main__":
    import argparse, sys, os, time

    parser = argparse.ArgumentParser(description='ViperGirls Image Scraper')
    parser.add_argument('url', nargs='?', help='Thread URL')
    parser.add_argument('--cookies', '-c', default='cookies.txt')
    parser.add_argument('--output', '-o', default='vipergirls_links.txt')
    parser.add_argument('--title', '-t', help='Filter by title')
    args = parser.parse_args()

    if not args.url:
        args.url = input("Enter thread URL: ").strip()
    if not args.url:
        sys.exit(1)

    d = ViperGirlsDownloader(cookies_file=args.cookies)
    pages_data, total_pages = d.scrape_thread(args.url, title_filter=args.title)
    all_posts = [p for pd in pages_data for p in pd['posts']]
    print(f"Found {len(all_posts)} posts across {total_pages} pages")
    for i, post in enumerate(all_posts, 1):
        print(f"{i}. {post['title']} ({post['count']} images)")
