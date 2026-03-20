"""Image host extractors — resolve image host page URLs to direct image URLs."""
import re
import logging
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

from .hosts import HOST_MAP, IMAGE_HOSTS  # re-export IMAGE_HOSTS for other modules

__all__ = ['ImageHostExtractor', 'IMAGE_HOSTS']

logger = logging.getLogger(__name__)


class ImageHostExtractor:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
        adapter = requests.adapters.HTTPAdapter(pool_connections=20, pool_maxsize=20)
        self.session.mount('http://', adapter)
        self.session.mount('https://', adapter)

    # ------------------------------------------------------------------ #
    #  Helpers
    # ------------------------------------------------------------------ #

    def _get(self, url, **kwargs):
        r = self.session.get(url, timeout=10, **kwargs)
        r.raise_for_status()
        return r

    def _soup(self, url, **kwargs):
        return BeautifulSoup(self._get(url, **kwargs).text, 'html.parser')

    def _og(self, soup):
        meta = soup.find('meta', property='og:image')
        return meta['content'] if meta and meta.get('content') else None

    def _clean_thumb(self, src):
        """Strip thumbnail suffixes to get full-size URL."""
        return re.sub(r'(\.|_)(md|th|tn|thumbnail|preview)(\.|_)', r'\1\3', src, flags=re.I)

    # ------------------------------------------------------------------ #
    #  Per-host extractors
    # ------------------------------------------------------------------ #

    def extract_imx_to(self, url):
        try:
            soup = self._soup(url)
            # Direct image
            img = soup.find('img', id='iimg') or soup.find('img', class_='centred')
            if img and img.get('src'):
                return img['src']
            # Continue form (age gate)
            btn = soup.find('input', {'name': 'imgContinue'})
            if btn:
                form = btn.find_parent('form')
                if form:
                    form_url = urljoin(url, form.get('action', url))
                    data = {i.get('name'): i.get('value', '') for i in form.find_all('input') if i.get('name')}
                    r = self.session.post(form_url, data=data, timeout=10)
                    soup = BeautifulSoup(r.text, 'html.parser')
                    img = soup.find('img', id='iimg') or soup.find('img', class_='centred')
                    if img and img.get('src'):
                        return img['src']
            img = soup.find('img', id='image')
            if img and img.get('src'):
                return img['src']
            return self._og(soup)
        except Exception:
            return None

    def extract_imagebam(self, url):
        try:
            # Set nsfw cookie to skip interstitial
            self.session.cookies.set('nsfw_inter', '1', domain='www.imagebam.com')
            soup = self._soup(url)
            img = soup.find('img', class_='main-image')
            if img and img.get('src'):
                return img['src']
            # Fallback: largest img on page
            for candidate in soup.find_all('img'):
                src = candidate.get('src', '')
                if any(src.lower().endswith(e) for e in ('.jpg', '.jpeg', '.png', '.webp')):
                    return src
            return self._og(soup)
        except Exception:
            return None

    def extract_pixhost(self, url):
        try:
            soup = self._soup(url)
            # Try pswp_items script data first (most reliable)
            for script in soup.find_all('script'):
                text = script.string or ''
                if 'pswp_items' in text:
                    urls = re.findall(r'https?://[^\s"\']+\.(?:jpg|jpeg|png|webp)', text, re.I)
                    if urls:
                        best = next((u for u in urls if '/thumbs/' not in u and '/show/' not in u), urls[0])
                        if '/show/' not in best:
                            return best
            img = soup.find('img', id='image') or soup.find('img', id='show_image') or \
                  soup.find('img', class_='image-center')
            if img and img.get('src') and '/show/' not in img['src']:
                src = img['src']
                # Convert thumb URL to full image
                if '/thumbs/' in src:
                    src = src.replace('//t', '//img').replace('/thumbs/', '/images/')
                return src
            return self._og(soup)
        except Exception:
            return None

    def extract_vipr_im(self, url):
        try:
            headers = {
                'Referer': 'https://vipr.im/',
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
                'Accept-Language': 'en-US,en;q=0.5',
            }
            r = self.session.get(url, timeout=10, headers=headers)
            r.raise_for_status()
            soup = BeautifulSoup(r.text, 'html.parser')
            img = soup.find('img', class_='pic')
            if img and img.get('src'):
                return img['src']
            for img in soup.find_all('img'):
                src = img.get('src', '')
                if 'vipr.im' in src and any(src.lower().endswith(e) for e in ('.jpg', '.jpeg', '.png', '.gif', '.webp')):
                    return src
            og = self._og(soup)
            if not og:
                logger.warning("vipr.im no image found. status=%d url=%s body=%r",
                               r.status_code, url, r.text[:200])
            return og
        except Exception as e:
            logger.warning("vipr.im extract error: %s url=%s", e, url)
            return None

    def extract_postimg(self, url):
        try:
            soup = self._soup(url)
            img = soup.find('img', id='main-image') or soup.find('img', class_='main-image')
            return (img['src'] if img and img.get('src') else None) or self._og(soup)
        except Exception:
            return None

    def extract_imgbox(self, url):
        try:
            # Direct image URL
            if re.search(r'\.(jpg|jpeg|png|gif|webp)$', url, re.I):
                return url
            soup = self._soup(url)
            img = soup.find('img', id='img')
            return (img['src'] if img and img.get('src') else None) or self._og(soup)
        except Exception:
            return None

    def extract_imagetwist(self, url):
        try:
            soup = self._soup(url)
            img = soup.find('img', class_='pic') or soup.find('img', id='img_obj')
            if img and img.get('src'):
                return img['src']
            # Fallback: find img whose src contains the page filename
            parts = url.rstrip('/').split('/')
            filename = parts[-1] if parts else ''
            if filename:
                candidate = soup.find('img', src=re.compile(re.escape(filename), re.I))
                if candidate and candidate.get('src') and candidate['src'] != url:
                    return candidate['src']
            return self._og(soup)
        except Exception:
            return None

    def extract_turboimagehost(self, url):
        try:
            soup = self._soup(url)
            img = soup.find('img', id='imageid') or soup.find('img', class_='centred_resized') \
                  or soup.find('img', class_='main-image')
            return (img['src'] if img and img.get('src') else None) or self._og(soup)
        except Exception:
            return None

    def extract_imgur(self, url):
        if re.search(r'\.(jpg|jpeg|png|gif|webp)$', url, re.I):
            return url
        try:
            return self._og(self._soup(url))
        except Exception:
            return None

    def extract_fastpic(self, url):
        try:
            soup = self._soup(url)
            # /big/ images are full size
            for img in soup.find_all('img'):
                src = img.get('src', '')
                if '/big/' in src:
                    return src
            img = soup.find('img', id='image')
            if img and img.get('src'):
                return img['src']
            return self._og(soup)
        except Exception:
            return None

    def extract_imgxxt(self, url):
        try:
            soup = self._soup(url)
            link = soup.find('link', rel='image_src')
            if link and link.get('href'):
                return link['href']
            meta = soup.find('meta', property='og:image')
            if meta and meta.get('content'):
                return meta['content']
            img = soup.select_one('.image-viewer-container img')
            if img and img.get('src'):
                return img['src']
            return self._og(soup)
        except Exception:
            return None

    def extract_imgdrive(self, url):
        try:
            soup = self._soup(url)
            # Check og:image and try to upgrade small -> big
            og = soup.find('meta', property='og:image')
            if og and og.get('content'):
                thumb = og['content']
                if '/small/' in thumb:
                    hd = thumb.replace('/small/', '/big/')
                    try:
                        self._get(hd)  # verify it exists
                        return hd
                    except Exception:
                        pass
                return thumb
            img = soup.find('img', class_='centred_resized') or soup.find('img', class_='main-image') \
                  or soup.find('img', class_='pic') or soup.find('img', id='myImage') \
                  or soup.find('img', id='main_image')
            if img and img.get('src'):
                return img['src']
            return self._og(soup)
        except Exception:
            return None

    def extract_pimpandhost(self, url):
        try:
            soup = self._soup(url)
            wrapper = soup.find(class_='main-image-wrapper')
            if wrapper and wrapper.get('data-src'):
                return wrapper['data-src']
            img = soup.find('img', class_='main-image') or soup.find('img', id='main-image')
            if img and img.get('src'):
                return self._clean_thumb(img['src'])
            return self._og(soup)
        except Exception:
            return None

    def extract_imagevenue(self, url):
        try:
            soup = self._soup(url)
            img = soup.find('img', class_='card-img-top') or soup.find('img', id='main-image')
            if img and img.get('src'):
                return img['src']
            # Large image heuristic
            for candidate in soup.find_all('img'):
                src = candidate.get('src', '')
                if any(src.lower().endswith(e) for e in ('.jpg', '.jpeg', '.png', '.webp')):
                    return src
            return self._og(soup)
        except Exception:
            return None

    def extract_via_og_image(self, url):
        """Generic fallback."""
        try:
            return self._og(self._soup(url))
        except Exception:
            return None

    # ------------------------------------------------------------------ #
    #  Dispatcher
    # ------------------------------------------------------------------ #

    def extract_direct_url(self, url):
        """Resolve an image host page URL to a direct image URL."""
        for domain, method_name in HOST_MAP:
            if domain in url:
                return getattr(self, method_name)(url)
        return self.extract_via_og_image(url)
