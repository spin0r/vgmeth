#!/usr/bin/env python3
"""
ViperGirls Image Downloader
Extracts direct image URLs from image hosts and downloads them
"""

import re
import requests
from bs4 import BeautifulSoup
import time
import json
import os
import sys
from urllib.parse import urlparse, unquote
from concurrent.futures import ThreadPoolExecutor, as_completed

# Try to import keyboard navigation libraries
try:
    import msvcrt  # Windows
    WINDOWS = True
except ImportError:
    WINDOWS = False
    try:
        import tty
        import termios
        UNIX = True
    except ImportError:
        UNIX = False

class ImageHostExtractor:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
    
    def extract_imx_to(self, url):
        """Extract direct image URL from imx.to"""
        try:
            # First request to get the page
            response = self.session.get(url, timeout=10)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Check if image is already visible
            img = soup.find('img', id='iimg') or soup.find('img', class_='centred')
            if img and img.get('src'):
                return img['src']
            
            # Check for continue button - need to submit form
            continue_btn = soup.find('input', {'name': 'imgContinue'})
            if continue_btn:
                form = continue_btn.find_parent('form')
                if form:
                    from urllib.parse import urljoin
                    form_action = form.get('action', url)
                    form_url = urljoin(url, form_action)
                    
                    # Get form data
                    form_data = {}
                    for input_tag in form.find_all('input'):
                        name = input_tag.get('name')
                        value = input_tag.get('value', '')
                        if name:
                            form_data[name] = value
                    
                    # Submit form
                    response = self.session.post(form_url, data=form_data, timeout=10)
                    response.raise_for_status()
                    soup = BeautifulSoup(response.text, 'html.parser')
                    
                    img = soup.find('img', id='iimg') or soup.find('img', class_='centred')
                    if img and img.get('src'):
                        return img['src']
            
            # Fallback: search for image by URL pattern
            url_id = url.rstrip('/').split('/')[-1]
            if url_id:
                for img in soup.find_all('img'):
                    src = img.get('src', '')
                    if url_id in src and 'logo' not in src.lower():
                        return src
            
            # Try finding image tag with id='image'
            img = soup.find('img', {'id': 'image'})
            if img and img.get('src'):
                return img['src']
            
            # Try meta property
            meta = soup.find('meta', {'property': 'og:image'})
            if meta and meta.get('content'):
                return meta['content']
                
        except Exception as e:
            print(f"Error extracting from imx.to: {e}")
        return None
    
    def extract_imagebam(self, url):
        """Extract direct image URL from imagebam.com"""
        try:
            response = self.session.get(url, timeout=10)
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Find the main image
            img = soup.find('img', {'class': 'main-image'})
            if img and img.get('src'):
                return img['src']
            
            # Alternative
            meta = soup.find('meta', {'property': 'og:image'})
            if meta and meta.get('content'):
                return meta['content']
                
        except Exception as e:
            print(f"Error extracting from imagebam: {e}")
        return None
    
    def extract_pixhost(self, url):
        """Extract direct image URL from pixhost.to"""
        try:
            response = self.session.get(url, timeout=10)
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Find image
            img = soup.find('img', {'id': 'image'})
            if img and img.get('src'):
                return img['src']
                
        except Exception as e:
            print(f"Error extracting from pixhost: {e}")
        return None
    
    def extract_direct_url(self, url):
        """Extract direct image URL based on host"""
        if 'imx.to' in url:
            return self.extract_imx_to(url)
        elif 'imagebam.com' in url:
            return self.extract_imagebam(url)
        elif 'pixhost.to' in url:
            return self.extract_pixhost(url)
        return None


class ViperGirlsDownloader:
    def __init__(self, cookies_file=None):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
        self.extractor = ImageHostExtractor()
        
        if cookies_file and os.path.exists(cookies_file):
            self.load_cookies(cookies_file)
    
    def load_cookies(self, cookies_file):
        """Load cookies from Netscape format"""
        try:
            with open(cookies_file, 'r') as f:
                cookies = {}
                for line in f:
                    if line.strip() and not line.startswith('#'):
                        parts = line.strip().split('\t')
                        if len(parts) >= 7:
                            cookies[parts[5]] = parts[6]
                self.session.cookies.update(cookies)
            print(f"Loaded cookies from {cookies_file}")
        except Exception as e:
            print(f"Warning: Could not load cookies: {e}")
    
    def get_page(self, url):
        """Fetch page with retry"""
        for attempt in range(3):
            try:
                response = self.session.get(url, timeout=30)
                response.raise_for_status()
                return response.text
            except Exception as e:
                if attempt < 2:
                    time.sleep(2)
        return None
    
    def extract_posts_with_titles(self, html):
        """Extract posts with titles and image links"""
        soup = BeautifulSoup(html, 'html.parser')
        posts = []
        
        post_items = soup.find_all('li', class_='postbitlegacy')
        
        for post in post_items:
            if 'post_thanks_box' in post.get('id', ''):
                continue
            
            # Get title from post - try multiple selectors
            title = None
            
            # Try h2 with class 'title'
            title_elem = post.find('h2', class_='title')
            if title_elem:
                title = title_elem.get_text(strip=True)
            
            # Try div with class 'title'
            if not title:
                title_elem = post.find('div', class_='title')
                if title_elem:
                    title = title_elem.get_text(strip=True)
            
            # Try any element with class containing 'title'
            if not title:
                title_elem = post.find(class_=re.compile('title'))
                if title_elem:
                    title = title_elem.get_text(strip=True)
            
            # Get post content
            content = post.find('blockquote', class_='postcontent')
            if not content:
                continue
            
            # Extract all image host links
            links = []
            for a_tag in content.find_all('a', href=True):
                href = a_tag['href']
                if any(host in href for host in ['imx.to', 'imagebam.com', 'pixhost.to', 'imgbox.com']):
                    links.append(href)
            
            if links:
                posts.append({
                    'title': title,
                    'links': links,
                    'count': len(links)
                })
        
        return posts
    
    def get_total_pages(self, html):
        """Get total pages from pagination"""
        soup = BeautifulSoup(html, 'html.parser')
        
        # Try to find pagination info
        page_info = soup.find('a', class_='popupctrl')
        if page_info:
            text = page_info.get_text(strip=True)
            match = re.search(r'Page \d+ of (\d+)', text)
            if match:
                return int(match.group(1))
        
        # Alternative: look in span
        page_info = soup.find('span', class_='popupctrl')
        if page_info:
            text = page_info.get_text(strip=True)
            match = re.search(r'Page \d+ of (\d+)', text)
            if match:
                return int(match.group(1))
        
        return 1
    
    def scrape_thread(self, thread_url, title_filter=None, progress_callback=None):
        """Scrape entire thread with parallel page fetching - preserves page structure"""
        
        # Remove any existing page number from URL
        base_url = re.sub(r'/page\d+', '', thread_url)
        
        html = self.get_page(base_url)
        if not html:
            return [], 1
        
        total_pages = self.get_total_pages(html)
        
        # Fetch all pages in parallel
        from concurrent.futures import ThreadPoolExecutor, as_completed
        
        page_results = {}  # Store results with page number to maintain order
        
        def fetch_page(page_num):
            if progress_callback:
                progress_callback(page_num, total_pages)
            
            if page_num == 1:
                return (1, self.extract_posts_with_titles(html))
            else:
                page_url = f"{base_url}/page{page_num}"
                page_html = self.get_page(page_url)
                if page_html:
                    return (page_num, self.extract_posts_with_titles(page_html))
                return (page_num, [])
        
        # Fetch pages in parallel with max 5 concurrent requests
        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = {executor.submit(fetch_page, page_num): page_num 
                      for page_num in range(1, total_pages + 1)}
            
            for future in as_completed(futures):
                page_num, posts = future.result()
                page_results[page_num] = posts
        
        # Return structured data: list of pages, each containing posts
        # This preserves the website page structure
        structured_results = []
        for page_num in sorted(page_results.keys()):
            posts = page_results[page_num]
            filtered_posts = []
            for post in posts:
                if title_filter and post['title']:
                    if title_filter.lower() in post['title'].lower():
                        filtered_posts.append(post)
                elif not title_filter:
                    filtered_posts.append(post)
            
            if filtered_posts:
                structured_results.append({
                    'page_num': page_num,
                    'posts': filtered_posts
                })
        
        return structured_results, total_pages
    
    def extract_direct_urls(self, image_host_urls, max_workers=5):
        """Extract direct image URLs from image host pages with order preservation"""
        direct_urls = []
        url_results = {}  # Store results with index to maintain order
        
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            # Submit all tasks with their index
            future_to_index = {
                executor.submit(self.extractor.extract_direct_url, url): idx 
                for idx, url in enumerate(image_host_urls)
            }
            
            # Collect results as they complete
            for future in as_completed(future_to_index):
                idx = future_to_index[future]
                try:
                    direct_url = future.result()
                    if direct_url:
                        url_results[idx] = direct_url
                except Exception as e:
                    pass  # Skip failed extractions
        
        # Reconstruct in original order
        for idx in sorted(url_results.keys()):
            direct_urls.append(url_results[idx])
        
        return direct_urls
    
    def save_results(self, results, output_file='vipergirls_links.txt'):
        """Save results to files"""
        # Save text format
        with open(output_file, 'w', encoding='utf-8') as f:
            for idx, post in enumerate(results, 1):
                f.write(f"\n{'='*80}\n")
                f.write(f"Post #{idx}\n")
                if post['title']:
                    f.write(f"Title: {post['title']}\n")
                f.write(f"Images: {post['count']}\n")
                f.write(f"{'-'*80}\n")
                for link in post['links']:
                    f.write(f"{link}\n")
        
        # Save JSON
        json_file = output_file.replace('.txt', '.json')
        with open(json_file, 'w', encoding='utf-8') as f:
            json.dump(results, f, indent=2, ensure_ascii=False)
        
        print(f"\n✓ Results saved to {output_file}")
        print(f"✓ JSON saved to {json_file}")
    
    def download_image(self, url, output_dir):
        """Download a single image"""
        try:
            filename = os.path.basename(urlparse(url).path)
            if not filename:
                filename = f"image_{hash(url)}.jpg"
            
            filepath = os.path.join(output_dir, filename)
            
            response = self.session.get(url, timeout=30, stream=True)
            response.raise_for_status()
            
            with open(filepath, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    f.write(chunk)
            
            return True
        except Exception as e:
            print(f"Error downloading {url}: {e}")
            return False


class InteractiveMenu:
    """Interactive menu with number-based selection"""
    
    def display_numbered_list(self, items, title="Select items"):
        """Display numbered list of items"""
        print(f"\n{title}")
        print("="*80)
        
        for idx, item in enumerate(items, 1):
            # Show full title without truncation
            print(f"{idx:3}. {item}")
        
        print("="*80)
    
    def select_multiple_by_numbers(self, items, title="Select items"):
        """Select multiple items by entering numbers"""
        if not items:
            return []
        
        self.display_numbered_list(items, title)
        
        print("\nEnter selection:")
        print("  - Single: 1")
        print("  - Multiple: 1,2,3")
        print("  - Range: 1-5")
        print("  - Mixed: 1,3-5,7")
        print("  - All: all")
        print("  - Cancel: press Enter without input")
        
        while True:
            selection = input("\nYour selection: ").strip().lower()
            
            if not selection:
                print("No selection made.")
                return []
            
            if selection == 'all':
                return list(range(len(items)))
            
            try:
                selected_indices = set()
                
                # Parse the selection
                parts = selection.split(',')
                for part in parts:
                    part = part.strip()
                    
                    if '-' in part:
                        # Range selection
                        start, end = part.split('-')
                        start = int(start.strip())
                        end = int(end.strip())
                        
                        if start < 1 or end > len(items) or start > end:
                            raise ValueError(f"Invalid range: {part}")
                        
                        selected_indices.update(range(start - 1, end))
                    else:
                        # Single number
                        num = int(part)
                        if num < 1 or num > len(items):
                            raise ValueError(f"Invalid number: {num}")
                        selected_indices.add(num - 1)
                
                if selected_indices:
                    # Show what was selected
                    print(f"\nSelected {len(selected_indices)} items:")
                    for idx in sorted(selected_indices)[:5]:
                        print(f"  • {items[idx]}")
                    if len(selected_indices) > 5:
                        print(f"  ... and {len(selected_indices) - 5} more")
                    
                    confirm = input("\nConfirm selection? (y/n): ").lower()
                    if confirm == 'y':
                        return sorted(list(selected_indices))
                    else:
                        print("\nLet's try again...")
                        continue
                else:
                    print("No valid selection.")
                    return []
                    
            except ValueError as e:
                print(f"Error: {e}")
                print("Please try again.")
                continue
    
    def select_single_by_number(self, items, title="Select an item"):
        """Select a single item by number"""
        if not items:
            return None
        
        self.display_numbered_list(items, title)
        
        while True:
            try:
                selection = input("\nEnter number (or press Enter to cancel): ").strip()
                
                if not selection:
                    return None
                
                num = int(selection)
                if num < 1 or num > len(items):
                    print(f"Please enter a number between 1 and {len(items)}")
                    continue
                
                return num - 1
                
            except ValueError:
                print("Please enter a valid number")
                continue


def main():
    import argparse
    import sys
    
    parser = argparse.ArgumentParser(description='ViperGirls Image Scraper')
    parser.add_argument('url', nargs='?', help='Thread URL')
    parser.add_argument('--title', '-t', help='Filter by post title')
    parser.add_argument('--cookies', '-c', default='cookies.txt', help='Cookies file')
    parser.add_argument('--output', '-o', default='vipergirls_links.txt', help='Output file')
    parser.add_argument('--extract-direct', '-e', action='store_true', help='Extract direct image URLs')
    parser.add_argument('--download', '-d', help='Download images to directory')
    parser.add_argument('--no-interactive', action='store_true', help='Disable interactive menu')
    
    args = parser.parse_args()
    
    # If URL not provided, prompt for it
    if not args.url:
        print("ViperGirls Image Scraper")
        print("="*80)
        args.url = input("Enter thread URL: ").strip()
        
        if not args.url:
            print("Error: URL is required!")
            sys.exit(1)
    
    # Initialize downloader
    downloader = ViperGirlsDownloader(cookies_file=args.cookies)
    
    # First, scrape all posts to get titles
    print("\nFetching thread to list all posts...")
    results = downloader.scrape_thread(args.url, title_filter=None)
    
    if not results:
        print("No posts found in thread!")
        sys.exit(1)
    
    # Filter results based on interactive selection or command line
    selected_results = []
    
    if args.title:
        # Command line title filter
        for post in results:
            if post['title'] and args.title.lower() in post['title'].lower():
                selected_results.append(post)
    elif not args.no_interactive:
        # Interactive menu with number selection
        menu = InteractiveMenu()
        
        # Prepare title list
        title_list = []
        for idx, post in enumerate(results):
            title = post['title'] if post['title'] else f"Untitled Post #{idx+1}"
            title_list.append(f"{title} ({post['count']} images)")
        
        print(f"\nFound {len(results)} posts with images across all pages")
        
        # Let user select posts
        selected_indices = menu.select_multiple_by_numbers(
            title_list, 
            title=f"Select posts to download (Total: {len(results)} posts)"
        )
        
        if not selected_indices:
            print("\nNo posts selected. Exiting.")
            sys.exit(0)
        
        selected_results = [results[i] for i in selected_indices]
    else:
        # No filter, get all
        selected_results = results
    
    # Summary
    print(f"\n{'='*80}")
    print(f"SUMMARY")
    print(f"{'='*80}")
    print(f"Posts selected: {len(selected_results)}")
    total_images = sum(post['count'] for post in selected_results)
    print(f"Total images: {total_images}")
    
    if selected_results:
        downloader.save_results(selected_results, args.output)
        
        # Ask about extraction if not specified
        if not args.extract_direct and not args.no_interactive:
            extract = input("\nExtract direct image URLs? (y/n): ").lower()
            if extract == 'y':
                args.extract_direct = True
        
        # Extract direct URLs if requested
        if args.extract_direct:
            all_links = []
            for post in selected_results:
                all_links.extend(post['links'])
            
            direct_urls = downloader.extract_direct_urls(all_links)
            
            # Save direct URLs
            direct_file = args.output.replace('.txt', '_direct.txt')
            with open(direct_file, 'w') as f:
                for url in direct_urls:
                    f.write(f"{url}\n")
            print(f"✓ Direct URLs saved to {direct_file}")
            
            # Ask about download if not specified
            if not args.download and not args.no_interactive:
                download = input("\nDownload images? (y/n): ").lower()
                if download == 'y':
                    download_dir = input("Download directory (default: images): ").strip()
                    args.download = download_dir if download_dir else 'images'
            
            # Download if requested
            if args.download:
                os.makedirs(args.download, exist_ok=True)
                print(f"\nDownloading {len(direct_urls)} images to {args.download}...")
                
                for idx, url in enumerate(direct_urls, 1):
                    print(f"  [{idx}/{len(direct_urls)}] Downloading...")
                    downloader.download_image(url, args.download)
                    time.sleep(0.5)
                
                print(f"✓ Download complete!")


if __name__ == "__main__":
    main()
