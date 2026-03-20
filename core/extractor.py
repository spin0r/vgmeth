"""Image host extractors — resolve image host page URLs to direct image URLs."""
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

from .hosts import HOST_MAP, IMAGE_HOSTS  # re-export IMAGE_HOSTS for other modules

__all__ = ['ImageHostExtractor', 'IMAGE_HOSTS']


class ImageHostExtractor:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
        # Pool size matches max_workers (15) to avoid "Connection pool is full" warnings
        adapter = requests.adapters.HTTPAdapter(pool_connections=20, pool_maxsize=20)
        self.session.mount('http://', adapter)
        self.session.mount('https://', adapter)

    # ------------------------------------------------------------------ #
    #  Helpers
    # ------------------------------------------------------------------ #

    def _get(self, url):
        r = self.session.get(url, timeout=10)
        r.raise_for_status()
        return BeautifulSoup(r.text, 'html.parser')

    def _og(self, soup):
        meta = soup.find('meta', property='og:image')
        return meta['content'] if meta and meta.get('content') else None

    # ------------------------------------------------------------------ #
    #  Per-host extractors
    # ------------------------------------------------------------------ #

    def extract_imx_to(self, url):
        try:
            soup = self._get(url)
            img = soup.find('img', id='iimg') or soup.find('img', class_='centred')
            if img and img.get('src'):
                return img['src']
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
            img = soup.find('img', {'id': 'image'})
            if img and img.get('src'):
                return img['src']
            return self._og(soup)
        except Exception:
            return None

    def extract_imagebam(self, url):
        try:
            soup = self._get(url)
            img = soup.find('img', {'class': 'main-image'})
            return (img['src'] if img and img.get('src') else None) or self._og(soup)
        except Exception:
            return None

    def extract_pixhost(self, url):
        try:
            soup = self._get(url)
            img = soup.find('img', {'id': 'image'})
            return (img['src'] if img and img.get('src') else None) or self._og(soup)
        except Exception:
            return None

    def extract_vipr_im(self, url):
        try:
            soup = self._get(url)
            for img in soup.find_all('img'):
                src = img.get('src', '')
                if 'vipr.im' in src and any(src.lower().endswith(e) for e in ('.jpg', '.jpeg', '.png', '.gif', '.webp')):
                    return src
            return self._og(soup)
        except Exception:
            return None

    def extract_postimg(self, url):
        try:
            soup = self._get(url)
            img = soup.find('img', {'id': 'main-image'}) or soup.find('img', {'class': 'main-image'})
            return (img['src'] if img and img.get('src') else None) or self._og(soup)
        except Exception:
            return None

    def extract_imgbox(self, url):
        try:
            soup = self._get(url)
            img = soup.find('img', {'id': 'img'})
            return (img['src'] if img and img.get('src') else None) or self._og(soup)
        except Exception:
            return None

    def extract_imagetwist(self, url):
        try:
            soup = self._get(url)
            img = soup.find('img', {'class': 'pic'}) or soup.find('img', {'id': 'img_obj'})
            return (img['src'] if img and img.get('src') else None) or self._og(soup)
        except Exception:
            return None

    def extract_turboimagehost(self, url):
        try:
            soup = self._get(url)
            img = soup.find('img', {'id': 'imageid'}) or soup.find('img', {'class': 'centred_resized'})
            return (img['src'] if img and img.get('src') else None) or self._og(soup)
        except Exception:
            return None

    def extract_imgur(self, url):
        # Direct image URLs need no extraction
        if any(url.endswith(e) for e in ('.jpg', '.jpeg', '.png', '.gif', '.webp')):
            return url
        try:
            return self._og(self._get(url))
        except Exception:
            return None

    def extract_via_og_image(self, url):
        """Generic fallback for unknown hosts."""
        try:
            return self._og(self._get(url))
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
