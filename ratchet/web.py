"""The local web server under the storyboard and the dashboard: files with HTTP Range, for one person on this computer.
ponytail: stdlib http.server, bound to 127.0.0.1 -- not for anything public."""
from __future__ import annotations

import http.server
from pathlib import Path

LOCAL = {"localhost", "127.0.0.1", "[::1]"}
MOST_BYTES = 5_000_000


class FileHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def parse_request(self) -> bool:
        """Refuse any other Host: a web page can point its own domain at 127.0.0.1 and read what we serve."""
        if not super().parse_request():
            return False
        if self.headers.get("Host", "").rsplit(":", 1)[0] not in LOCAL:
            self.send_error(403, "local use only")
            return False
        origin = self.headers.get("Origin")
        if self.command != "GET" and origin and origin != f"http://{self.headers['Host']}":
            self.send_error(403, "not from another site")
            return False
        return True

    def body(self) -> bytes:
        return self.rfile.read(min(int(self.headers.get("Content-Length", 0)), MOST_BYTES))

    def send_head(self):  # Range support: Chrome won't seek a <video> without 206 responses
        rng = self.headers.get("Range")
        path = Path(self.translate_path(self.path))
        self._left = None
        if not rng or not path.is_file():
            return super().send_head()
        size = path.stat().st_size
        a, _, b = rng.removeprefix("bytes=").partition("-")
        try:
            start = int(a) if a else max(0, size - int(b))
            end = min(int(b), size - 1) if a and b else size - 1
        except ValueError:
            start, end = size, 0
        if not 0 <= start <= end:
            self.send_error(416)
            return None
        f = path.open("rb")
        f.seek(start)
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(str(path)))
        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()
        self._left = end - start + 1
        return f

    def copyfile(self, src, dst):
        try:
            if self._left is None:
                return super().copyfile(src, dst)
            while self._left > 0 and (chunk := src.read(min(1 << 16, self._left))):
                dst.write(chunk)
                self._left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass        # the browser moved on: it seeked, or closed the page


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 128        # the default of 5 drops part of a page that asks for its scripts and pictures at once


def listen(handler, port: int) -> http.server.ThreadingHTTPServer:
    try:
        return Server(("127.0.0.1", port), handler)
    except OSError as e:
        raise SystemExit(f"port {port} is in use: is it already open in another terminal? (--port picks another): {e}") from e
