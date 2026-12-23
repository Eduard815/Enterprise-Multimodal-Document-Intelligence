"""Maps the platform error taxonomy to HTTP and adds a request id to every response.
Errors are never hidden: the UI shows insufficient evidence, failures and denials."""

from __future__ import annotations

import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from packages.core import errors as E

log = logging.getLogger("edi.api")


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex
        t0 = time.perf_counter()
        response = await call_next(request)
        response.headers["x-request-id"] = rid
        response.headers["x-response-time-ms"] = f"{(time.perf_counter() - t0) * 1000:.1f}"
        return response

    def _resp(status: int, exc: E.PlatformError):
        return JSONResponse(
            status_code=status, content={"error": exc.code, "message": exc.message, "detail": exc.detail}
        )

    @app.exception_handler(E.SecurityError)
    async def _sec(request: Request, exc: E.SecurityError):
        user = getattr(request.state, "user", None)
        if user is not None:
            _audit_denied(request, user, exc)
        if "not found" in exc.message:
            return _resp(404, E.NotFoundError("not found"))
        status = 401 if "token" in exc.message or "principal" in exc.message else 403
        return _resp(status, exc)

    @app.exception_handler(E.NotFoundError)
    async def _nf(request, exc):
        return _resp(404, exc)

    @app.exception_handler(E.ConflictError)
    async def _cf(request, exc):
        return _resp(409, exc)

    @app.exception_handler(E.InvalidDocumentError)
    async def _inv(request, exc):
        return _resp(422, exc)

    @app.exception_handler(E.TransientError)
    async def _tr(request, exc):
        return _resp(503, exc)

    @app.exception_handler(E.PlatformError)
    async def _pl(request, exc):
        return _resp(400, exc)


def _audit_denied(request: Request, user, exc: E.SecurityError) -> None:
    try:
        from packages.security import audit

        c = request.app.state.container
        with c.db.session_scope() as s:
            audit.record(
                s,
                tenant_id=user.tenant_id,
                actor_id=user.user_id,
                action="access_denied",
                resource=request.url.path,
                outcome="denied",
                reason=exc.message[:200],
            )
    except Exception:
        log.exception("failed to audit denied access")
