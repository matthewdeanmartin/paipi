# Changelog
All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]
### Changed
- Migrate direct HTTP clients/tests/dependencies to HTTPX2; current releases use OS trust-store HTTPS verification.

### Added
- Python 3.15 support.

## [0.1.0] - 2026-06-20
### Added
- Initial release of `paipi`, a PyPI search backend driven by an LLM's pixelated memory of PyPI, with a FastAPI server and Angular UI.
