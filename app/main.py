"""Rotas FastAPI."""

import logging
import time
import unicodedata
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from urllib.parse import quote

from fastapi import FastAPI, Form, Header, Request
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.background import BackgroundTask

from app.config import BASE_DIR, load_settings
from app.converter import ConversionError
from app.jobs import JobManager
from app.security import LoginGuard, Sessions, check_credentials, is_home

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
# Reachable without a session: the login page, its files, and what phones fetch
# when adding the app to the home screen.
PUBLIC_PATHS = {
    "/health",
    "/entrar",
    "/sair",
    "/static/style.css",
    "/static/senha.js",
    "/static/manifest.json",
    "/static/icons/icon.svg",
    "/static/icons/icon-192.png",
    "/static/icons/icon-512.png",
    "/static/icons/apple-touch-icon.png",
    "/static/icons/favicon-48.png",
}
guard = LoginGuard()
sessions = Sessions(settings.session_secret, settings.session_days * 86400)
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


SESSION_COOKIE = "sessao"
HOME_MESSAGE = "Nesta rede, apenas a conta principal pode usar."


def _barred_at_home(user: str, request: Request) -> bool:
    return bool(
        settings.home_only_user
        and user != settings.home_only_user
        and is_home(client_address(request), settings.home_networks_file)
    )


def _from_another_site(request: Request) -> bool:
    return request.headers.get("sec-fetch-site", "") == "cross-site"


@app.middleware("http")
async def require_login(request: Request, call_next):
    request.state.user = None
    if settings.auth_disabled or request.url.path in PUBLIC_PATHS:
        return await call_next(request)
    user = sessions.read(request.cookies.get(SESSION_COOKIE, ""), settings.users)
    if user and not _barred_at_home(user, request):
        request.state.user = user
        return await call_next(request)
    # HTMX would paste a redirected page inside a card: tell it to change pages.
    if request.headers.get("hx-request") == "true":
        return PlainTextResponse("Sessão encerrada.", status_code=401, headers={"HX-Redirect": "/entrar"})
    return RedirectResponse("/entrar", status_code=303)


def _login_page(request: Request, error: str = "", status_code: int = 200):
    return templates.TemplateResponse(request, "login.html", {"error": error}, status_code=status_code)


@app.get("/entrar", response_class=HTMLResponse)
async def login_form(request: Request):
    if settings.auth_disabled:
        return RedirectResponse("/", status_code=303)
    return _login_page(request)


@app.post("/entrar", response_class=HTMLResponse)
async def login(request: Request, username: Annotated[str, Form()] = "", password: Annotated[str, Form()] = ""):
    if _from_another_site(request):
        return PlainTextResponse("Requisição não permitida.", status_code=403)
    address = client_address(request)
    wait = guard.seconds_locked(address)
    if not wait:
        user = check_credentials(username.strip(), password, settings.users)
        if user is None:
            log.warning("wrong password from %s", address)
            if not guard.failed(address):
                return _login_page(request, "Usuário ou senha incorretos.", 401)
            log.warning("login locked for %s", address)
            wait = guard.lock_seconds
        elif _barred_at_home(user, request):
            return _login_page(request, HOME_MESSAGE, 403)
        else:
            response = RedirectResponse("/", status_code=303)
            response.set_cookie(
                SESSION_COOKIE,
                sessions.create(user, dict(settings.users)[user]),
                max_age=sessions.lifetime_seconds,
                httponly=True,
                samesite="lax",
                secure=settings.cookie_secure,
            )
            return response
    minutes = (wait + 59) // 60
    page = _login_page(request, f"Muitas senhas erradas. Tente novamente em {minutes} min.", 429)
    page.headers["Retry-After"] = str(wait)
    return page


@app.post("/sair")
async def logout(request: Request):
    if _from_another_site(request):
        return PlainTextResponse("Requisição não permitida.", status_code=403)
    token = request.cookies.get(SESSION_COOKIE, "")
    # Only a real session is worth remembering as ended.
    if sessions.read(token, settings.users):
        sessions.revoke(token)
    response = RedirectResponse("/entrar", status_code=303)
    response.delete_cookie(SESSION_COOKIE)
    return response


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
    context = {"max_minutes": settings.max_duration_minutes, "user": request.state.user}
    # no-store: after logging out, the back button must not show the page again.
    return templates.TemplateResponse(request, "index.html", context, headers={"Cache-Control": "no-store"})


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
