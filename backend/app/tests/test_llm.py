from types import SimpleNamespace

from app.services.llm import kaggle_qwen


def test_qwen_provider_initializes_without_api_key_and_handles_ngrok(monkeypatch):
    settings = SimpleNamespace(
        QWEN_API_BASE_URL="https://example.ngrok-free.dev/v1",
        QWEN_API_KEY=None,
        QWEN_MODEL_NAME="test-model",
        QWEN_TIMEOUT_SECONDS=5,
        QWEN_MAX_RETRIES=0,
        QWEN_RETRY_BACKOFF_SECONDS=0,
    )
    monkeypatch.setattr(kaggle_qwen, "get_settings", lambda: settings)

    provider = kaggle_qwen.KaggleQwenProvider()

    try:
        assert provider.is_available
        assert provider._client is not None
        assert provider._client.default_headers["Authorization"] == "Bearer EMPTY"
        assert provider._client.default_headers["ngrok-skip-browser-warning"] == "true"
    finally:
        if provider._client is not None:
            provider._client.close()


def test_qwen_provider_supports_successive_chat_calls(monkeypatch):
    settings = SimpleNamespace(
        QWEN_API_BASE_URL="https://example.com/v1",
        QWEN_API_KEY="test-key",
        QWEN_MODEL_NAME="test-model",
        QWEN_TIMEOUT_SECONDS=5,
        QWEN_MAX_RETRIES=0,
        QWEN_RETRY_BACKOFF_SECONDS=0,
    )
    responses = iter(["first reply", "second reply"])
    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **kwargs: SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            message=SimpleNamespace(content=next(responses))
                        )
                    ]
                )
            )
        ),
        close=lambda: None,
    )
    monkeypatch.setattr(kaggle_qwen, "get_settings", lambda: settings)
    monkeypatch.setattr(kaggle_qwen, "OpenAI", lambda **kwargs: client)

    provider = kaggle_qwen.KaggleQwenProvider()

    assert provider.chat([{"role": "user", "content": "first"}]) == "first reply"
    assert provider.chat([{"role": "user", "content": "second"}]) == "second reply"


def test_qwen_provider_retries_when_completion_hits_token_limit(monkeypatch):
    settings = SimpleNamespace(
        QWEN_API_BASE_URL="https://example.com/v1",
        QWEN_API_KEY="test-key",
        QWEN_MODEL_NAME="test-model",
        QWEN_TIMEOUT_SECONDS=5,
        QWEN_MAX_RETRIES=1,
        QWEN_RETRY_BACKOFF_SECONDS=0,
    )
    calls = []
    responses = iter(
        [
            SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content="incomplete"),
                        finish_reason="length",
                    )
                ]
            ),
            SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content="complete answer."),
                        finish_reason="stop",
                    )
                ]
            ),
        ]
    )

    def create(**kwargs):
        calls.append(kwargs)
        return next(responses)

    client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create)),
        close=lambda: None,
    )
    monkeypatch.setattr(kaggle_qwen, "get_settings", lambda: settings)
    monkeypatch.setattr(kaggle_qwen, "OpenAI", lambda **kwargs: client)

    provider = kaggle_qwen.KaggleQwenProvider()

    assert provider.chat(
        [{"role": "user", "content": "Give a complete answer."}],
        max_tokens=384,
    ) == "complete answer."
    assert [call["max_tokens"] for call in calls] == [384, 768]
