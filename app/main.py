"""Rotas FastAPI."""

import base64
import binascii
import logging
import secrets
import time
import unicodedata
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from urllib.parse import quote

from fastapi import FastAPI, Form, Header, Request
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.background import BackgroundTask

from app.config import BASE_DIR, load_settings
from app.converter import ConversionError
from app.jobs import JobManager
from app.security import LoginGuard, is_home

APP_DIR = BASE_DIR / "app"
templates = Jinja2Templates(directory=APP_DIR / "templates")
settings = load_settings()
jobs = JobManager(
    settings.tmp_dir,
    settings.max_duration_minutes,
    settings.file_ttl_minutes,
    max_per_client=settings.rate_limit_per_client,
    max_per_hour=settings.rate_limit_per_hour,
)
# Phones fetch these without the saved login when adding the app to the home screen.
PUBLIC_PATHS = {
    "/health",
    "/static/manifest.json",
    "/static/icons/icon.svg",
    "/static/icons/icon-192.png",
    "/static/icons/icon-512.png",
    "/static/icons/apple-touch-icon.png",
    "/static/icons/favicon-48.png",
}
guard = LoginGuard()
log = logging.getLogger("uvicorn.error")
# The form holds one address and one option; anything bigger is not from this page.
MAX_BODY_BYTES = 10_000

MEDIA_TYPES = {".m4a": "audio/mp4", ".mp3": "audio/mpeg"}
INTERRUPTED = "Conversão interrompida, tente novamente."


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Never run open to the world because a variable was forgotten.
    if settings.auth_disabled:
        log.warning("AUTH_DISABLED: anyone who can reach this server can use the app")
    elif not settings.users:
        raise RuntimeError("APP_USERNAME and APP_PASSWORD must be set")
    # A typo here would lock everyone out at home, so fail at once.
    if settings.home_only_user and settings.home_only_user not in [name for name, _ in settings.users]:
        raise RuntimeError("HOME_ONLY_USER must be one of the configured logins")
    jobs.start()
    yield
    jobs.stop()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")


def _authorized(header: str) -> str | None:
    """Return the name of the login that matches, if any."""
    scheme, _, encoded = header.partition(" ")
    if scheme.lower() != "basic":
        return None
    try:
        username, _, password = base64.b64decode(encoded, validate=True).partition(b":")
    except (binascii.Error, ValueError):
        return None
    # Check every login, so the time spent does not reveal which name exists.
    found = None
    for name, expected in settings.users:
        if secrets.compare_digest(username, name.encode()) & secrets.compare_digest(password, expected.encode()):
            found = name
    return found


def _ask_login(message: str) -> PlainTextResponse:
    return PlainTextResponse(
        message,
        status_code=401,
        headers={"WWW-Authenticate": 'Basic realm="conversor-mp3", charset="UTF-8"'},
    )


@app.middleware("http")
async def basic_auth(request: Request, call_next):
    request.state.user = None
    if settings.auth_disabled or request.url.path in PUBLIC_PATHS:
        return await call_next(request)

    address = client_address(request)
    header = request.headers.get("authorization", "")
    wait = guard.seconds_locked(address)
    if not wait:
        request.state.user = _authorized(header)
        if request.state.user:
            if (
                settings.home_only_user
                and request.state.user != settings.home_only_user
                and is_home(address, settings.home_networks_file)
            ):
                # 401 makes the browser ask again, so the main login can be typed.
                return _ask_login("Nesta rede, apenas a conta principal pode usar.")
            return await call_next(request)
        # A first visit has no password yet: only a wrong one counts.
        if header:
            log.warning("wrong password from %s", address)
            if guard.failed(address):
                log.warning("login locked for %s", address)
                wait = guard.lock_seconds
    if wait:
        minutes = (wait + 59) // 60
        return PlainTextResponse(
            f"Muitas senhas erradas. Tente novamente em {minutes} min.",
            status_code=429,
            headers={"Retry-After": str(wait)},
        )
    return _ask_login("Login necessário.")


def content_disposition(filename: str) -> str:
    """ASCII filename for old clients, then the exact UTF-8 name in filename*."""
    ascii_name = unicodedata.normalize("NFKD", filename).encode("ascii", "ignore").decode()
    ascii_name = ascii_name.replace('"', "").replace("\\", "").strip()
    if not ascii_name or ascii_name.startswith("."):
        ascii_name = "audio" + Path(filename).suffix
    return f"attachment; filename=\"{ascii_name}\"; filename*=utf-8''{quote(filename, safe='')}"


def _card(request: Request, **context) -> HTMLResponse:
    return templates.TemplateResponse(request, "partials/status.html", context)


@app.middleware("http")
async def limit_body_size(request: Request, call_next):
    if request.method == "POST":
        length = request.headers.get("content-length", "")
        if not length.isdigit() or int(length) > MAX_BODY_BYTES:
            return PlainTextResponse("Requisição grande demais.", status_code=413)
    return await call_next(request)


def client_key(request: Request) -> str:
    """Who the request limit counts: the login, or the address on an open site."""
    if request.state.user:
        return f"login:{request.state.user}"
    return client_address(request)


def client_address(request: Request) -> str:
    # On Render every connection comes from its proxy, which reports the visitor here.
    # A visitor may forge this value, which is why there is also an hourly total.
    forwarded = request.headers.get("x-forwarded-for", "")
    address = ""
    if settings.on_render:
        address = forwarded.split(",")[0]
    elif settings.trust_proxy:
        # A local tunnel: only the entry it added itself, the last one, is reliable.
        address = forwarded.split(",")[-1]
    return address.strip() or (request.client.host if request.client else "")


@app.get("/health", response_class=PlainTextResponse)
async def health() -> str:
    return "ok"


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request, "index.html", {"max_minutes": settings.max_duration_minutes})


@app.post("/converter", response_class=HTMLResponse)
async def create_job(
    request: Request,
    url: Annotated[str, Form()] = "",
    audio_format: Annotated[str, Form()] = "m4a",
    hx_request: Annotated[str | None, Header()] = None,
):
    # Another site cannot set this header, so it cannot submit with the saved login.
    if hx_request != "true":
        return PlainTextResponse("Requisição não permitida.", status_code=403)
    try:
        job = jobs.submit(url, audio_format, client_key(request))
    except ConversionError as error:
        return _card(request, state="failed", error=str(error))
    _, position = jobs.get(job.id)
    response = _card(request, state=job.state, job=job, position=position)
    response.headers["X-Job-Id"] = job.id
    return response


@app.get("/status/{job_id}", response_class=HTMLResponse)
async def status(request: Request, job_id: str):
    job, position = jobs.get(job_id)
    if job is None:
        return _card(request, state="failed", error=INTERRUPTED)
    elapsed = int(time.time() - job.started_at) if job.started_at else 0
    return _card(request, state=job.state, job=job, position=position, error=job.error, elapsed=elapsed)


@app.get("/baixar/{job_id}")
async def download(request: Request, job_id: str):
    job, _ = jobs.get(job_id)
    if job is None or job.result is None or not job.result.path.is_file():
        return templates.TemplateResponse(request, "unavailable.html", status_code=404)
    # The file is deleted after sending, so it must always be sent whole.
    request.scope["headers"] = [(k, v) for k, v in request.scope["headers"] if k not in (b"range", b"if-range")]
    return FileResponse(
        job.result.path,
        media_type=MEDIA_TYPES[job.result.path.suffix],
        headers={"Content-Disposition": content_disposition(job.result.filename), "Cache-Control": "no-store"},
        background=BackgroundTask(jobs.remove, job_id),
    )
