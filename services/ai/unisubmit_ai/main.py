"""The AI service's ASGI app: `uvicorn unisubmit_ai.main:app`."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI

from . import config
from .auth import API_PREFIX, require_service_token
from .logs import bind_request_id
from .preflight import run_preflight
from .routers import ROUTERS


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    # Creates the Qdrant client and loads the embedder, or exits (P6.3).
    await run_preflight()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="UniSubmit AI Service",
        version=config.APP_VERSION,
        dependencies=[Depends(require_service_token)],
        lifespan=lifespan,
    )
    app.middleware("http")(bind_request_id)
    for router in ROUTERS:
        app.include_router(router, prefix=API_PREFIX)
        # The unversioned paths that cores before P6.5 call; undocumented.
        app.include_router(router, include_in_schema=False)
    return app


app = create_app()
