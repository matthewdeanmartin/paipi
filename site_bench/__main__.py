"""
Benchmark models by using the website with them: search, README, package.

This tests how well the site works with a model, not how good the packages are and
not what the model knows about PyPI (that is pypi_bench). See README.md.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import io
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import tomllib
import zipfile
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx2

from paipi.openrouter_models import DEFAULT_MODEL
from site_bench import stub

# Models that are told a package is made up tend to say so, which makes for a useless
# README and a useless package.
DISCLAIMER = re.compile(
    r"fictional|fictitious|hypothetical|does not (yet )?exist|placeholder",
    re.IGNORECASE,
)
REPO = Path(__file__).resolve().parent.parent
SIZE = 10


@dataclass
class Run:
    """What happened when one model went through one case."""

    model: str
    query: str
    checks: dict[str, bool] = field(default_factory=dict)
    seconds: dict[str, float] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    invented: int | None = None

    def check(self, name: str, ok: bool, note: str = "") -> bool:
        """Record a check, and why it failed."""
        self.checks[name] = ok
        if not ok:
            self.notes.append(f"{name}: {note}" if note else name)
        return ok


@contextlib.contextmanager
def website(extra_env: dict[str, str], index: Path | None) -> Iterator[str]:
    """Run the site in an empty folder, so it shares no cache with the real one."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        names = Path(folder) / "paipi_cache.db"
        if index:
            shutil.copy(index, names)
            os.utime(names)  # Fresh enough not to be downloaded again.
        else:
            with contextlib.closing(sqlite3.connect(names)) as db:
                db.execute("CREATE TABLE packages (name TEXT PRIMARY KEY)")
                db.executemany(
                    "INSERT INTO packages VALUES (?)", [(n,) for n in stub.REAL]
                )
                db.commit()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        log_path = Path(folder) / "server.log"
        env = {**os.environ, "PYTHONPATH": str(REPO), "PYTHONUTF8": "1", **extra_env}
        with log_path.open("w", encoding="utf-8") as log:
            server = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "paipi.main:app",
                    "--port",
                    str(port),
                ],
                cwd=folder,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            base = f"http://127.0.0.1:{port}"
            try:
                for _ in range(240):
                    with contextlib.suppress(httpx2.RequestError):
                        httpx2.get(f"{base}/api/health", timeout=2)
                        break
                    if server.poll() is not None:
                        break
                    time.sleep(0.25)
                else:
                    server.terminate()
                if server.poll() is not None:
                    text = log_path.read_text(encoding="utf-8")
                    raise SystemExit(f"The site did not start:\n{text[-3000:]}")
                yield base
            finally:
                server.terminate()
                server.wait(timeout=20)


def _detail(response: httpx2.Response) -> str:
    try:
        return f"{response.status_code} {response.json().get('detail')}"
    except ValueError:
        return f"{response.status_code} {response.text[:200]}"


def check_package(run: Run, data: bytes) -> None:
    """Look inside a ZIP without running anything in it."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            files = {n: archive.read(n).decode() for n in archive.namelist()}
        tomllib.loads(files["pyproject.toml"])
        for name, text in files.items():
            if name.endswith(".py"):
                ast.parse(text, name)
    except (zipfile.BadZipFile, KeyError, SyntaxError, ValueError) as e:
        run.check("package.valid", False, repr(e))
        return
    lines = sum(t.count("\n") for n, t in files.items() if n.endswith(".py"))
    run.check("package.valid", lines > 0, "no Python code")
    run.notes.append(f"package: {len(files)} files, {lines} lines of Python")


def use_site(http: httpx2.Client, model: str, case: dict[str, Any]) -> Run:
    """Do what a visitor does, and check what comes back at each step."""
    query = case["query"]
    run = Run(model, query)

    def timed(stage: str, method: str, url: str, **kwargs: Any) -> httpx2.Response:
        started = time.perf_counter()
        response = http.request(method, url, **kwargs)
        run.seconds[stage] = round(time.perf_counter() - started, 2)
        return response

    params = {"q": query, "size": SIZE, "model": model}
    found = timed("search", "GET", "/api/search", params=params)
    body = found.json() if found.status_code == 200 else {}
    results = body.get("results", [])
    if not run.check("search.answers", bool(results), _detail(found)):
        # A failure must be reported as one, and must not be remembered.
        run.check("search.error_shown", found.status_code == 502, _detail(found))
        history = http.get("/api/search/history").json()["items"]
        run.check("search.not_cached", all(h["model"] != model for h in history))
        return run

    used = body["info"].get("model_used") or ""
    names = [r["name"].lower().replace("_", "-") for r in results]
    invented = [r for r in results if not r["package_exists"]]
    run.invented = len(invented)
    # Aliases like ~openai/gpt-luna-latest are answered by whatever they stand for.
    honored = model.startswith(("~", "openrouter/")) or used.startswith(model)
    run.check("search.model", honored, f"{used} answered")
    run.check("search.full", len(results) >= SIZE * 0.8, f"{len(results)} of {SIZE}")
    run.check("search.unique", len(set(names)) == len(names))
    run.check("search.summaries", all(r.get("summary") for r in invented))
    described = " ".join(f"{r['summary']} {r['description']}" for r in invented)
    disclaimer = DISCLAIMER.search(described)
    run.check("search.earnest", not disclaimer, disclaimer and disclaimer[0] or "")
    # Inventing packages is the point of the site.
    run.check("search.invents", bool(invented), "every package is real")
    if " " not in query:
        run.check("search.exact_name", names[0] == query, f"first is {names[0]}")

    again = timed("cached_search", "GET", "/api/search", params=params)
    run.check("search.cached", again.json().get("results") == results)

    more = timed("more", "GET", "/api/search", params={**params, "more": True})
    new = more.json().get("results", []) if more.status_code == 200 else []
    if run.check("more.answers", bool(new), _detail(more) if not new else ""):
        repeated = {r["name"] for r in new} & {r["name"] for r in results}
        run.check("more.new", not repeated, f"again: {repeated}")

    package = (invented or results)[0]
    request = {k: package.get(k) for k in ("name", "summary", "description")}
    readme = timed(
        "readme", "POST", "/api/readme", json=request, params={"model": model}
    )
    if not run.check("readme.answers", readme.status_code == 200, _detail(readme)):
        return run
    text = readme.text.lstrip()
    run.check("readme.markdown", text.startswith("#"), text[:60])
    disclaimer = DISCLAIMER.search(text)
    run.check("readme.earnest", not disclaimer, disclaimer and disclaimer[0] or "")
    run.check("readme.shows_code", "```python" in text and "import " in text)
    # Addresses in the README of a package that does not exist are made up.
    links = re.findall(
        r"https?://(?!localhost|127\.|[\w.-]*example\.)[^\s)>\"'`]+", text
    )
    run.check("readme.no_links", not (invented and links), ", ".join(links[:3]))
    # The prompt forbids this, so it shows whether the model follows it.
    run.check("readme.no_pip_install", "pip install" not in text)

    if case.get("package"):
        payload = {"readme_markdown": readme.text, "metadata": package}
        built = timed(
            "package",
            "POST",
            "/api/generate_package",
            json=payload,
            params={"model": model},
        )
        if run.check("package.answers", built.status_code == 200, _detail(built)):
            check_package(run, built.content)
            tests = built.headers.get("X-PAIPI-Tests", "skipped")
            if tests == "skipped":
                run.notes.append("package: its tests did not run (no Docker)")
            else:
                run.check("package.tests", tests == "passed", "its own tests fail")
    return run


def table(runs: list[Run]) -> str:
    """Summarize as Markdown, one line for each model."""
    lines = [
        "| Model | Checks passed | Invented | Search | README | Package |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for model in dict.fromkeys(r.model for r in runs):
        mine = [r for r in runs if r.model == model]
        checks = [ok for r in mine for ok in r.checks.values()]
        invented = [r.invented for r in mine if r.invented is not None]

        def mean(stage: str, mine: list[Run] = mine) -> str:
            times = [r.seconds[stage] for r in mine if stage in r.seconds]
            return f"{sum(times) / len(times):.1f}s" if times else "-"

        share = f"{sum(invented)}/{SIZE * len(invented)}" if invented else "-"
        lines.append(
            f"| {model} | {sum(checks)}/{len(checks)} | {share} "
            f"| {mean('search')} | {mean('readme')} | {mean('package')} |"
        )
    failures = [
        f"- {r.model}, “{r.query}”: {n}"
        for r in runs
        for n in r.notes
        if not n.startswith("package: ")
    ]
    return "\n".join([*lines, "", *failures])


def main() -> int:
    """Run the bench. In stub mode, the exit code says whether the site coped."""
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="site_bench", description=__doc__)
    parser.add_argument("models", nargs="*", help=f"default: {DEFAULT_MODEL}")
    parser.add_argument("--stub", action="store_true", help="free: use fake models")
    parser.add_argument("--url", help="use a running site, including its cache")
    parser.add_argument(
        "--cases", type=Path, default=Path(__file__).with_name("cases.json")
    )
    parser.add_argument("--out", type=Path, default=REPO / "bench_results")
    args = parser.parse_args()
    if args.stub and (args.url or args.models):
        parser.error("--stub brings its own site and models")

    models = args.models or [DEFAULT_MODEL]
    env = {"OPENROUTER_MODEL": models[0], "OPENROUTER_MODELS": ""}
    index: Path | None = REPO / "paipi_cache.db"
    if args.stub:
        _server, address = stub.serve()
        models = list(stub.EXPECTED_FAILURES)
        index = None
        env = {
            "OPENROUTER_API_KEY": "stub",
            "OPENROUTER_BASE_URL": f"{address}/v1",
            "OPENROUTER_MODEL": "stub/clean",
            "OPENROUTER_MODELS": "",
            "PAIPI_PYPI_URL": f"{address}/pypi",
        }
    elif not args.url and not (REPO / "paipi_cache.db").exists():
        parser.error("paipi_cache.db is missing. Start the site once to download it.")
    env["PAIPI_GENERATOR"] = "direct"

    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    runs: list[Run] = []
    site = contextlib.nullcontext(args.url) if args.url else website(env, index)
    with site as base, httpx2.Client(base_url=base, timeout=900) as http:
        for model in models:
            for case in cases:
                print(f"{model}: {case['query']}", file=sys.stderr)
                try:
                    runs.append(use_site(http, model, case))
                except (httpx2.HTTPError, ValueError, KeyError) as e:
                    broken = Run(model, case["query"])
                    broken.check("site.works", False, repr(e))
                    runs.append(broken)

    print(table(runs))
    args.out.mkdir(exist_ok=True)
    kind = "stub" if args.stub else "models"
    path = args.out / f"{datetime.now():%Y-%m-%d_%H%M%S}_{kind}.json"
    path.write_text(json.dumps([asdict(r) for r in runs], indent=2), encoding="utf-8")
    print(f"\nDetails: {path}")

    if not args.stub:
        return 0
    surprises = 0
    for model, expected in stub.EXPECTED_FAILURES.items():
        failed = {
            name
            for r in runs
            if r.model == model
            for name, ok in r.checks.items()
            if not ok
        }
        if failed != expected:
            surprises += 1
            print(f"UNEXPECTED {model}: failed {failed or '{}'}, expected {expected}")
    print("The site did not cope." if surprises else "The site coped with every stub.")
    return 1 if surprises else 0


if __name__ == "__main__":
    raise SystemExit(main())
