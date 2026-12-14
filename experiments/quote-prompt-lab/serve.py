"""Serve the lab and auto-save the owner's marks.

    python3 serve.py [folder] [port]     # default: trial-runs/quote-prompt-lab, 8765, 127.0.0.1 only

Static files from the folder, plus one write: POST /autosave stores the body as gold.json in that
folder (checked as JSON, 5 MB cap, written atomically). The client never names a path. Throwaway tool
for this lab: it is not part of Bristlenose.
"""
import json
import os
import sys
import tempfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / "trial-runs" / "quote-prompt-lab").resolve()
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8765
CAP = 5 * 1024 * 1024


class H(SimpleHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/autosave":
            self.send_error(404)
            return
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > CAP:
            self.send_error(413)
            return
        body = self.rfile.read(n)
        try:
            if not isinstance(json.loads(body), dict):
                raise ValueError
        except ValueError:
            self.send_error(400)
            return
        fd, tmp = tempfile.mkstemp(dir=ROOT, prefix=".gold-", suffix=".tmp")
        with os.fdopen(fd, "wb") as f:
            f.write(body)
        os.replace(tmp, ROOT / "gold.json")
        self.send_response(204)
        self.end_headers()

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print(f"serving {ROOT} on http://127.0.0.1:{PORT}/lab.html, autosave -> {ROOT / 'gold.json'}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), partial(H, directory=str(ROOT))).serve_forever()
