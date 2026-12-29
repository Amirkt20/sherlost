"""The web app. It keeps nothing in memory between two requests, so any copy can answer any of them."""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

from .. import logs
from ..core.things import NotAllowed, NotFound
from ..infra.line import forever
from ..settings import Settings
from .accounts import accounts
from .deps import Busy, NotSignedIn, Services
from .places import places
from .routes import routes

log = logging.getLogger("sherlost.api")
ANSWERS = Counter("sherlost_answers_total", "Answers", ["route", "status"])
SECONDS = Histogram("sherlost_answer_seconds", "Time per answer", ["route"], buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5))


@asynccontextmanager
async def lifespan(app: FastAPI):
    logs.start()
    x: Services = app.state.x
    await x.db.open()
    await x.photos.open()
    await x.db.migrate()
    await asyncio.gather(x.photos.ready(), x.vectors.ready(), x.line.ready())
    heart = asyncio.create_task(forever("heartbeat", x.here, 4))
    log.info("ready")
    yield
    heart.cancel()
    await asyncio.gather(x.db.close(), x.photos.close(), x.vectors.close(), x.line.close(), x.http.aclose())


def build(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title="Sherlost", version="2.0.0", lifespan=lifespan, docs_url=None, openapi_url="/v1/openapi.json", redoc_url=None)
    app.state.x = Services(settings)

    @app.middleware("http")
    async def around(request: Request, call_next):
        logs.request_id.set(request.headers.get("x-request-id") or uuid.uuid4().hex[:16])
        # A form on another website can send a request with your cookie, but it cannot add this header.
        if request.method not in ("GET", "HEAD") and "authorization" not in request.headers and request.headers.get("x-sherlost") != "1":
            return JSONResponse({"error": "The request did not come from the app."}, 403)
        start = time.perf_counter()
        response = await call_next(request)
        route = getattr(request.scope.get("route"), "path", "none")
        ANSWERS.labels(route, response.status_code).inc()
        if not route.endswith("/live"):
            SECONDS.labels(route).observe(time.perf_counter() - start)
        app.state.x.answered += 1
        response.headers.setdefault("cache-control", "no-store")
        response.headers["x-request-id"], response.headers["x-served-by"] = logs.request_id.get(), settings.copy
        return response

    def problem(status: int, extra: dict | None = None):
        async def answer(_: Request, error: Exception):
            return JSONResponse({"error": str(error) or "Please sign in first."}, status, extra)
        return answer

    app.add_exception_handler(NotFound, problem(404))
    app.add_exception_handler(NotAllowed, problem(409))
    app.add_exception_handler(NotSignedIn, problem(401))
    app.add_exception_handler(Busy, problem(429, {"retry-after": "60"}))

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, error: RequestValidationError):
        first = error.errors()[0]
        return JSONResponse({"error": f"{' '.join(str(p) for p in first['loc'][1:])}: {first['msg']}"}, 422)

    @app.exception_handler(Exception)
    async def broken(_: Request, error: Exception):
        log.error("unexpected error", exc_info=error)
        return JSONResponse({"error": "Something went wrong on our side. Please try again."}, 500)

    for part in (accounts, places, routes):  # in this order: the last one takes every /v1/{place}/...
        app.include_router(part)

    # --- for the machines ---

    @app.get("/healthz", include_in_schema=False)
    async def healthz():
        return {"ok": True}

    @app.get("/readyz", include_in_schema=False)
    async def readyz():
        await app.state.x.db.shard(0).fetchval("SELECT 1")
        return {"ok": True}

    @app.get("/metrics", include_in_schema=False)
    async def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return app
