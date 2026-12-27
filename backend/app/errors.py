"""Errors with a stable code and a message that is safe to show to users."""

from typing import Any


class DocuMindError(Exception):
    """Base class. `code` is for programs, `message` is for people."""

    status_code = 400

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


class ValidationFailed(DocuMindError):
    status_code = 422


class UnsupportedType(DocuMindError):
    status_code = 415


class TooLarge(DocuMindError):
    status_code = 413


class NotFound(DocuMindError):
    status_code = 404


class Conflict(DocuMindError):
    status_code = 409


class ModelUnavailable(DocuMindError):
    status_code = 503


class ExtractionFailed(DocuMindError):
    """The file was accepted but its content could not be read."""

    status_code = 422
