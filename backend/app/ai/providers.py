"""LLM-agnostic provider layer.

Providers: ``anthropic`` (official Anthropic SDK), ``openai`` and ``azure_openai``
(REST via httpx). When no provider is configured, LLM tasks fail with an explicit
"not configured" error — the platform never fabricates a model response.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import httpx

from app.core.config import get_settings


class AIProviderError(RuntimeError):
    pass


class AINotConfigured(AIProviderError):
    pass


@dataclass
class LLMResult:
    text: str
    provider: str
    model: str
    usage: dict = field(default_factory=dict)
    served_by: str | None = None


class LLMProvider:
    name = "base"

    def complete(self, system: str, user: str) -> LLMResult:  # pragma: no cover - interface
        raise NotImplementedError


class AnthropicProvider(LLMProvider):
    name = "anthropic"
    default_model = "claude-opus-5-5"

    def __init__(self, api_key: str | None, model: str | None, max_tokens: int):
        import anthropic

        self._anthropic = anthropic
        self.client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
        self.model = model or self.default_model
        self.max_tokens = max_tokens

    def complete(self, system: str, user: str) -> LLMResult:
        a = self._anthropic
        try:
            # Streaming avoids HTTP timeouts for long generations; server-side refusal
            # fallback routes a declined request to a fallback model inside the same call.
            with self.client.beta.messages.stream(
                model=self.model,
                max_tokens=self.max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={"effort": "medium"},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            ) as stream:
                msg = stream.get_final_message()
        except a.AuthenticationError as exc:
            raise AIProviderError("Anthropic authentication failed – check VALCORE_ANTHROPIC_API_KEY") from exc
        except a.RateLimitError as exc:
            raise AIProviderError("Anthropic rate limit reached – retry later") from exc
        except a.APIStatusError as exc:
            raise AIProviderError(f"Anthropic API error {exc.status_code}") from exc
        except a.APIConnectionError as exc:
            raise AIProviderError("Could not reach the Anthropic API") from exc
        if msg.stop_reason == "refusal":
            raise AIProviderError("The model declined this request")
        text = "".join(b.text for b in msg.content if b.type == "text")
        if msg.stop_reason == "max_tokens":
            raise AIProviderError("Model output was truncated (max_tokens reached)")
        usage = {"input_tokens": msg.usage.input_tokens, "output_tokens": msg.usage.output_tokens}
        return LLMResult(text=text, provider=self.name, model=msg.model or self.model, usage=usage)


class OpenAIProvider(LLMProvider):
    name = "openai"
    def __init__(self, api_key: str, model: str | None, max_tokens: int, base_url: str = "https://api.openai.com/v1"):
        if not model:
            raise AINotConfigured("VALCORE_AI_MODEL must name the OpenAI model to use")
        self.api_key = api_key
        self.model = model
        self.max_tokens = max_tokens
        self.url = f"{base_url}/chat/completions"
        self.headers = {"Authorization": f"Bearer {api_key}"}

    def _body(self, system: str, user: str) -> dict:
        return {"model": self.model, "max_completion_tokens": self.max_tokens, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}

    def complete(self, system: str, user: str) -> LLMResult:
        try:
            r = httpx.post(self.url, headers=self.headers, json=self._body(system, user), timeout=600)
        except httpx.HTTPError as exc:
            raise AIProviderError(f"Could not reach {self.name}") from exc
        if r.status_code >= 400:
            raise AIProviderError(f"{self.name} API error {r.status_code}")
        data = r.json()
        choice = data["choices"][0]
        if choice.get("finish_reason") == "length":
            raise AIProviderError("Model output was truncated")
        return LLMResult(text=choice["message"].get("content") or "", provider=self.name, model=data.get("model", self.model), usage=data.get("usage", {}))


class AzureOpenAIProvider(OpenAIProvider):
    name = "azure_openai"

    def __init__(self, endpoint: str, api_key: str, deployment: str, api_version: str, max_tokens: int):
        self.model = deployment
        self.max_tokens = max_tokens
        self.url = f"{endpoint.rstrip('/')}/openai/deployments/{deployment}/chat/completions?api-version={api_version}"
        self.headers = {"api-key": api_key}

    def _body(self, system: str, user: str) -> dict:
        b = super()._body(system, user)
        b.pop("model")
        return b


_override: LLMProvider | None = None


def set_provider_override(p: LLMProvider | None) -> None:
    """Testing hook: inject a provider (e.g. a recorded/stub provider in unit tests)."""
    global _override
    _override = p


def get_provider() -> LLMProvider:
    if _override is not None:
        return _override
    s = get_settings()
    p = s.ai_provider
    if p == "anthropic":
        return AnthropicProvider(s.anthropic_api_key, s.ai_model or None, s.ai_max_tokens)
    if p == "openai":
        if not s.openai_api_key:
            raise AINotConfigured("VALCORE_OPENAI_API_KEY is not set")
        return OpenAIProvider(s.openai_api_key, s.ai_model or None, s.ai_max_tokens)
    if p == "azure_openai":
        if not (s.azure_openai_endpoint and s.azure_openai_api_key and s.azure_openai_deployment):
            raise AINotConfigured("Azure OpenAI endpoint, key and deployment must be configured")
        return AzureOpenAIProvider(s.azure_openai_endpoint, s.azure_openai_api_key, s.azure_openai_deployment, s.azure_openai_api_version, s.ai_max_tokens)
    raise AINotConfigured("No AI provider is configured (set VALCORE_AI_PROVIDER to anthropic, openai or azure_openai)")


def provider_status() -> dict:
    s = get_settings()
    try:
        prov = get_provider()
        return {"configured": True, "provider": prov.name, "model": getattr(prov, "model", None)}
    except AINotConfigured as exc:
        return {"configured": False, "provider": s.ai_provider, "reason": str(exc)}
    except Exception as exc:  # e.g. SDK could not resolve credentials
        return {"configured": False, "provider": s.ai_provider, "reason": f"{type(exc).__name__}: {exc}"}
