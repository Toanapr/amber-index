"""Serve the optional chat separately from the daily importer."""

import re
from collections import deque
from ipaddress import ip_address
from math import ceil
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
DAY = 24 * 60 * 60
DAILY_LIMIT = 100


class Question(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=1, max_length=1000)


class RequestLimit:
    """Bound Gemini calls and memory for the single-process demo."""

    def __init__(self, *, public: bool) -> None:
        self.per_ip, self.per_minute = (5, 15) if public else (10, 30)
        self.daily: deque[float] | None = deque() if public else None
        self.recent: deque[tuple[float, str]] = deque()
        self.lock = Lock()

    def check(self, address: str) -> None:
        with self.lock:
            now = monotonic()
            while self.recent and self.recent[0][0] <= now - 60:
                self.recent.popleft()
            if self.daily is not None:
                while self.daily and self.daily[0] <= now - DAY:
                    self.daily.popleft()
                if len(self.daily) >= DAILY_LIMIT:
                    wait = ceil(self.daily[0] + DAY - now)
                    raise HTTPException(429, BUSY, headers={"Retry-After": str(wait)})
            if (
                len(self.recent) >= self.per_minute
                or sum(ip == address for _, ip in self.recent) >= self.per_ip
            ):
                raise HTTPException(429, BUSY, headers={"Retry-After": "60"})
            self.recent.append((now, address))
            if self.daily is not None:
                self.daily.append(now)


def client_address(request: Request, *, public: bool) -> str:
    if not public:
        return request.client.host if request.client else "unknown"
    # Only the Railway edge supplies the client address for this deployment.
    try:
        return str(ip_address(request.headers.get("x-real-ip", "")))
    except ValueError:
        return "unknown"


def create_app() -> FastAPI:
    app = FastAPI(openapi_url=None)
    domain = load_settings().public_domain
    if domain and not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.up\.railway\.app", domain):
        raise ValueError("CHAT_PUBLIC_DOMAIN must be a Railway hostname.")
    hosts = [domain, "healthcheck.railway.app"] if domain else ["127.0.0.1", "localhost"]
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)
    limit = RequestLimit(public=bool(domain))
    slots = BoundedSemaphore(3)

    @app.middleware("http")
    async def protect_demo(request: Request, call_next):
        if domain and request.method == "POST":
            # Railway terminates TLS before forwarding the request over HTTP.
            if (
                request.url.hostname != domain
                or request.headers.get("origin") != f"https://{domain}"
            ):
                return JSONResponse({"detail": "Use the chat page on this site."}, 403)
            length = request.headers.get("content-length", "")
            if not length.isdecimal() or "transfer-encoding" in request.headers:
                return JSONResponse({"detail": "Content length required."}, 411)
            if len(length) > 5 or int(length) > 16384:
                return JSONResponse({"detail": "Question body too large."}, 413)
            if request.headers.get("content-type", "").split(";")[0] != "application/json":
                return JSONResponse({"detail": "Send a JSON question."}, 415)
        response = await call_next(request)
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
        )
        return response

    @app.get("/healthz")
    def health():
        settings = load_settings()
        if domain and not (
            settings.api_key and settings.vector_store_id and (WEB_ROOT / "index.html").is_file()
        ):
            raise HTTPException(503, UNAVAILABLE)
        return {"status": "ok"}

    @app.exception_handler(RequestValidationError)
    async def invalid_question(request: Request, exc: RequestValidationError):
        return JSONResponse({"detail": "Send a question of 1 to 1,000 characters."}, 422)

    @app.post("/api/chat")
    def chat(body: Question, request: Request, response: Response) -> ChatAnswer:
        origin = request.headers.get("origin")
        if not domain and origin and origin != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "Use the chat page on this site.")
        if not slots.acquire(blocking=False):
            raise HTTPException(429, BUSY, headers={"Retry-After": "5"})
        try:
            limit.check(client_address(request, public=bool(domain)))
            response.headers["Cache-Control"] = "no-store"
            return answer_question(body.question, load_settings())
        except HTTPException:
            raise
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
