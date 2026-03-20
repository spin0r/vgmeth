"""Paste service uploader."""
import asyncio
import io
import json
import logging
import aiohttp

logger = logging.getLogger(__name__)


async def upload_to_paste(content: str, expiry_days: int = 1, service: str = "pb") -> dict:
    url = "https://pb.dotrhelvetican.workers.dev" if service == "pb" else "https://shz.al"
    try:
        form = aiohttp.FormData()
        form.add_field('c', io.BytesIO(content.encode('utf-8')),
                       filename='paste.txt', content_type='text/plain')
        form.add_field('e', f"{expiry_days}d")
        async with aiohttp.ClientSession() as session:
            async with session.post(url, data=form, timeout=aiohttp.ClientTimeout(total=60)) as resp:
                text = await resp.text()
                if resp.status == 200:
                    result = json.loads(text)
                    return {'success': True, 'url': result.get('url'),
                            'manage_url': result.get('manageUrl'), 'service': service}
                return {'success': False, 'error': text[:100]}
    except asyncio.TimeoutError:
        return {'success': False, 'error': 'Upload timeout'}
    except Exception as e:
        logger.error(f"Upload error: {e}")
        return {'success': False, 'error': str(e)}
