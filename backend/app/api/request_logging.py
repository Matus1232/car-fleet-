"""Middleware, ktorý zaloguje každý request a nečakanú chybu zapíše aj s tracebackom."""

import logging
import re
import time
import uuid

from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.deps import client_ip
from app.core.logging_setup import RequestContext, request_context

logger = logging.getLogger("app.request")

REQUEST_ID_HEADER = "X-Request-ID"
# ID od klienta alebo proxy prevezmeme, len ak vyzerá rozumne. Inak by si ktokoľvek mohol do
# logu podstrčiť hocijaký text (napr. nový riadok, ktorý by vyzeral ako iný záznam).
_VALID_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")
# Monitoring volá /health často. Úspešné volania logujeme len na úrovni DEBUG, aby nezahltili log.
QUIET_PATHS = {"/health"}


class RequestLoggingMiddleware:
    """Ku každému requestu:

    1. pridelí request_id (alebo prevezme X-Request-ID od proxy) a vráti ho v hlavičke odpovede,
    2. po skončení zapíše jeden riadok: metóda, cesta, status, trvanie, IP, používateľ,
    3. nečakanú výnimku zaloguje s tracebackom a klientovi vráti 500 aj s request_id.

    Používateľ potom môže poslať request_id z chybovej hlášky a v logu nájdeš presne jeho request.

    Je to "čistý" ASGI middleware, nie @app.middleware("http"): ten má v Starlette problémy
    s ContextVar a s výnimkami, ktoré tu potrebujeme.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":  # napr. lifespan (štart a vypnutie aplikácie)
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        incoming_id = request.headers.get(REQUEST_ID_HEADER, "")
        request_id = (
            incoming_id if _VALID_REQUEST_ID.fullmatch(incoming_id) else uuid.uuid4().hex[:16]
        )
        token = request_context.set(RequestContext(request_id=request_id))

        method, path = scope["method"], scope["path"]
        status_code = 500  # ak aplikácia spadne skôr, než pošle odpoveď
        response_started = False
        start = time.perf_counter()

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status_code = message["status"]
                MutableHeaders(scope=message).append(REQUEST_ID_HEADER, request_id)
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception:
            logger.exception(
                "Unhandled error in %s %s", method, path, extra={"event": "unhandled_error"}
            )
            if response_started:  # odpoveď už odchádza, poslať inú sa nedá
                raise
            status_code = 500
            response = JSONResponse(
                {"detail": "Internal server error", "request_id": request_id},
                status_code=500,
                headers={REQUEST_ID_HEADER: request_id},
            )
            await response(scope, receive, send)
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000, 1)
            if status_code >= 500:
                level = logging.ERROR
            elif path in QUIET_PATHS and status_code < 400:
                level = logging.DEBUG
            else:
                level = logging.INFO
            logger.log(
                level,
                "%s %s %s (%.0f ms)",
                method,
                path,
                status_code,
                duration_ms,
                extra={
                    "event": "request",
                    "method": method,
                    "path": path,
                    "status_code": status_code,
                    "duration_ms": duration_ms,
                    "client_ip": client_ip(request),
                },
            )
            request_context.reset(token)
