"""
Record real answers for the demo site: make demo-record. Costs a few cents.

The demo is the real web UI, replaying what this saves. READMEs of packages on PyPI
belong to their authors, so the demo gets those from PyPI and they are not saved.
"""

from __future__ import annotations

import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any

import httpx2

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from paipi.openrouter_models import DEFAULT_MODEL  # noqa: E402
from site_bench.__main__ import website  # noqa: E402

OUT = REPO / "paipi-app" / "demo"
QUERIES = [
    "parse fixed width cobol files",
    "terminal markdown viewer",
    "pdf tables",
    "sort laundry by color",
    "compare two sqlite databases",
    "roman-numeral-clock",
]
KEEP = [
    "name",
    "version",
    "summary",
    "package_exists",
    "license",
    "requires_python",
    "author",
    "package_url",
    "project_urls",
    "keywords",
    "search_model",
]


def trim(result: dict[str, Any]) -> dict[str, Any]:
    """Keep what the demo shows. Some packages have a whole license in that field."""
    kept = {k: result[k] for k in KEEP if result.get(k)}
    if "license" in kept:
        kept["license"] = kept["license"].strip().split("\n")[0][:60]
    return kept


def main() -> None:
    """Search, write a README and a package for every idea, and save it all."""
    model = {"model": DEFAULT_MODEL}
    env = {"OPENROUTER_MODEL": DEFAULT_MODEL, "OPENROUTER_MODELS": ""}
    data: dict[str, Any] = {
        "model": DEFAULT_MODEL,
        "recorded": date.today().isoformat(),
        "searches": [],
        "ideas": {},
    }
    packages = OUT / "packages"
    shutil.rmtree(packages, ignore_errors=True)
    packages.mkdir(parents=True)

    with (
        website(env, REPO / "paipi_cache.db") as base,
        httpx2.Client(base_url=base, timeout=1200) as http,
        ThreadPoolExecutor(4) as pool,
    ):

        def search(query: str) -> dict[str, Any]:
            params = {"q": query, "size": 12, **model}
            pages = []
            for more in (False, True):
                found = http.get("/api/search", params={**params, "more": more})
                found.raise_for_status()
                pages.append([trim(r) for r in found.json()["results"]])
            return {"query": query, "pages": pages}

        def write(idea: dict[str, Any]) -> None:
            name = idea["name"]
            meta = {**idea, "package_exists": False}
            readme = http.post("/api/readme", json=meta, params=model)
            if readme.status_code != 200:
                print(f"{name}: no README ({readme.text[:200]})")
                return
            entry: dict[str, Any] = {"readme": readme.text}
            data["ideas"][name] = entry
            built = http.post(
                "/api/generate_package",
                json={"readme_markdown": readme.text, "metadata": meta},
                params=model,
            )
            if built.status_code == 200:
                (packages / f"{name}.zip").write_bytes(built.content)
                entry["tests"] = built.headers.get("X-PAIPI-Tests", "skipped")
            else:
                entry["error"] = built.json().get("detail", "It did not work.")
            print(f"{name}: {entry.get('tests') or entry['error'][:200]}", flush=True)

        data["searches"] = list(pool.map(search, QUERIES))
        ideas = {
            r["name"]: r
            for s in data["searches"]
            for page in s["pages"]
            for r in page
            if not r.get("package_exists")
        }
        print(f"{len(ideas)} ideas")
        list(pool.map(write, ideas.values()))

    data["ideas"] = dict(sorted(data["ideas"].items()))
    text = json.dumps(data, indent=1, ensure_ascii=False)
    (OUT / "data.json").write_text(text + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
