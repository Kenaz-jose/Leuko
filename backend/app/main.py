from __future__ import annotations

import logging

import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import books, study
from app.core.errors import EmbeddingError, LLMError, StudyAssistantError
from app.ingest.pipeline import resume_unfinished
from app.api import books, settings as settings_api, study
from app.api import chapter_notes, research
from app.core.user_settings import apply_saved_settings
from app.config import settings
from app.vault.graph_colors import sync_quietly
from app.api import books, settings as settings_api, study, videos
from app.api import books, settings as settings_api, study, videos, collections

@asynccontextmanager
async def lifespan(app: FastAPI):
    apply_saved_settings()
    sync_quietly(settings.vault_dir)
    threading.Thread(target=resume_unfinished, daemon=True).start()
    yield


app = FastAPI(title="Study Assistant", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],   # the Vite dev server
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(books.router)
app.include_router(study.router)
app.include_router(settings_api.router)
app.include_router(chapter_notes.router)
app.include_router(videos.router)
app.include_router(collections.router)
app.include_router(research.router)

@app.exception_handler(StudyAssistantError)
async def study_assistant_error(_: Request, exc: StudyAssistantError):
    status = 502 if isinstance(exc, (LLMError, EmbeddingError)) else 422
    logging.getLogger("uvicorn.error").error("%s: %s", type(exc).__name__, exc)
    return JSONResponse(status_code=status, content={"error": type(exc).__name__, "message": str(exc)})


@app.get("/health")
def health():
    return {"status": "ok", "message": "hello from the study assistant"}