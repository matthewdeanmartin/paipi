from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

# Mocking before importing app to avoid unwanted side effects
with (
    patch("paipi.cache_manager.CacheManager._init_db"),
    patch("paipi.package_cache.PackageCache._init_db"),
):
    from paipi.main import app

from paipi.client_search import SearchGenerationError
from paipi.models import SearchResponse, SearchResult


@pytest.fixture
def client(tmp_path):
    # Setup temporary paths for cache
    test_cache_dir = tmp_path / "pypi_cache"
    test_cache_dir.mkdir()
    (test_cache_dir / "packages").mkdir()

    test_cache_dir / "cache.db"
    test_package_db_path = tmp_path / "paipi_cache.db"

    with (
        patch("paipi.main.cache_manager") as mock_cm,
        patch("paipi.main.package_cache"),
        patch("paipi.main.ai_client") as mock_ai,
        patch("paipi.main.readme_client") as mock_readme,
        patch("paipi.main.CACHE_DB_PATH", test_package_db_path),
    ):
        # Configure mocks
        mock_cm.cache_dir = test_cache_dir
        mock_cm.get_cache_stats.return_value = {"search": 0, "readme": 0, "package": 0}
        mock_cm.get_readme_metadata_by_name.return_value = {}
        mock_cm.get_package_metadata_by_name.return_value = {}

        # Ensure AI clients return something sensible by default to avoid validation errors
        mock_ai.search_packages.return_value = SearchResponse(
            results=[
                SearchResult(name="default-pkg", version="0.1.0", summary="summary")
            ],
            info={"query": "default", "count": 1},
        )
        mock_readme.generate_readme.return_value = "# README"
        mock_readme.generate_readme_markdown.return_value = "# README"
        mock_readme.generate_readme_markdown_with_model.return_value = (
            "# README",
            "anthropic/claude-3.5-sonnet",
        )

        app.dependency_overrides = {}  # Clear overrides
        with TestClient(app) as client:
            yield client


def test_root(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "<app-root" in response.text
    assert response.headers["content-type"].startswith("text/html")


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_search_packages_with_query(client):
    # Setup mocks on the instance already patched in the fixture
    with (
        patch("paipi.main.ai_client.search_packages") as mock_search,
        patch(
            "paipi.pypi_scraper.PypiScraper.get_project_metadata",
            new_callable=AsyncMock,
        ) as mock_get_metadata,
    ):
        mock_search.return_value = SearchResponse(
            results=[
                SearchResult(name="test-pkg", version="0.1.0", summary="AI Summary")
            ],
            info={"query": "test", "count": 1},
        )
        mock_get_metadata.return_value = {
            "info": {
                "version": "1.0.0",
                "summary": "Real Summary",
                "description": "Real Description",
                "author": "Author",
            }
        }

        with (
            patch("paipi.main.cache_manager.get_cached_search", return_value=None),
            patch("paipi.main.cache_manager.cache_search_results"),
            patch("paipi.main.cache_manager.cache_readme"),
        ):
            response = client.get("/api/search?q=test")

            assert response.status_code == 200
            data = response.json()
            assert len(data["results"]) == 1
            assert data["results"][0]["name"] == "test-pkg"
            assert data["results"][0]["version"] == "1.0.0"


def test_search_packages_empty_query(client):
    with patch("paipi.main.cache_manager.get_all_cached_searches", return_value=[]):
        response = client.get("/api/search?q=")
        assert response.status_code == 200
        assert response.json()["results"] == []


def test_search_packages_surfaces_ai_error_details(client):
    with (
        patch(
            "paipi.main.ai_client.search_packages",
            side_effect=SearchGenerationError(
                "No endpoints found for anthropic/claude-3.5-sonnet."
            ),
        ),
        patch("paipi.main.cache_manager.get_cached_search", return_value=None),
    ):
        response = client.get("/api/search?q=framework13")

    assert response.status_code == 502
    assert (
        response.json()["detail"]
        == "No endpoints found for anthropic/claude-3.5-sonnet."
    )


def test_generate_readme(client):
    with (
        patch("paipi.main.readme_client.generate_readme", return_value="# Generated"),
        patch(
            "paipi.main.readme_client.generate_readme_markdown_with_model",
            return_value=("# Generated README", "anthropic/claude-3.5-sonnet"),
        ),
    ):
        with (
            patch("paipi.main.cache_manager.get_cached_readme", return_value=None),
            patch("paipi.main.cache_manager.cache_readme"),
        ):
            response = client.post(
                "/api/readme",
                json={
                    "name": "test-pkg",
                    "summary": "test summary",
                    "description": "test desc",
                    "install_cmd": "pip install test-pkg",
                },
            )

            assert response.status_code == 200
            assert response.text == "# Generated README"
            assert response.headers["content-type"] == "text/markdown; charset=utf-8"
            assert (
                response.headers["x-paipi-model-used"] == "anthropic/claude-3.5-sonnet"
            )


@patch("paipi.main.DockerOpenInterpreter.generate_library")
@patch("paipi.main._zip_dir_to_bytes")
def test_generate_package(mock_zip, mock_gen, client, tmp_path):
    mock_gen.return_value = {"output_directory": str(tmp_path / "output")}
    mock_zip.return_value = b"fake-zip-content"

    with (
        patch("paipi.main.config.generator", "docker"),
        patch("paipi.main.cache_manager.get_cached_package", return_value=None),
        patch("paipi.main.cache_manager.cache_package"),
    ):
        response = client.post(
            "/api/generate_package",
            json={"readme_markdown": "# README", "metadata": {"name": "test-pkg"}},
        )

        assert response.status_code == 200
        assert response.content == b"fake-zip-content"
        assert response.headers["content-type"] == "application/zip"


def test_cache_stats(client):
    with patch(
        "paipi.main.cache_manager.get_cache_stats",
        return_value={"search": 5, "readme": 2, "package": 1},
    ):
        response = client.get("/api/cache/stats")
        assert response.status_code == 200
        assert response.json()["cache_stats"]["search"] == 5


def test_clear_cache(client):
    with patch("paipi.main.cache_manager.clear_cache") as mock_clear:
        response = client.delete("/api/cache/clear?cache_type=search")
        assert response.status_code == 200
        mock_clear.assert_called_once_with("search")


def test_availability(client):
    with (
        patch("paipi.main.cache_manager.has_readme_by_name", return_value=True),
        patch("paipi.main.cache_manager.has_package_by_name", return_value=False),
        patch(
            "paipi.main.cache_manager.get_readme_metadata_by_name",
            return_value={"model": "anthropic/claude-3.5-sonnet"},
        ),
        patch("paipi.main.cache_manager.get_package_metadata_by_name", return_value={}),
    ):
        response = client.get("/api/availability?name=test-pkg")
        assert response.status_code == 200
        assert response.json()["readme_cached"] is True
        assert response.json()["package_cached"] is False
        assert response.json()["readme_model"] == "anthropic/claude-3.5-sonnet"


def test_availability_batch(client):
    with (
        patch("paipi.main.cache_manager.has_readme_by_name", return_value=True),
        patch("paipi.main.cache_manager.has_package_by_name", return_value=True),
    ):
        response = client.post(
            "/api/availability/batch", json={"names": ["pkg1", "pkg2"]}
        )
        assert response.status_code == 200
        assert len(response.json()["items"]) == 2


def test_get_readme_by_name(client):
    with (
        patch("paipi.main.cache_manager.get_readme_by_name", return_value="# Content"),
        patch(
            "paipi.main.cache_manager.get_readme_metadata_by_name",
            return_value={"model": "anthropic/claude-3.5-sonnet"},
        ),
    ):
        response = client.get("/api/readme/by-name/test-pkg")
        assert response.status_code == 200
        assert response.text == "# Content"
        assert response.headers["x-paipi-model-used"] == "anthropic/claude-3.5-sonnet"


def test_get_readme_by_name_not_found(client):
    with patch("paipi.main.cache_manager.get_readme_by_name", return_value=None):
        response = client.get("/api/readme/by-name/test-pkg")
        assert response.status_code == 404


def test_search_history(client):
    with patch(
        "paipi.main.cache_manager.get_search_history",
        return_value=[{"query": "test", "count": 1, "created_at": "now"}],
    ):
        response = client.get("/api/search/history")
        assert response.status_code == 200
        assert len(response.json()["items"]) == 1


def test_search_uses_the_picked_model_and_its_own_cache(client):
    with (
        patch("paipi.main.cache_manager.get_cached_search", return_value=None) as get,
        patch("paipi.main.cache_manager.cache_search_results") as put,
        patch("paipi.main.ai_client.search_packages") as search,
    ):
        search.return_value = SearchResponse(results=[], info={"query": "x"})
        response = client.get("/api/search?q=x&model=some/model")

    assert response.status_code == 200
    search.assert_called_once_with("x", 20, "some/model", [])
    get.assert_called_once_with("x", "some/model")
    assert put.call_args.args[2] == "some/model"


def test_search_refresh_skips_the_cache(client):
    with (
        patch("paipi.main.cache_manager.get_cached_search") as get,
        patch("paipi.main.ai_client.search_packages") as search,
    ):
        search.return_value = SearchResponse(results=[], info={"query": "x"})
        assert client.get("/api/search?q=x&refresh=true").status_code == 200
    get.assert_not_called()


def test_model_must_look_like_a_model_id(client):
    assert client.get("/api/search?q=x&model=nonsense").status_code == 422


def test_failed_readme_is_an_error_and_not_cached(client):
    with (
        patch(
            "paipi.main.readme_client.generate_readme_markdown_with_model",
            return_value=("placeholder", None),
        ),
        patch("paipi.main.cache_manager.get_cached_readme", return_value=None),
        patch("paipi.main.cache_manager.cache_readme") as put,
    ):
        response = client.post("/api/readme", json={"name": "x"})
    assert response.status_code == 502
    put.assert_not_called()


def test_package_name_cannot_leave_its_folder(client):
    response = client.post(
        "/api/generate_package",
        json={"readme_markdown": "# x", "metadata": {"name": "../../evil"}},
    )
    assert response.status_code == 400


def test_models_lists_the_catalog(client):
    catalog = [
        {
            "id": "a/b",
            "architecture": {"modality": "text->text"},
            "pricing": {"prompt": "0", "completion": "0"},
        }
    ]
    with (
        patch("paipi.main._model_catalog", (0.0, [])),
        patch("paipi.main.fetch_models", return_value=catalog),
    ):
        data = client.get("/api/models").json()
    assert [m["id"] for m in data["models"]] == ["a/b"]
    assert data["default"]
    assert data["error"] is None


def test_models_still_answers_without_openrouter(client):
    with (
        patch("paipi.main._model_catalog", (0.0, [])),
        patch("paipi.main.fetch_models", side_effect=OSError("down")),
    ):
        response = client.get("/api/models")
    assert response.status_code == 200
    assert response.json()["error"]


def test_more_returns_only_new_results_and_caches_all(client):
    old = SearchResponse(
        results=[SearchResult(name="old", version="1")], info={"query": "x"}
    )
    new = SearchResponse(
        results=[SearchResult(name="new", version="1")], info={"query": "x"}
    )
    with (
        patch("paipi.main.cache_manager.get_cached_search", return_value=old),
        patch("paipi.main.cache_manager.cache_search_results") as put,
        patch("paipi.main.ai_client.search_packages", return_value=new) as search,
        patch(
            "paipi.pypi_scraper.PypiScraper.get_project_metadata",
            new_callable=AsyncMock,
            return_value=None,
        ),
    ):
        response = client.get("/api/search?q=x&more=true")

    assert [r["name"] for r in response.json()["results"]] == ["new"]
    assert search.call_args.args[3] == ["old"]
    assert [r.name for r in put.call_args.args[1].results] == ["old", "new"]
