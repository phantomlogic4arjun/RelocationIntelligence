import json
import unittest

import httpx

from relocation_intelligence.config.settings import Settings
from relocation_intelligence.infrastructure.llm.contracts import (
    LLMMessage,
    LLMRequest,
    ProviderError,
)
from relocation_intelligence.infrastructure.llm.factory import get_provider
from relocation_intelligence.infrastructure.llm.providers import (
    OllamaProvider,
    OpenRouterProvider,
)


def make_client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def make_settings(**overrides):
    return Settings(_env_file=None, **overrides)


class OllamaProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_discovers_installed_models(self):
        def handler(request):
            self.assertEqual(request.url.path, "/api/tags")
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"name": "qwen3.5:4b", "model": "qwen3.5:4b"},
                        {"name": "llama3.2:3b", "model": "llama3.2:3b"},
                    ]
                },
            )

        async with make_client(handler) as client:
            provider = OllamaProvider(make_settings(), client)
            models = await provider.list_models()

        self.assertEqual(
            [model.id for model in models],
            [
                "qwen3.5:4b",
                "llama3.2:3b",
            ],
        )
        self.assertTrue(all(model.provider == "ollama" for model in models))

    async def test_generate_sends_chat_request_and_returns_usage(self):
        def handler(request):
            body = json.loads(request.content)
            self.assertEqual(request.url.path, "/api/chat")
            self.assertEqual(body["model"], "qwen3.5:4b")
            self.assertFalse(body["stream"])
            self.assertEqual(body["options"]["num_predict"], 500)
            self.assertEqual(body["format"], "json")
            return httpx.Response(
                200,
                json={
                    "model": "qwen3.5:4b",
                    "message": {"content": '{"summary":"Evidence reviewed"}'},
                    "prompt_eval_count": 120,
                    "eval_count": 35,
                },
            )

        request = LLMRequest(
            model="qwen3.5:4b",
            messages=[LLMMessage(role="user", content="Summarize this evidence.")],
            max_tokens=500,
            json_mode=True,
        )

        async with make_client(handler) as client:
            response = await OllamaProvider(make_settings(), client).generate(request)

        self.assertEqual(response.content, '{"summary":"Evidence reviewed"}')
        self.assertEqual(response.input_tokens, 120)
        self.assertEqual(response.output_tokens, 35)
        self.assertEqual(response.provider, "ollama")

    async def test_qwen3_disables_thinking_with_ollama_api_option(self):
        def handler(request):
            body = json.loads(request.content)
            self.assertIs(body["think"], False)
            self.assertEqual(
                body["messages"][0]["content"],
                'Return {"ok":true}.',
            )
            return httpx.Response(
                200,
                json={
                    "model": "qwen3:8b",
                    "message": {"content": '{"ok":true}'},
                    "done_reason": "stop",
                    "eval_count": 10,
                },
            )

        request = LLMRequest(
            model="qwen3:8b",
            messages=[LLMMessage(role="user", content='Return {"ok":true}.')],
            json_mode=True,
        )
        async with make_client(handler) as client:
            response = await OllamaProvider(make_settings(), client).generate(request)

        self.assertEqual(response.content, '{"ok":true}')
        self.assertEqual(response.done_reason, "stop")

    async def test_non_qwen3_prompt_is_unchanged(self):
        def handler(request):
            body = json.loads(request.content)
            self.assertNotIn("think", body)
            self.assertEqual(
                body["messages"][0]["content"],
                "Summarize this evidence.",
            )
            return httpx.Response(
                200,
                json={
                    "model": "llama3.2:3b",
                    "message": {"content": '{"ok":true}'},
                },
            )

        request = LLMRequest(
            model="llama3.2:3b",
            messages=[
                LLMMessage(role="user", content="Summarize this evidence.")
            ],
        )
        async with make_client(handler) as client:
            await OllamaProvider(make_settings(), client).generate(request)

    async def test_length_done_reason_is_preserved_with_partial_content(self):
        def handler(request):
            return httpx.Response(
                200,
                json={
                    "model": "qwen3:8b",
                    "message": {"content": '{"summary":"partial'},
                    "done_reason": "length",
                    "prompt_eval_count": 100,
                    "eval_count": 500,
                },
            )

        request = LLMRequest(
            model="qwen3:8b",
            messages=[LLMMessage(role="user", content="Return JSON.")],
            max_tokens=500,
            json_mode=True,
        )
        async with make_client(handler) as client:
            response = await OllamaProvider(make_settings(), client).generate(request)

        self.assertEqual(response.done_reason, "length")
        self.assertEqual(response.output_tokens, 500)
        self.assertEqual(response.content, '{"summary":"partial')

    async def test_http_errors_are_sanitized(self):
        def handler(request):
            return httpx.Response(503, text="Ollama service unavailable")

        async with make_client(handler) as client:
            provider = OllamaProvider(make_settings(), client)

            with self.assertRaisesRegex(ProviderError, "HTTP 503.*Ollama service unavailable"):
                await provider.list_models()


class OpenRouterProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_discovers_models_and_pricing(self):
        def handler(request):
            self.assertEqual(request.url.path, "/api/v1/models")
            self.assertEqual(
                request.headers["Authorization"],
                "Bearer test-key",
            )
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "example/model",
                            "name": "Example Model",
                            "context_length": 128000,
                            "pricing": {
                                "prompt": "0.0000002",
                                "completion": "0.0000008",
                            },
                        }
                    ]
                },
            )

        settings = make_settings(openrouter_api_key="test-key")
        async with make_client(handler) as client:
            models = await OpenRouterProvider(settings, client).list_models()

        self.assertEqual(len(models), 1)
        self.assertEqual(models[0].id, "example/model")
        self.assertEqual(models[0].context_length, 128000)
        self.assertAlmostEqual(models[0].input_price_per_million, 0.2)
        self.assertAlmostEqual(models[0].output_price_per_million, 0.8)

    async def test_generate_uses_openai_compatible_contract(self):
        def handler(request):
            body = json.loads(request.content)
            self.assertEqual(request.url.path, "/api/v1/chat/completions")
            self.assertEqual(body["model"], "example/model")
            self.assertEqual(
                body["response_format"],
                {"type": "json_object"},
            )
            return httpx.Response(
                200,
                json={
                    "model": "example/model",
                    "choices": [{"message": {"content": '{"decision":"review"}'}}],
                    "usage": {
                        "prompt_tokens": 200,
                        "completion_tokens": 40,
                        "cost": 0.00012,
                    },
                },
            )

        settings = make_settings(openrouter_api_key="test-key")
        request = LLMRequest(
            model="example/model",
            messages=[LLMMessage(role="user", content="Return JSON.")],
            json_mode=True,
        )

        async with make_client(handler) as client:
            response = await OpenRouterProvider(settings, client).generate(request)

        self.assertEqual(response.content, '{"decision":"review"}')
        self.assertEqual(response.input_tokens, 200)
        self.assertEqual(response.output_tokens, 40)
        self.assertAlmostEqual(response.cost_usd, 0.00012)

    async def test_missing_api_key_is_rejected(self):
        with self.assertRaisesRegex(ProviderError, "API key is not configured"):
            OpenRouterProvider(make_settings())


class ProviderFactoryTests(unittest.TestCase):
    def test_uses_ollama_as_default_provider(self):
        provider = get_provider(settings=make_settings())
        self.assertIsInstance(provider, OllamaProvider)

    def test_can_select_openrouter(self):
        settings = make_settings(openrouter_api_key="test-key")
        provider = get_provider("openrouter", settings=settings)
        self.assertIsInstance(provider, OpenRouterProvider)

    def test_rejects_unconfigured_openrouter(self):
        with self.assertRaisesRegex(ProviderError, "API key is not configured"):
            get_provider("openrouter", settings=make_settings())


if __name__ == "__main__":
    unittest.main()
