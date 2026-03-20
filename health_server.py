#!/usr/bin/env python3
"""Health check server for Render.com"""

import json
import os
import time
import threading
import logging
import requests
from http.server import HTTPServer, BaseHTTPRequestHandler

logger = logging.getLogger(__name__)

_start_time = time.time()
_bot_name = "unknown"


def _fetch_bot_name():
    global _bot_name
    token = os.getenv('TELEGRAM_BOT_TOKEN', '')
    if not token:
        return
    try:
        r = requests.get(f'https://api.telegram.org/bot{token}/getMe', timeout=10)
        data = r.json()
        if data.get('ok'):
            _bot_name = data['result'].get('username', 'unknown')
    except Exception as e:
        logger.warning(f"Could not fetch bot name: {e}")


class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/health':
            payload = json.dumps({
                "status": "ok",
                "bot": _bot_name,
                "connected": True,
                "uptime": round(time.time() - _start_time, 9),
            }).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(payload)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format, *args):
        pass


def start_health_server(port=10000):
    _fetch_bot_name()
    server = HTTPServer(('0.0.0.0', port), HealthCheckHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    logger.info(f"Health check server started on port {port}")
    return server
