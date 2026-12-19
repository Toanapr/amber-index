"""Serve the optional chat separately from the daily importer."""

from collections import deque
from pathlib import Path
from threading import BoundedSemaphore, Lock
from time import monotonic

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from src.chat import ChatAnswer, answer_question
from src.config import load_settings
from src.vector_store import StoreError

WEB_ROOT = Path(__file__).resolve().parents[1] / "frontend" / "dist"
UNAVAILABLE = "The support assistant is temporarily unavailable."
BUSY = "The assistant is busy. Please try again in a moment."


class Question(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=1, max_length=1000)


class RequestLimit:
    """Bound Gemini calls and memory for the single-process demo."""

    def __init__(self) -> None:
        self.recent: deque[tuple[float, str]] = deque()
        self.lock = Lock()

    def check(self, address: str) -> None:
        with self.lock:
            now = monotonic()
            while self.recent and self.recent[0][0] <= now - 60:
                self.recent.popleft()
            if len(self.recent) >= 30 or sum(ip == address for _, ip in self.recent) >= 10:
                raise HTTPException(429, BUSY, headers={"Retry-After": "60"})
            self.recent.append((now, address))


def create_app() -> FastAPI:
    app = FastAPI(openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    limit = RequestLimit()
    slots = BoundedSemaphore(3)

    @app.exception_handler(RequestValidationError)
    async def invalid_question(request: Request, exc: RequestValidationError):
        return JSONResponse({"detail": "Send a question of 1 to 1,000 characters."}, 422)

    @app.post("/api/chat")
    def chat(body: Question, request: Request, response: Response) -> ChatAnswer:
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "Use the chat page on this site.")
        limit.check(request.client.host if request.client else "unknown")
        if not slots.acquire(blocking=False):
            raise HTTPException(429, BUSY, headers={"Retry-After": "5"})
        try:
            response.headers["Cache-Control"] = "no-store"
            return answer_question(body.question, load_settings())
        except StoreError:
            raise HTTPException(503, UNAVAILABLE) from None
        except (TimeoutError, httpx.TimeoutException):
            raise HTTPException(504, "The search timed out. Please try again.") from None
        except Exception as exc:
            # Provider exceptions may contain a key, raw input or store resource name.
            if getattr(exc, "code", None) == 429:
                raise HTTPException(429, BUSY, headers={"Retry-After": "60"}) from None
            raise HTTPException(502, UNAVAILABLE) from None
        finally:
            slots.release()

    if WEB_ROOT.is_dir():
        app.mount("/", StaticFiles(directory=WEB_ROOT, html=True), name="chat")
    return app


app = create_app()
