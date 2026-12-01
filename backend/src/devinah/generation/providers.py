"""Optional language-model providers: local Ollama, Anthropic Claude, or OpenAI.

Each provider is called over HTTPS with httpx; no vendor SDKs are required. Nothing in
the application depends on a provider being configured.
"""

import re
from dataclasses import dataclass, field

import httpx

PROVIDERS = ("none", "ollama", "anthropic", "openai")
NAMES = {"ollama": "Ollama", "anthropic": "Claude", "openai": "ChatGPT"}
DEFAULT_MODELS = {"anthropic": "claude-opus-5-5"}
ANTHROPIC_URL = "https://api.anthropic.com/v1"
OPENAI_URL = "https://api.openai.com/v1"
_OPENAI_SKIP = re.compile(
    r"audio|realtime|transcribe|tts|image|search|embedding|instruct|moderation|whisper|dall-e"
)


class ProviderError(Exception):
    """A user-facing message about a provider problem (never includes secrets)."""


@dataclass
class ModelChoice:
    provider: str
    model: str | None = None
    api_key: str | None = field(default=None, repr=False)
    ollama_url: str = "http://127.0.0.1:11434"

    @property
    def enabled(self) -> bool:
        return self.provider in NAMES and bool(self.model)

    @property
    def label(self) -> str:
        return f"{NAMES.get(self.provider, 'No model')} · {self.model}" if self.enabled else "None"


def _error(response: httpx.Response, provider: str) -> ProviderError:
    name = NAMES[provider]
    code = response.status_code
    if code in (401, 403):
        return ProviderError(f"{name} rejected the API key.")
    if code == 404:
        return ProviderError(f"{name} could not find that model.")
    if code == 429:
        return ProviderError(f"{name} rate limit or quota reached. Try again later.")
    return ProviderError(f"{name} returned HTTP {code}.")


def _require_key(choice: ModelChoice) -> str:
    if not choice.api_key:
        raise ProviderError(f"Add a {NAMES[choice.provider]} API key in Profile settings.")
    return choice.api_key


async def list_models(choice: ModelChoice, client: httpx.AsyncClient) -> list[str]:
    try:
        if choice.provider == "ollama":
            response = await client.get(f"{choice.ollama_url.rstrip('/')}/api/tags")
            if response.is_error:
                raise _error(response, "ollama")
            return sorted(model["name"] for model in response.json().get("models", []))
        if choice.provider == "anthropic":
            response = await client.get(
                f"{ANTHROPIC_URL}/models",
                params={"limit": 100},
                headers={"x-api-key": _require_key(choice), "anthropic-version": "2023-06-01"},
            )
            if response.is_error:
                raise _error(response, "anthropic")
            return [model["id"] for model in response.json().get("data", [])]
        if choice.provider == "openai":
            response = await client.get(
                f"{OPENAI_URL}/models",
                headers={"Authorization": f"Bearer {_require_key(choice)}"},
            )
            if response.is_error:
                raise _error(response, "openai")
            ids = [model["id"] for model in response.json().get("data", [])]
            chat = [
                i for i in ids if re.match(r"(gpt-|o\d|chatgpt-)", i) and not _OPENAI_SKIP.search(i)
            ]
            return sorted(chat, reverse=True)
    except httpx.HTTPError as error:
        raise ProviderError(
            f"Cannot reach {NAMES.get(choice.provider, 'the provider')}."
        ) from error
    except (KeyError, TypeError, ValueError) as error:
        raise ProviderError("The provider returned an unexpected model list.") from error
    raise ProviderError("Choose a model provider first.")


_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


async def complete(
    choice: ModelChoice,
    system: str,
    prompt: str,
    client: httpx.AsyncClient,
    max_tokens: int = 1500,
) -> str:
    if not choice.enabled:
        raise ProviderError("No language model is configured.")
    try:
        if choice.provider == "ollama":
            text = await _ollama(choice, system, prompt, client)
        elif choice.provider == "anthropic":
            text = await _anthropic(choice, system, prompt, client, max_tokens)
        else:
            text = await _openai(choice, system, prompt, client, max_tokens)
    except httpx.TimeoutException as error:
        raise ProviderError(f"{NAMES[choice.provider]} took too long to respond.") from error
    except httpx.HTTPError as error:
        raise ProviderError(f"Cannot reach {NAMES[choice.provider]}.") from error
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise ProviderError(f"{NAMES[choice.provider]} returned an unexpected response.") from error
    return _THINK.sub("", text).strip()


async def _ollama(choice: ModelChoice, system: str, prompt: str, client) -> str:
    body = {
        "model": choice.model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        "stream": False,
        "think": False,
        "options": {"temperature": 0.1},
    }
    url = f"{choice.ollama_url.rstrip('/')}/api/chat"
    response = await client.post(url, json=body)
    if response.status_code == 400 and "think" in response.text:
        # Models without a thinking mode reject the flag.
        body.pop("think")
        response = await client.post(url, json=body)
    if response.is_error:
        raise _error(response, "ollama")
    return response.json()["message"]["content"]


async def _anthropic(choice: ModelChoice, system: str, prompt: str, client, max_tokens) -> str:
    response = await client.post(
        f"{ANTHROPIC_URL}/messages",
        headers={
            "x-api-key": _require_key(choice),
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": choice.model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
        },
    )
    if response.is_error:
        raise _error(response, "anthropic")
    blocks = response.json()["content"]
    return "".join(block.get("text", "") for block in blocks if block.get("type") == "text")


async def _openai(choice: ModelChoice, system: str, prompt: str, client, max_tokens) -> str:
    response = await client.post(
        f"{OPENAI_URL}/chat/completions",
        headers={"Authorization": f"Bearer {_require_key(choice)}"},
        json={
            "model": choice.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            # Reasoning models count hidden reasoning here, so leave headroom.
            "max_completion_tokens": max(max_tokens * 4, 4000),
        },
    )
    if response.is_error:
        raise _error(response, "openai")
    return response.json()["choices"][0]["message"]["content"] or ""
