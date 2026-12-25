from paipi.openrouter_models import (
    DEFAULT_MODEL,
    is_pickable,
    picker_entry,
    resolve_model_pool,
    shortlist_models,
    shortlisted_model_ids,
)


def test_shortlist_models_prefers_free_and_cheap_text_models():
    models = [
        {
            "id": "free-chat",
            "name": "Free Chat",
            "architecture": {"modality": "text->text"},
            "pricing": {"prompt": "0", "completion": "0"},
            "context_length": 100000,
            "created": 2,
        },
        {
            "id": "cheap-chat",
            "name": "Cheap Chat",
            "architecture": {"modality": "text->text"},
            "pricing": {"prompt": "0.0000001", "completion": "0.0000002"},
            "context_length": 200000,
            "created": 3,
        },
        {
            "id": "image-model",
            "name": "Image Model",
            "architecture": {"modality": "text+image->text"},
            "pricing": {"prompt": "0", "completion": "0"},
        },
    ]

    shortlist = shortlist_models(models)

    assert [model["id"] for model in shortlist["free"]] == ["free-chat"]
    assert [model["id"] for model in shortlist["cheap"]] == ["cheap-chat"]
    assert shortlisted_model_ids(shortlist) == [
        DEFAULT_MODEL,
        "free-chat",
        "cheap-chat",
    ]


def test_resolve_model_pool_filters_unavailable_configured_models(monkeypatch):
    monkeypatch.setattr(
        "paipi.openrouter_models.fetch_models",
        lambda api_key, base_url="https://openrouter.ai/api/v1", timeout=30.0: [
            {
                "id": "good-model",
                "name": "Good Model",
                "architecture": {"modality": "text->text"},
                "pricing": {"prompt": "0", "completion": "0"},
                "context_length": 100000,
                "created": 4,
            }
        ],
    )

    resolution = resolve_model_pool(
        api_key="sk-or-test",
        base_url="https://openrouter.ai/api/v1",
        configured_models=["dead-model", "good-model"],
    )

    assert resolution.selected_models == ["good-model"]
    assert resolution.unavailable_configured_models == ["dead-model"]


def test_pool_is_the_default_model_when_nothing_configured_works(monkeypatch):
    monkeypatch.setattr(
        "paipi.openrouter_models.fetch_models",
        lambda api_key, base_url: [{"id": "some/free-model:free"}],
    )

    resolution = resolve_model_pool(
        api_key="sk-or-test", base_url="", configured_models=["dead-model"]
    )

    assert resolution.selected_models == [DEFAULT_MODEL]


def test_picker_offers_only_models_that_answer_text_now():
    def model(id_, modality):
        return {"id": id_, "architecture": {"modality": modality}}

    assert is_pickable(model("a/b", "text+image+file->text"))
    assert not is_pickable(model("a/b:batch", "text->text"))
    assert not is_pickable(model("a/b", "text->text+image"))
    assert not is_pickable(model("a/b", "image->text"))


def test_picker_prices_are_per_million_tokens():
    entry = picker_entry(
        {"id": "a/b", "pricing": {"prompt": "0.0000001", "completion": "-1"}}
    )
    assert entry["prompt_price"] == 0.1
    assert entry["completion_price"] is None
