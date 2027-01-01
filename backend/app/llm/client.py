"""Talks to a language model service.

A failure is reported as it is. Another model or service is never used instead, because the reader
would not know who wrote the answer.
"""

import json
import logging
import time
from collections.abc import Iterator
from typing import Protocol

import httpx

from app.errors import DocuMindError
from app.llm.providers import Provider

logger = logging.getLogger(__name__)

Messages = list[dict[str, str]]


class LanguageModelError(DocuMindError):
    status_code = 502


class NotConfigured(LanguageModelError):
    status_code = 503


class LanguageModel(Protocol):
    label: str
    name: str

    def check(self) -> None:
        """Raises `NotConfigured` when no key is set."""
        ...

    def stream(self, messages: Messages, max_tokens: int = 2048) -> Iterator[str]:
        """The answer, in pieces, as the model writes it."""
        ...


class ChatModel:
    def __init__(
        self,
        provider: Provider,
        key: str | None,
        key_setting: str,
        name: str | None = None,
        transport: httpx.BaseTransport | None = None,
        retry_wait: float = 1.0,
    ):
        self.provider = provider
        self.label = provider.label
        self.name = name or provider.default_model
        self._key = key
        self._key_setting = key_setting
        self._retry_wait = retry_wait
        # Reading waits longer than connecting, because the model may think before it writes.
        self._client = httpx.Client(transport=transport, timeout=httpx.Timeout(10, read=60))

    def check(self) -> None:
        if not self._key:
            raise NotConfigured(
                "llm_not_configured",
                f"No key for {self.label} is set. Create one at {self.provider.key_page}, add it "
                f"to backend/.env as {self._key_setting}, and restart the API.",
            )

    def stream(self, messages: Messages, max_tokens: int = 2048) -> Iterator[str]:
        self.check()
        for attempt in (1, 2):
            started = False
            try:
                for piece in self._request(messages, max_tokens):
                    started = True
                    yield piece
                return
            except httpx.TransportError as exc:
                error = LanguageModelError(
                    "llm_unreachable",
                    f"{self.label} could not be reached. Check your internet connection.",
                )
                error.__cause__ = exc
            except _Busy as exc:
                error = exc
            # Repeating a request is only safe while nothing has been shown yet.
            if started or attempt == 2:
                raise error
            time.sleep(self._retry_wait)

    def _request(self, messages: Messages, max_tokens: int) -> Iterator[str]:
        body = {
            "model": self.name,
            "messages": messages,
            "stream": True,
            "max_completion_tokens": max_tokens,
            **self.provider.options,
        }
        headers = {"Authorization": f"Bearer {self._key}"}
        with self._client.stream("POST", self.provider.url, json=body, headers=headers) as response:
            if response.status_code != 200:
                response.read()
                raise self._error(response)
            finished = None
            for line in response.iter_lines():
                if not line.startswith("data:"):
                    continue
                data = line.removeprefix("data:").strip()
                if data == "[DONE]":
                    break
                try:
                    event = json.loads(data)
                    choices = event.get("choices") or []
                except (ValueError, AttributeError):
                    raise LanguageModelError(
                        "llm_failed", f"{self.label} sent an answer that cannot be read."
                    ) from None
                if "error" in event:
                    raise LanguageModelError(
                        "llm_failed", f"{self.label} stopped with an error. Please try again."
                    )
                for choice in choices:
                    if text := (choice.get("delta") or {}).get("content"):
                        yield text
                    finished = choice.get("finish_reason") or finished
        if finished == "length":
            raise LanguageModelError("llm_cut_off", "The answer became too long and was cut off.")
        if finished == "content_filter":
            raise LanguageModelError("llm_refused", f"{self.label} refused to answer this.")
        if finished is None:
            raise LanguageModelError(
                "llm_interrupted", f"The connection to {self.label} ended before the answer did."
            )

    def _error(self, response: httpx.Response) -> LanguageModelError:
        detail = _message(response)
        status = response.status_code
        # The detail comes from the service and is logged, never the key or the documents.
        logger.warning("%s answered %s: %s", self.label, status, detail[:300])
        if status in (401, 403) or (status == 400 and "api key" in detail.lower()):
            return LanguageModelError(
                "llm_key_refused",
                f"{self.label} refused the key. Check {self._key_setting} in backend/.env and "
                "restart the API.",
            )
        if status == 404:
            return LanguageModelError(
                "llm_model_not_found",
                f"{self.label} does not offer the model {self.name} to your key. Choose another "
                "with DOCUMIND_LLM_MODEL in backend/.env.",
            )
        if status == 429:
            wait = response.headers.get("retry-after", "")
            when = f"in {wait} seconds" if wait.isdigit() else "in a minute"
            return LanguageModelError(
                "llm_rate_limited",
                f"The limit of your {self.label} key is reached. Try again {when}. If that does "
                "not help, the limit for today is used up.",
            )
        if status == 413:
            return LanguageModelError(
                "llm_too_large",
                f"The passages are too long for your {self.label} key. Lower "
                "DOCUMIND_ANSWER_CONTEXT_TOKENS in backend/.env.",
            )
        if status >= 500:
            return _Busy("llm_busy", f"{self.label} is overloaded. Try again in a moment.")
        return LanguageModelError(
            "llm_failed", f"{self.label} did not accept the request (error {status})."
        )


class _Busy(LanguageModelError):
    """A short problem of the service, worth one more try."""


def _message(response: httpx.Response) -> str:
    try:
        body = response.json()
        body = body[0] if isinstance(body, list) else body  # Gemini wraps errors in a list
        return str(body["error"]["message"])
    except (ValueError, KeyError, IndexError, TypeError):
        return response.text
