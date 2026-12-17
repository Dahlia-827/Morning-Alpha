import json
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import update_news as news

PORT = 8765
HOME = f"http://127.0.0.1:{PORT}/"
state = "idle"


def refresh_loop():
    global state
    while True:
        due = news.read_cache().get("updated_epoch", 0) + news.INTERVAL
        delay = due - time.time()
        if 0 < delay <= news.INTERVAL:
            time.sleep(min(delay, 60))
            continue
        state = "updating"
        try:
            state = "idle" if news.refresh() else "retry"
        except Exception:
            state = "retry"
        if state == "retry":
            time.sleep(news.RETRY)


class LocalServer(ThreadingHTTPServer):
    # Windows permits multiple listeners on a reused port.
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        if sys.stderr:
            super().log_message(*args)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ("/", "/index.html"):
            body = (news.ROOT / "index.html").read_bytes()
            mime = "text/html"
        elif path in ("/news_cache.json", "/api/news"):
            body = json.dumps(dict(news.read_cache(), state=state), ensure_ascii=False).encode()
            mime = "application/json"
        elif path == "/health":
            body = b"Morning Alpha"
            mime = "text/plain"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def main():
    show = "--background" not in sys.argv
    try:
        server = LocalServer(("127.0.0.1", PORT), Handler)
    except OSError:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(HOME + "health", timeout=3) as response:
            if response.read(20) != b"Morning Alpha":
                raise
        if show:
            webbrowser.open(HOME)
        return
    threading.Thread(target=refresh_loop, daemon=True).start()
    if show:
        threading.Timer(0.3, webbrowser.open, args=(HOME,)).start()
    with server:
        server.serve_forever()


if __name__ == "__main__":
    main()
