from pydantic import SecretStr

from src.api import lifespan


class _ChatOpenAISpy:
    def __init__(self, **kwargs):
        self.kwargs = kwargs


def test_deepseek_is_the_default_agent_provider(monkeypatch) -> None:
    monkeypatch.setattr(lifespan, "ChatOpenAI", _ChatOpenAISpy)
    monkeypatch.setattr(lifespan.settings, "llm_provider", "deepseek")
    monkeypatch.setattr(
        lifespan.settings, "deepseek_api_key", SecretStr("deepseek-test-key")
    )
    monkeypatch.setattr(lifespan.settings, "deepseek_model", "deepseek-v4-flash")
    monkeypatch.setattr(
        lifespan.settings, "deepseek_base_url", "https://api.deepseek.com/"
    )

    llm = lifespan._create_agent_llm()

    assert llm.kwargs == {
        "api_key": "deepseek-test-key",
        "model": "deepseek-v4-flash",
        "base_url": "https://api.deepseek.com/",
        "temperature": lifespan.settings.openai_temperature,
        "extra_body": {"thinking": {"type": "disabled"}},
    }


def test_openai_provider_keeps_gpt_4o_mini(monkeypatch) -> None:
    monkeypatch.setattr(lifespan, "ChatOpenAI", _ChatOpenAISpy)
    monkeypatch.setattr(lifespan.settings, "llm_provider", "openai")
    monkeypatch.setattr(
        lifespan.settings, "openai_api_key", SecretStr("openai-test-key")
    )
    monkeypatch.setattr(lifespan.settings, "openai_model", "gpt-4o-mini")

    llm = lifespan._create_agent_llm()

    assert llm.kwargs == {
        "api_key": "openai-test-key",
        "model": "gpt-4o-mini",
        "temperature": lifespan.settings.openai_temperature,
    }
