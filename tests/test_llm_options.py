import json

import pytest

from llm import openai as openai_module
from llm import registry
from llm.config import resolve_llm_option

from conftest import ROOT


def test_openai_option_uses_gpt6_luna_at_high_reasoning(monkeypatch):
    monkeypatch.setenv("LLM_OPTION", "openai")
    option = resolve_llm_option(ROOT)
    assert option.model == "gpt-6-luna"
    assert option.temperature is None  # the model only accepts its default temperature
    assert option.reasoning_effort == "high"


def test_openai_client_omits_temperature_and_sends_reasoning_effort(monkeypatch):
    seen = {}
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(openai_module, "ChatOpenAI", lambda **kwargs: seen.update(kwargs) or kwargs)
    openai_module.create_openai_llm("gpt-6-luna", None, 30, reasoning_effort="medium")
    assert "temperature" not in seen
    assert seen["reasoning_effort"] == "medium" and seen["model"] == "gpt-6-luna"

    seen.clear()
    openai_module.create_openai_llm("gpt-4o", 0.0, 30)
    assert seen["temperature"] == 0.0 and "reasoning_effort" not in seen


@pytest.mark.parametrize("raw, expected", [(0.2, 0.2), (None, None)])
def test_temperature_null_is_kept_as_none(tmp_path, monkeypatch, raw, expected):
    catalog = json.loads((ROOT / "config" / "llms.json").read_text())
    catalog["options"]["openai"]["temperature"] = raw
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "llms.json").write_text(json.dumps(catalog))
    monkeypatch.setenv("LLM_OPTION", "openai")
    assert resolve_llm_option(tmp_path).temperature == expected


def test_groq_still_gets_a_temperature(monkeypatch):
    seen = {}
    monkeypatch.setattr(registry, "create_groq_llm", lambda model, temperature, timeout: seen.update(t=temperature))
    monkeypatch.setenv("LLM_OPTION", "free")
    option = resolve_llm_option(ROOT)
    registry.create_chat_llm(option.__class__(**{**option.__dict__, "temperature": None}))
    assert seen["t"] == 0.0
