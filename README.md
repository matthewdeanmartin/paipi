# PAIPI - AI-Powered PyPI Search

PyPI search, except the backend is an LLM's pixelated memory of PyPI.

A FastAPI server that provides PyPI-shaped search results powered by AI instead of a traditional database. The server
queries OpenRouter's AI service via an OpenAI-compatible interface to generate realistic Python package search results.

The query can be the same as what you use with pypi or conversational.

**[Home page](https://matthewdeanmartin.github.io/paipi/)** · **[Try the demo](https://matthewdeanmartin.github.io/paipi/demo/)** (recorded answers, no key needed)

The UI tags packages as "On PyPI" or "Idea". Information for real packages is fetched from PyPI. Open an idea to have its
README.md written. Once it has one, you can generate and download the package.

Useful logging on disk as well.

- pypi_cache - packages and sqlite database with real an imagined library info
- logs - raw conversation

This is not exactly RAG. The LLM doesn't search Pypi and tell you the results, the LLM knows a lot of python packages
and can guess if they're relevant. Ordinary code checks if packages are real or not and real packages are displayed
with real information.

## Core Features

- Search for real packages in an LLMs memory
- Hallucinated packages you seem to want to exist and then imagine what their README.md would be
- Generate a package for downloading based on a generated README.md

## Technical Features
- FastAPI-based REST API with automatic OpenAPI documentation
- PyPI-compatible search response format
- AI-powered package search using OpenRouter
- Type hints throughout the codebase
- Configurable via environment variables

## Security
- Don't run this on the open web
- Generated code is never run on your computer directly. Its tests run in a Docker container without network.

## Installation

To install and run web server

```bash
uv sync
make ui-bundle
uv run paipi-start
```

To install and run UI

```bash
cd paipi-app
npm install
npx ng serve -o
```

If Docker is running, generated packages are tested before you get them.

## Configuration

Copy `.env.example` to `.env` and configure your settings:

```bash
cp .env.example .env
```

Required environment variables:

- `OPENROUTER_API_KEY`: Your OpenRouter API key

Optional environment variables:

- `OPENROUTER_BASE_URL`: OpenRouter API base URL (default: https://openrouter.ai/api/v1)
- `OPENROUTER_MODEL`: Model to use until another is picked on the website (default: `openai/gpt-6-luna`)
- `OPENROUTER_MODELS`: Comma- or newline-separated fallbacks for rate limits and unavailable models. Models that are not in the live OpenRouter catalog are skipped. Nothing is added to this list for you.
- `OPENROUTER_ROTATE_MODELS`: Set to `true` to start with a different model of the pool on each request (default: `false`)
- `PAIPI_GENERATOR`: `direct` (default) asks the picked model for the package's files. If Docker is running, the package's own tests run in a container without network, and the model gets to fix failures. `docker` runs Open Interpreter in a container.
- `HOST`: Server host (default: `127.0.0.1`, this computer only). With `0.0.0.0`, anyone on your network can use the site, and your OpenRouter credit, without signing in.
- `PORT`: Server port (default: 8000)
- `DEBUG`: Enable debug mode (default: false)
- `OPENAI_API_KEY`: Only for `PAIPI_GENERATOR=docker`

On first-run onboarding, PAIPI now fetches the current OpenRouter model catalog, shows shortlisted free/cheap text models, and lets you save a preferred model pool into your local `.env`.

Search results, cached READMEs, and generated package downloads retain the model that produced them, and the UI shows that model in the search results and package detail view.

## Usage

### Running the server

```bash
# Using the CLI command
paipi-start

# Or directly with Python
python -m paipi.main

# Or with uvicorn
uvicorn paipi.main:app --port 8000
```

The web UI is served at `/` and the API is served under `/api`.

### https://paipi.local/ (Windows)

```bash
make local          # name, certificate, start at sign-in
make local-status
make local-restart  # after changing code; run make ui-bundle first for the UI
make local-remove
```

This adds `127.0.0.4 paipi.local` to the hosts file, makes a certificate with [mkcert](https://github.com/FiloSottile/mkcert) (run `mkcert -install` once before) and creates a hidden scheduled task. Only this computer can reach it. The log is `logs/local.log`.

### API Endpoints

- `GET /` - Web UI
- `GET /api` - API root endpoint with basic information
- `GET /api/health` - Health check endpoint
- `GET /api/search?q=<query>` - Search for Python packages
- `GET /api/models` - Default model and the models to pick from
- `GET /api/docs` - Interactive API documentation
- `GET /api/redoc` - Alternative API documentation
- `POST /api/readme` - Generate README.md
- `POST /api/generate_package` - Generate package ZIP
- `GET /api/cache/stats` - Get cache statistics
- `DELETE /api/cache/clear` - Clear cache

Search, README and package generation also take `model=<OpenRouter id>` and `refresh=true` (skip the cache). Search takes `more=true` for results that are not among the cached ones yet.

### Search Example

```bash
curl "http://localhost:8000/api/search?q=web+framework&size=5"
```

Response format matches PyPI search API:

```json
{
  "info": {
    "query": "web framework",
    "count": 5
  },
  "results": [
    {
      "name": "fastapi",
      "version": "0.104.1",
      "description": "FastAPI framework, high performance, easy to learn...",
      "summary": "Modern, fast web framework for building APIs",
      "author": "Sebastián Ramirez",
      "home_page": "https://github.com/tiangolo/fastapi",
      "package_url": "https://pypi.org/project/fastapi/",
      "keywords": "web, api, framework, fastapi",
      "license": "MIT",
      "classifiers": [
        ...
      ],
      "requires_python": ">=3.7"
    }
  ]
}
```

## Development

Check how well the website works with a model (see [site_bench](site_bench/README.md)):

```bash
make bench-stub                                  # free, fake models
make bench MODELS="openai/gpt-6-luna vendor/other"  # real ones, costs money
```

Build the home page and demo, and look at them at http://localhost:8900/paipi/:

```bash
make pages-serve
make demo-record   # record new answers for the demo, costs a few cents
```

Check for python problems:

```bash
make check
```

## License

MIT.
