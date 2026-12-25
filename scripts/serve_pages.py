"""Serve pages/ at /paipi/, where GitHub Pages has it."""

from __future__ import annotations

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PAGES = Path(__file__).resolve().parent.parent / "pages"
PORT = 8900


class Handler(SimpleHTTPRequestHandler):
    """Take /paipi off the path."""

    def translate_path(self, path: str) -> str:
        """Map a URL to a file."""
        if not path.startswith("/paipi/"):
            return str(PAGES / "not-found")
        return super().translate_path(path.removeprefix("/paipi"))

    def __init__(self, *args: object) -> None:
        super().__init__(*args, directory=str(PAGES))  # type: ignore[arg-type]


if __name__ == "__main__":
    print(f"http://localhost:{PORT}/paipi/")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
