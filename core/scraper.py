"""ViperGirls thread scraper and forum search."""
import re
import math
import time
import os
import logging
import requests
from bs4 import BeautifulSoup
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse

from .extractor import ImageHostExtractor, IMAGE_HOSTS

logger = logging.getLogger(__name__)


class ViperGirlsDownloader:
    BASE_URL = 'https://viper.to'

    def __init__(self, cookies_file=None):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
        adapter = requests.adapters.HTTPAdapter(pool_connections=10, pool_maxsize=10)
        self.session.mount('http://', adapter)
        self.session.mount('https://', adapter)
        self.extractor = ImageHostExtractor()
        if cookies_file and os.path.exists(cookies_file):
            self._load_cookies(cookies_file)

    def _load_cookies(self, path):
        try:
            with open(path) as f:
                cookies = {}
                for line in f:
                    if line.strip() and not line.startswith('#'):
                        parts = line.strip().split('\t')
                        if len(parts) >= 7:
                            cookies[parts[5]] = parts[6]
            self.session.cookies.update(cookies)
        except Exception as e:
            logger.warning("Cookie load failed: %s", e)

    def get_page(self, url):
        for attempt in range(3):
            try:
                r = self.session.get(url, timeout=30)
                r.raise_for_status()
                return r.text
            except Exception:
                if attempt < 2:
                    time.sleep(2)
        return None

    # ------------------------------------------------------------------ #
    #  Thread scraping
    # ------------------------------------------------------------------ #

    def extract_posts_with_titles(self, html):
        soup = BeautifulSoup(html, 'html.parser')
        posts = []
        for post in soup.find_all('li', class_='postbitlegacy'):
            if 'post_thanks_box' in post.get('id', ''):
                continue
            title = None
            for selector in [('h2', 'title'), ('div', 'title')]:
                el = post.find(selector[0], class_=selector[1])
                if el:
                    title = el.get_text(strip=True)
                    break
            if not title:
                el = post.find(class_=re.compile('title'))
                if el:
                    title = el.get_text(strip=True)
            content = post.find('blockquote', class_='postcontent')
            if not content:
                continue
            links = [
                a['href'] for a in content.find_all('a', href=True)
                if any(h in a['href'] for h in IMAGE_HOSTS)
            ]
            if links:
                posts.append({'title': title, 'links': links, 'count': len(links)})
        return posts

    def get_total_pages(self, html):
        soup = BeautifulSoup(html, 'html.parser')
        for tag in ('a', 'span'):
            el = soup.find(tag, class_='popupctrl')
            if el:
                m = re.search(r'Page \d+ of (\d+)', el.get_text())
                if m:
                    return int(m.group(1))
        return 1

    def scrape_thread(self, thread_url, title_filter=None, progress_callback=None):
        base_url = re.sub(r'/page\d+', '', thread_url)
        html = self.get_page(base_url)
        if not html:
            return [], 1
        total_pages = self.get_total_pages(html)

        page_results = {}

        def fetch_page(n):
            if progress_callback:
                progress_callback(n, total_pages)
            if n == 1:
                return n, self.extract_posts_with_titles(html)
            page_html = self.get_page(f"{base_url}/page{n}")
            return n, self.extract_posts_with_titles(page_html) if page_html else []

        with ThreadPoolExecutor(max_workers=5) as ex:
            for fut in as_completed({ex.submit(fetch_page, n): n for n in range(1, total_pages + 1)}):
                n, posts = fut.result()
                page_results[n] = posts

        structured = []
        for n in sorted(page_results):
            posts = page_results[n]
            if title_filter:
                posts = [p for p in posts if p['title'] and title_filter.lower() in p['title'].lower()]
            if posts:
                structured.append({'page_num': n, 'posts': posts})
        return structured, total_pages

    def extract_direct_urls(self, urls, max_workers=5):
        results = {}
        with ThreadPoolExecutor(max_workers=max_workers) as ex:
            fmap = {ex.submit(self.extractor.extract_direct_url, u): i for i, u in enumerate(urls)}
            for fut in as_completed(fmap):
                i = fmap[fut]
                try:
                    u = fut.result()
                    if u:
                        results[i] = u
                except Exception:
                    pass
        return [results[i] for i in sorted(results)]

    # ------------------------------------------------------------------ #
    #  Forum search
    # ------------------------------------------------------------------ #

    def search_forum(self, query, forum_id=304, show_threads=True):
        """Run a new search. Returns (results, searchid, total_pages, per_page)."""
        params = {
            'do': 'process', 'q': query,
            'showposts': '0' if show_threads else '1',
            's': '', 'securitytoken': 'guest',
            'contenttype': 'vBForum_Post',
            'forumchoice[]': str(forum_id),
            'childforums': '1', 'exactname': '1',
        }
        try:
            r = self.session.get(f'{self.BASE_URL}/search.php', params=params, timeout=30)
            r.raise_for_status()
        except Exception as e:
            logger.warning("[VG] search failed: %s", e)
            return [], None, 1, 50

        m = re.search(r'searchid=(\d+)', r.url)
        searchid = m.group(1) if m else None
        results, total_pages, per_page = self._parse_search_results(r.text)
        return results, searchid, total_pages, per_page

    def search_forum_page(self, searchid, page=1, per_page=50):
        """Fetch a subsequent page of an existing search."""
        try:
            r = self.session.get(
                f'{self.BASE_URL}/search.php',
                params={'searchid': searchid, 'pp': per_page, 'page': page},
                timeout=30
            )
            r.raise_for_status()
        except Exception as e:
            logger.warning("[VG] search page %s failed: %s", page, e)
            return [], 1, per_page
        results, total_pages, pp = self._parse_search_results(r.text)
        return results, total_pages, pp

    def _parse_search_results(self, html):
        soup = BeautifulSoup(html, 'html.parser')
        results = []
        for item in soup.select('li.threadbit, li[id^="thread_"]'):
            title_tag = item.select_one('a[id^="thread_title_"]')
            if not title_tag:
                continue
            href = title_tag.get('href', '')
            if href and not href.startswith('http'):
                href = f'{self.BASE_URL}/' + href.lstrip('/')
            prefix_tag = item.select_one('span[id^="thread_prefix_"]')
            prefix = prefix_tag.get_text(strip=True).strip('[]') if prefix_tag else ''
            author_tag = item.select_one('.author a.username, span.label a')
            replies = views = ''
            for stat in item.select('ul.threadstats li'):
                t = stat.get_text(strip=True)
                if t.startswith('Replies:'):
                    replies = t[len('Replies:'):].strip()
                elif t.lower().startswith('views:'):
                    views = t.split(':', 1)[1].strip()
            results.append({
                'title': title_tag.get_text(strip=True),
                'prefix': prefix,
                'url': href,
                'author': author_tag.get_text(strip=True) if author_tag else '',
                'replies': replies,
                'views': views,
            })

        total_pages, per_page = 1, 50
        ctrl = soup.select_one('a.popupctrl')
        if ctrl:
            m = re.search(r'Page \d+ of (\d+)', ctrl.get_text())
            if m:
                total_pages = int(m.group(1))
        stats = soup.select_one('#postpagestats, #threadpagestats, .pagestats')
        if stats:
            m = re.search(r'(\d[\d,]*)\s+to\s+(\d[\d,]*)\s+of\s+([\d,]+)', stats.get_text())
            if m:
                s, e, tot = (int(x.replace(',', '')) for x in m.groups())
                pp = e - s + 1
                if pp > 0:
                    per_page = pp
                    total_pages = math.ceil(tot / pp)
        return results, total_pages, per_page

    # ------------------------------------------------------------------ #
    #  Download
    # ------------------------------------------------------------------ #

    def download_image(self, url, output_dir):
        try:
            filename = os.path.basename(urlparse(url).path) or f"image_{hash(url)}.jpg"
            r = self.session.get(url, timeout=30, stream=True)
            r.raise_for_status()
            with open(os.path.join(output_dir, filename), 'wb') as f:
                for chunk in r.iter_content(8192):
                    f.write(chunk)
            return True
        except Exception as e:
            logger.warning("[VG] download error %s: %s", url[:60], e)
            return False


class AdultPhotoSetsScraper:
    BASE_URL = 'https://adultphotosets.best'
    RESULTS_PER_PAGE = 10

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Referer': 'https://adultphotosets.best/',
        })

    def _post(self, url, data):
        for attempt in range(3):
            try:
                r = self.session.post(url, data=data, timeout=20)
                r.raise_for_status()
                return r.text
            except Exception:
                if attempt < 2:
                    time.sleep(1)
        return None

    def _get(self, url):
        for attempt in range(3):
            try:
                r = self.session.get(url, timeout=20)
                r.raise_for_status()
                return r.text
            except Exception:
                if attempt < 2:
                    time.sleep(1)
        return None

    def search_all(self, query):
        """Fetch all results from search API + tag page, merged and deduped by URL."""
        results, total_pages = self.search(query, 1)
        all_search = list(results)
        logger.debug("[APS] search page 1/%d → %d results", total_pages, len(results))
        for page in range(2, total_pages + 1):
            try:
                more, _ = self.search(query, page)
                if more:
                    all_search.extend(more)
                    logger.debug("[APS] search page %d/%d → +%d results", page, total_pages, len(more))
            except Exception as e:
                logger.warning("[APS] search page %d failed: %s", page, e)
                break

        try:
            tag_results = self.get_tag_results(query)
            logger.debug("[APS] tag page → %d results", len(tag_results))
        except Exception as e:
            logger.warning("[APS] tag fetch failed: %s", e)
            tag_results = []

        seen_urls = set()
        merged = []
        for r in all_search:
            if r['url'] not in seen_urls:
                seen_urls.add(r['url'])
                merged.append(r)
        tag_extras = 0
        for r in tag_results:
            if r['url'] not in seen_urls:
                seen_urls.add(r['url'])
                merged.append(r)
                tag_extras += 1
        logger.info("[APS] search_all '%s' → %d total (%d from search, +%d from tag)",
                    query, len(merged), len(merged) - tag_extras, tag_extras)
        return merged

    def search(self, query, page=1):
        """Search adultphotosets.best sorted by date desc. Returns (results, total_pages)."""
        # All category IDs except 22 (0-day xxx videos)
        allowed_cats = ['24', '33', '34', '17', '15', '32', '10', '12', '16', '13', '14']
        base = [
            ('do', 'search'), ('subaction', 'search'),
            ('search_start', str(page - 1)), ('full_search', '1'),
            ('result_from', str((page - 1) * self.RESULTS_PER_PAGE + 1)),
            ('story', query), ('sortby', 'date'), ('resorder', 'desc'),
            ('searchdate', '0'), ('beforeafter', 'after'),
        ]
        data = base + [('catlist[]', c) for c in allowed_cats]
        html = self._post(f'{self.BASE_URL}/index.php?do=search', data)
        if not html:
            return [], 1
        return self._parse_search(html)

    def _parse_search(self, html):
        soup = BeautifulSoup(html, 'html.parser')
        results = []
        for article in soup.select('article.story'):
            h2 = article.find('h2', class_='title')
            link = h2.find('a') if h2 else None
            if not link:
                continue
            url = link['href']
            title = link.get_text(strip=True)
            cat_div = article.find('div', class_='category')
            category = cat_div.get_text(strip=True) if cat_div else ''
            thumb = article.find('img')
            thumb_url = ''
            if thumb:
                src = thumb.get('data-src') or thumb.get('src', '')
                if src and not src.startswith('http'):
                    src = self.BASE_URL + src
                thumb_url = src
            results.append({'title': title, 'url': url, 'category': category, 'thumb': thumb_url})

        total_pages = 1
        nav = soup.find('div', class_='navigation')
        if nav:
            pages_div = nav.find('div', class_='pages')
            if pages_div:
                nums = re.findall(r'list_submit\((\d+)\)', str(pages_div))
                if nums:
                    total_pages = max(int(n) for n in nums)
        return results, total_pages

    def get_tag_results(self, query):
        """Fetch all results from the tag page for a query. Returns list of {title, url, category}."""
        from urllib.parse import quote
        tag_slug = quote(query.title())  # e.g. "scarlett alexis" -> "Scarlett%20Alexis"
        base = f"{self.BASE_URL}/tags/{tag_slug}/"

        def fetch_page(n):
            url = base if n == 1 else f"{base}page/{n}/"
            html = self._get(url)
            if not html:
                return [], 0
            soup = BeautifulSoup(html, 'html.parser')
            results = []
            for article in soup.select('article.story'):
                h2 = article.find('h2', class_='title')
                link = h2.find('a') if h2 else None
                if not link:
                    continue
                cat_div = article.find('div', class_='category')
                results.append({
                    'title': link.get_text(strip=True),
                    'url': link['href'],
                    'category': cat_div.get_text(strip=True) if cat_div else '',
                })
            # parse total pages from nav
            total = 1
            nav = soup.find('div', class_='navigation')
            if nav:
                pages_div = nav.find('div', class_='pages')
                if pages_div:
                    nums = re.findall(r'/page/(\d+)/', str(pages_div))
                    if nums:
                        total = max(int(n) for n in nums)
            return results, total

        first, total_pages = fetch_page(1)
        all_results = list(first)
        for page in range(2, total_pages + 1):
            more, _ = fetch_page(page)
            if more:
                all_results.extend(more)
        return all_results

    def get_post_links(self, post_url):
        """Extract image host links from a post page."""
        html = self._get(post_url)
        if not html:
            return []
        soup = BeautifulSoup(html, 'html.parser')
        content = (soup.find('div', class_='full_story')
                   or soup.find('article')
                   or soup.find('div', id='dle-content'))
        if not content:
            return []
        return [
            a['href'] for a in content.find_all('a', href=True)
            if any(h in a['href'] for h in IMAGE_HOSTS)
        ]
