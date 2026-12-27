"""Request checks that run before any route."""

import json

from starlette.types import ASGIApp, Message, Receive, Scope, Send

_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


async def _reject(send: Send, status: int, code: str, message: str) -> None:
    body = json.dumps({"error": {"code": code, "message": message, "details": {}}}).encode()
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode()),
        (b"connection", b"close"),
    ]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


class OriginMiddleware:
    """Refuses changes requested by other websites.

    CORS stops another site from reading a response, but not from sending the request. A page
    open in the same browser could otherwise upload files to this local API.
    """

    def __init__(self, app: ASGIApp, allowed_origins: list[str]):
        self.app = app
        self.allowed = {origin.encode() for origin in allowed_origins}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] not in _SAFE_METHODS:
            headers = dict(scope["headers"])
            origin = headers.get(b"origin")
            same = scope["scheme"].encode() + b"://" + headers.get(b"host", b"")
            if origin is not None and origin != same and origin not in self.allowed:
                await _reject(send, 403, "origin_not_allowed", "This site may not use the API.")
                return
        await self.app(scope, receive, send)


class _BodyTooLarge(Exception):
    pass


class BodyLimitMiddleware:
    """Stops reading oversized requests early, even when they do not declare a length."""

    def __init__(self, app: ASGIApp, max_bytes: int, message: str):
        self.app = app
        self.max_bytes = max_bytes
        self.message = message

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > self.max_bytes:
            await _reject(send, 413, "file_too_large", self.message)
            return

        received = 0
        too_large = False
        rejected = False

        async def limited_receive() -> Message:
            nonlocal received, too_large
            message = await receive()
            received += len(message.get("body", b""))
            if received > self.max_bytes:
                too_large = True
                raise _BodyTooLarge
            return message

        async def corrected_send(message: Message) -> None:
            # The framework reports a failed read as a generic 400. Say what really happened.
            nonlocal rejected
            if not too_large:
                await send(message)
            elif not rejected:
                rejected = True
                await _reject(send, 413, "file_too_large", self.message)

        try:
            await self.app(scope, limited_receive, corrected_send)
        except _BodyTooLarge:
            if not rejected:
                await _reject(send, 413, "file_too_large", self.message)
