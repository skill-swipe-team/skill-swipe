"""FastAPI application entry point."""

import logging
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# VS Code's Run Python File launches this file with backend/ on sys.path.
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.api.auth import router as auth_router
from backend.api.chats import router as chats_router
from backend.api.feed import router as feed_router
from backend.api.matches import router as matches_router
from backend.api.projects import router as projects_router
from backend.api.resumes import router as resumes_router
from backend.api.skills import router as skills_router
from backend.api.swipes import router as swipes_router
from backend.bot.runtime import polling
from backend.database import environment
from backend.database import lifespan as database_lifespan
from backend.ml.api import router as ml_router
from backend.ml.rank_api import router as rank_router


class HealthResponse(BaseModel):
    status: Literal["ok"]


@asynccontextmanager
async def local_lifespan(app: FastAPI) -> AsyncIterator[None]:
    async with database_lifespan(app), polling(app.state.db_pool):
        yield


app = FastAPI(
    title="Skill Swipe API",
    description="API for the Skill Swipe service.",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=local_lifespan if __name__ == "__main__" else database_lifespan,
)

origins = environment().get("CORS_ORIGINS")
if origins is None:
    origins = "http://localhost:5173,http://127.0.0.1:5173"
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in origins.split(",")
        if origin.strip() and "*" not in origin
    ],
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(auth_router)
app.include_router(chats_router)
app.include_router(feed_router)
app.include_router(matches_router)
app.include_router(projects_router)
app.include_router(resumes_router)
app.include_router(skills_router)
app.include_router(swipes_router)
app.include_router(ml_router)
app.include_router(rank_router)


@app.get(
    "/health",
    response_model=HealthResponse,
    summary="Check service health",
    tags=["System"],
)
async def health() -> HealthResponse:
    return HealthResponse(status="ok")


if __name__ == "__main__":
    import uvicorn

    logging.basicConfig(level=logging.INFO)
    uvicorn.run(app, host="127.0.0.1", port=8000)
