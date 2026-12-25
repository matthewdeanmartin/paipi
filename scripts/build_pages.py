"""
Put the home page and the built demo together in pages/, as GitHub Pages serves them.

Run by make pages, after the demo build. The home page uses the demo's stylesheet.
"""

from __future__ import annotations

import shutil
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SITE = "https://matthewdeanmartin.github.io/paipi/"


def main() -> None:
    """Build pages/ from scratch."""
    pages = REPO / "pages"
    shutil.rmtree(pages, ignore_errors=True)
    shutil.copytree(REPO / "homepage", pages)
    shutil.copytree(REPO / "paipi-app/dist/demo/browser", pages / "demo")

    (styles,) = (pages / "demo").glob("styles-*.css")
    # The app is made for the root of a site. index.html has some of the CSS in it.
    for file in (styles, pages / "demo" / "index.html"):
        text = file.read_text(encoding="utf-8").replace("url(/uswds/", "url(uswds/")
        file.write_text(text, encoding="utf-8", newline="\n")

    index = pages / "index.html"
    html = index.read_text(encoding="utf-8")
    html = html.replace("{{styles}}", f"demo/{styles.name}")
    index.write_text(html, encoding="utf-8", newline="\n")

    urls = "".join(f"  <url><loc>{SITE}{path}</loc></url>\n" for path in ("", "demo/"))
    (pages / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{urls}</urlset>\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"Built {pages}")


if __name__ == "__main__":
    main()
