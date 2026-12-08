"""Request model completions through an OpenAI-compatible endpoint."""

import json
import os
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from openai import APIConnectionError, APIError, APIStatusError, APITimeoutError, OpenAI, RateLimitError


class GenerationError(RuntimeError):
    """The provider did not complete the request after SDK retries."""


@dataclass(frozen=True)
class Completion:
    text: str
    model: str | None
    finish_reason: str | None
    usage: dict[str, Any] | None


def read_object(text: str, fields: set[str], *, optional: set[str] | None = None) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```json\n") and text.endswith("\n```"):
        text = text[len("```json\n"):-len("\n```")]
    response = json.loads(text)
    if not isinstance(response, dict) or not fields <= response.keys() <= fields | (optional or set()):
        raise ValueError("Unexpected response fields")
    json.dumps(response, allow_nan=False).encode("utf-8")
    return response


class Generator:
    def __init__(self, config: dict[str, Any]):
        self.config = config
        url = urlsplit(config["base_url"])
        if url.username or url.password or url.query or url.fragment:
            raise ValueError("Use the API key environment variable for credentials, outside base_url")
        local = url.hostname in {"localhost", "127.0.0.1", "::1"}
        if not url.hostname or url.scheme not in {"http", "https"}:
            raise ValueError("base_url must be an HTTP or HTTPS URL")
        key_env = config["api_key_env"]
        api_key = os.environ.get(key_env, "").strip()
        if not api_key and not local:
            raise ValueError(f"Set {key_env} in .env or the environment")
        self.client = OpenAI(
            api_key=api_key or "local", base_url=config["base_url"],
            timeout=config["timeout_seconds"], max_retries=config["max_retries"],
        )

    def complete(self, instructions: str, data: str) -> Completion:
        token_parameter = self.config.get("token_limit_parameter", "max_tokens")
        try:
            response = self.client.chat.completions.create(
                model=self.config["model"], temperature=self.config["temperature"],
                messages=[{"role": "system", "content": instructions}, {"role": "user", "content": data}],
                **{token_parameter: self.config["max_tokens"]},
            )
        except APITimeoutError as exc:
            raise GenerationError("Provider request timed out after configured retries") from exc
        except RateLimitError as exc:
            raise GenerationError("Provider rate limit persisted after configured retries") from exc
        except APIConnectionError as exc:
            raise GenerationError("Could not connect to the provider after configured retries") from exc
        except APIStatusError as exc:
            raise GenerationError(f"Provider returned HTTP {exc.status_code}") from exc
        except APIError as exc:
            raise GenerationError("Provider returned an API error") from exc

        choice = response.choices[0] if response.choices else None
        return Completion(
            (choice.message.content or "") if choice else "", response.model,
            choice.finish_reason if choice else None,
            response.usage.model_dump(exclude_none=True) if response.usage else None,
        )

    def close(self) -> None:
        self.client.close()
