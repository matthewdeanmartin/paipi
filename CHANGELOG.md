# Changelog
All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]
### Changed
- The website uses the U.S. Web Design System, laid out about as tightly as pypi.org. Tailwind is gone.
- The server listens on `127.0.0.1` unless `HOST` says otherwise.
- Packages on PyPI show a `uv add` command instead of offering to generate an imitation.
- The default model is `openai/gpt-6-luna`. `openrouter/free` is no longer added to every model pool, and model rotation is opt-in.
- Packages are written by the picked model directly. With Docker, their own tests run in a container without network, and the model gets to fix what fails. Open Interpreter in Docker remains with `PAIPI_GENERATOR=docker`.
- Search asks for packages that should exist as well as real ones, and puts a typed package name first.
- Results, READMEs and packages are cached for each model.
- Migrate direct HTTP clients/tests/dependencies to HTTPX2; current releases use OS trust-store HTTPS verification.

### Added
- Home page and demo at https://matthewdeanmartin.github.io/paipi/. The demo is the web UI with recorded answers.
- Light and dark mode, following the system by default, and six colors including greyscale.
- Model picker, recent searches, "More" and "Start over" on the website; `GET /api/models`, `model`, `refresh` and `more` in the API.
- Searches and packages have their own address, so Back, reload and links work.
- READMEs in reStructuredText are rendered.
- `make local` serves the site at https://paipi.local/ on Windows.
- `site_bench` checks how well the website works with a model, with free stub models for CI.
- Python 3.15 support.

### Fixed
- Ideas and their READMEs no longer have made-up links and authors.
- Searches failed at random because threads shared a SQLite connection.
- Searches with a package that has no project URLs were never served from the cache.
- Invented packages were lost when a model's JSON was cut short or had null fields.
- Failed READMEs and empty searches were cached, and Regenerate returned the cached README.
- Installing the package did not install `jinja2`, which it needs to start.
- Tests no longer use the developer's API key or the network.

### Security
- READMEs from PyPI and models are sanitized before they are shown, and `marked` is bundled instead of loaded from a CDN.

## [0.1.0] - 2026-06-20
### Added
- Initial release of `paipi`, a PyPI search backend driven by an LLM's pixelated memory of PyPI, with a FastAPI server and Angular UI.
