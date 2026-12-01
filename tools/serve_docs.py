"""Preview the explainer in docs/ as GitHub Pages will serve it, with byte ranges so the film can be scrubbed.

    python3 tools/serve_docs.py        # the site in docs/; then open http://127.0.0.1:8020
"""
import re
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DOCS), **kwargs)

    def log_message(self, *args):
        pass

    def do_GET(self):
        span = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        file = Path(self.translate_path(self.path))
        if not span or not file.is_file():
            return super().do_GET()
        size = file.stat().st_size
        start = int(span.group(1)) if span.group(1) else max(0, size - int(span.group(2)))
        end = min(size - 1, int(span.group(2))) if span.group(1) and span.group(2) else size - 1
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(str(file)))
        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()
        with file.open("rb") as source:
            source.seek(start)
            self.wfile.write(source.read(end - start + 1))


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8020
    print(f"The explainer at http://127.0.0.1:{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
