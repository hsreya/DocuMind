"""The language model services that DocuMind can use.

Both offer the same "chat completions" interface, so one client serves both.
"""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class ProviderName(StrEnum):
    GEMINI = "gemini"
    GROQ = "groq"


@dataclass(frozen=True)
class Provider:
    label: str
    url: str
    default_model: str
    key_page: str
    # What the service does with the text it receives. Shown before the first question.
    privacy: str
    options: dict[str, Any] = field(default_factory=dict)


PROVIDERS: dict[ProviderName, Provider] = {
    ProviderName.GEMINI: Provider(
        label="Google Gemini",
        url="https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        default_model="gemini-3.5-flash-lite",
        key_page="https://aistudio.google.com/apikey",
        privacy=(
            "With a free key, Google may use this text to improve its products, and people may "
            "read it. Do not ask about confidential documents with a free key."
        ),
        options={"reasoning_effort": "low"},
    ),
    ProviderName.GROQ: Provider(
        label="Groq",
        url="https://api.groq.com/openai/v1/chat/completions",
        default_model="openai/gpt-oss-120b",
        key_page="https://console.groq.com/keys",
        privacy=(
            "Groq says it does not keep this text by default, except for up to 30 days to "
            "investigate faults or abuse."
        ),
        options={"reasoning_effort": "low", "include_reasoning": False},
    ),
}
