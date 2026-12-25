# Site bench

Uses the website the way a visitor does (search, README, package) with each model, and checks what comes back. It tests **the site around the model**: parsing, retries, fallback, caching, error messages and prompts. It does not grade the generated libraries beyond whether their own tests pass, which needs Docker. What a model knows about PyPI is the job of `pypi_bench`.

```bash
make bench-stub                       # free, no key, runs in CI
make bench MODELS="a/one b/two"       # real models
uv run python -m site_bench a/one --cases my_cases.json
uv run python -m site_bench a/one --url https://paipi.local  # a running site, cache included
```

Each run starts its own copy of the site in an empty folder, so your cache is neither used nor changed. Results are printed as a table and saved in `bench_results/`.

**Stub mode** replaces OpenRouter and PyPI with `stub.py`, whose models misbehave on purpose: fences and chatter, JSON cut short, empty answers, rate limits, code that does not parse. `EXPECTED_FAILURES` lists the checks each cannot pass, and any other result fails the run. When a real model breaks the site in a new way, add a stub that does the same.

**Cases** are in `cases.json`: a `query`, and whether to go on and generate a `package`.

Models vary from run to run, so do not read much into a difference of one or two checks.
