"""Safeguard FastAPI application entry point."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import chat, confirm, memory, persona, voice
from app.api.routes import activity_feed
from app.config.validator import validate_configuration_on_startup

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = PROJECT_ROOT / "config"
UI_DIST_DIR = PROJECT_ROOT / "ui" / "dist"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    load_dotenv(PROJECT_ROOT / "TalkTrans" / ".env", override=False)
    validate_configuration_on_startup(CONFIG_DIR)
    yield


def create_app() -> FastAPI:
    application = FastAPI(
        title="Voice Assistant API",
        description="Safeguard — Persona-Adaptive, Context-Aware Autonomous Action Agent",
        version="1.0.0",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Optional bearer-token gate for the ATLAS tunnel. When ADAPTIX_API_TOKEN is
    # set, every API route requires "Authorization: Bearer <token>" (the local UI
    # keeps working when the env var is unset). /health /assets /favicon stay open.
    api_token = os.environ.get("ADAPTIX_API_TOKEN", "").strip()

    @application.middleware("http")
    async def bearer_gate(request: Request, call_next):
        if api_token:
            path = request.url.path
            open_paths = {"/health", "/favicon.ico"}
            is_static = (
                path.startswith("/assets")
                or (request.method == "GET" and "." in path.rsplit("/", 1)[-1])
            )
            if path not in open_paths and not is_static:
                auth = request.headers.get("authorization", "")
                if auth != f"Bearer {api_token}":
                    return JSONResponse({"detail": "Unauthorized"}, status_code=401)
        return await call_next(request)

    application.include_router(chat.router, tags=["chat"])
    application.include_router(voice.router, tags=["voice"])
    application.include_router(confirm.router, tags=["confirm"])
    application.include_router(memory.router, tags=["memory"])
    application.include_router(persona.router, tags=["persona"])
    application.include_router(activity_feed.router, tags=["activity"])

    @application.get("/health")
    async def health():
        return {"status": "ok", "service": "safeguard"}

    @application.get("/favicon.ico", include_in_schema=False)
    async def favicon():
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
            '<rect width="64" height="64" rx="14" fill="#4f46e5"/>'
            '<path d="M32 10L50 18V33C50 44 42 52 32 56C22 52 14 44 14 33V18L32 10Z" '
            'fill="#10b981"/></svg>'
        )
        return Response(content=svg, media_type="image/svg+xml")

    if UI_DIST_DIR.is_dir():
        assets_dir = UI_DIST_DIR / "assets"
        if assets_dir.is_dir():
            application.mount(
                "/assets", StaticFiles(directory=assets_dir), name="ui-assets"
            )

        @application.get("/")
        async def serve_ui():
            return FileResponse(UI_DIST_DIR / "index.html")

        @application.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str):
            """Serve the ADAPTIX SPA for client-side routes (/login, /app, ...)."""
            candidate = (UI_DIST_DIR / full_path).resolve()
            try:
                candidate.relative_to(UI_DIST_DIR.resolve())
            except ValueError:
                return FileResponse(UI_DIST_DIR / "index.html")
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(UI_DIST_DIR / "index.html")

    return application


app = create_app()
