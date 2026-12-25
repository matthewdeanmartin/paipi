import contextlib
import os
import socket

import pytest

# Tests must not use the developer's key or models, which .env and the system
# keyring would otherwise supply. Set before anything imports paipi.config.
os.environ["OPENROUTER_API_KEY"] = ""
os.environ["OPENROUTER_MODEL"] = ""
os.environ["OPENROUTER_MODELS"] = ""
os.environ["PYTHON_KEYRING_BACKEND"] = "keyring.backends.null.Keyring"

from paipi.cache_manager import CacheManager
from paipi.package_cache import PackageCache


@pytest.fixture(autouse=True)
def no_internet(monkeypatch):
    """Fail any test that would reach OpenRouter, PyPI or anything else outside."""
    real = socket.getaddrinfo

    def guarded(host, *args, **kwargs):
        if host not in (None, "localhost", "127.0.0.1", "::1", b"localhost"):
            raise OSError(f"tests must not use the network: {host}")
        return real(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", guarded)


@pytest.fixture
def test_caches(tmp_path, monkeypatch):
    test_cache_dir = tmp_path / "pypi_cache"
    test_db_path = tmp_path / "paipi_cache.db"

    # Reset singletons if they exist

    PackageCache._instance = None

    test_cm = CacheManager(cache_dir=test_cache_dir)
    test_pc = PackageCache(db_path=test_db_path)

    # Patch across all potential import locations
    for module in [
        "paipi.main",
        "paipi.client_search",
        "paipi.cache_manager",
        "paipi.package_cache",
    ]:
        with contextlib.suppress(AttributeError):
            monkeypatch.setattr(f"{module}.cache_manager", test_cm)
        with contextlib.suppress(AttributeError):
            monkeypatch.setattr(f"{module}.package_cache", test_pc)

    try:
        yield test_cm, test_pc
    finally:
        test_cm.close()
        test_pc.close()
        PackageCache._instance = None
