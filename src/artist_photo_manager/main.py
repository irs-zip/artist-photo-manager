from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import __version__
from .config import BootstrapSettings, ConfigStore
from .core import MAX_DOWNLOAD, LastFmClient, existing_artist_image, read_report, usable_image_url
from .diagnostics import browse_directories, diagnose_directory
from .i18n import catalog, normalize_locale, translate
from .runtime import Runtime
from .security import (
    clear_failed_logins,
    csrf_token,
    hash_password,
    login_allowed,
    record_failed_login,
    require_login,
    validate_csrf,
    verify_password,
)
from .uploads import load_staged_upload, stage_upload

PACKAGE_DIR = Path(__file__).resolve().parent
LASTFM_API_ACCOUNT_URL = "https://www.last.fm/api/account/create"


class DirectoryTestRequest(BaseModel):
    path: str = Field(min_length=1, max_length=4096)
    setup_token: str = Field(default="", max_length=256)


class DirectoryBrowseRequest(BaseModel):
    path: str = Field(default="/", min_length=1, max_length=4096)
    setup_token: str = Field(default="", max_length=256)


class ApiKeyTestRequest(BaseModel):
    api_key: str = Field(default="", max_length=256)
    setup_token: str = Field(default="", max_length=256)


class ResolveRequest(BaseModel):
    folder: str = Field(min_length=1, max_length=255)
    url: str = Field(min_length=20, max_length=1000)


class CandidatePreviewRequest(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=5)


class ApplyRequest(BaseModel):
    scan_job_id: str = Field(min_length=36, max_length=36)
    overrides: dict[str, str] = Field(default_factory=dict)
    uploads: dict[str, str] = Field(default_factory=dict)


def create_app(bootstrap: BootstrapSettings | None = None) -> FastAPI:
    bootstrap = bootstrap or BootstrapSettings.from_env()
    config = ConfigStore(bootstrap)
    runtime = Runtime(config)
    templates = Jinja2Templates(directory=PACKAGE_DIR / "templates")

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if config.installed:
            runtime.start()
        yield
        runtime.stop()

    app = FastAPI(title="Artist Photo Manager", version=__version__, lifespan=lifespan)
    app.state.config = config
    app.state.runtime = runtime
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(bootstrap.allowed_hosts))
    app.add_middleware(
        SessionMiddleware,
        secret_key=config.session_secret,
        session_cookie="artist_photo_manager_session",
        max_age=12 * 60 * 60,
        same_site="lax",
        path=bootstrap.base_path or "/",
        https_only=bootstrap.secure_cookies,
    )
    app.mount("/static", StaticFiles(directory=PACKAGE_DIR / "static"), name="static")

    def request_locale(request: Request) -> str:
        selected = request.session.get("locale") or request.cookies.get("apm_locale")
        if selected:
            return normalize_locale(str(selected))
        if config.installed:
            return config.load().locale
        return normalize_locale(request.headers.get("Accept-Language", "en").split(",", 1)[0])

    def context(request: Request, **values: object) -> dict[str, object]:
        locale = request_locale(request)
        return {
            "base": bootstrap.base_path,
            "csrf": csrf_token(request),
            "locale": locale,
            "supported_locales": (("en", "English"), ("pt-BR", "Português (Brasil)")),
            "t": lambda key, **parts: translate(locale, key, **parts),
            "version": __version__,
            **values,
        }

    def redirect(path: str) -> RedirectResponse:
        return RedirectResponse(
            f"{bootstrap.base_path}{path}", status_code=status.HTTP_303_SEE_OTHER
        )

    def require_installed() -> None:
        if not config.installed:
            raise HTTPException(status_code=409, detail="Application setup is not complete")

    def require_setup_access(request: Request, token: str) -> None:
        validate_csrf(request, request.headers.get("X-CSRF-Token"))
        if config.installed:
            require_login(request)
        elif not config.check_setup_token(token):
            raise HTTPException(status_code=403, detail=translate(request_locale(request), "setup.invalid_token"))

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self'; script-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
            "form-action 'self'"
        )
        return response

    @app.get("/health")
    def health():
        return {"status": "ok", "version": __version__, "configured": config.installed}

    @app.post("/locale")
    def set_locale(
        request: Request,
        locale: str = Form(...),
        next_path: str = Form("/"),
        csrf: str = Form(...),
    ):
        validate_csrf(request, csrf)
        selected = normalize_locale(locale)
        request.session["locale"] = selected
        safe_next = next_path if next_path.startswith("/") and not next_path.startswith("//") else "/"
        response = redirect(safe_next)
        response.set_cookie(
            "apm_locale",
            selected,
            max_age=365 * 24 * 60 * 60,
            httponly=True,
            samesite="lax",
            secure=bootstrap.secure_cookies,
            path=bootstrap.base_path or "/",
        )
        return response

    @app.get("/setup", response_class=HTMLResponse)
    def setup_page(request: Request):
        if config.installed:
            return redirect("/login")
        return templates.TemplateResponse(
            request,
            "setup.html",
            context(
                request,
                error=None,
                values={"username": "admin", "music_root": "/music", "api_key": ""},
                lastfm_account_url=LASTFM_API_ACCOUNT_URL,
            ),
        )

    @app.post("/setup", response_class=HTMLResponse)
    def finish_setup(
        request: Request,
        setup_token: str = Form(...),
        username: str = Form(...),
        password: str = Form(...),
        password_confirm: str = Form(...),
        music_root: str = Form(...),
        api_key: str = Form(""),
        locale: str = Form("en"),
        csrf: str = Form(...),
    ):
        validate_csrf(request, csrf)
        selected = normalize_locale(locale)
        values = {"username": username, "music_root": music_root, "api_key": api_key}

        def setup_error(message: str, code: int = 422):
            return templates.TemplateResponse(
                request,
                "setup.html",
                context(
                    request,
                    error=message,
                    values=values,
                    lastfm_account_url=LASTFM_API_ACCOUNT_URL,
                ),
                status_code=code,
            )

        if not config.check_setup_token(setup_token):
            return setup_error(translate(selected, "setup.invalid_token"), 403)
        if len(username.strip()) < 3:
            return setup_error("Username must contain at least 3 characters.")
        if len(password) < 12:
            return setup_error(translate(selected, "setup.password_short"))
        if password != password_confirm:
            return setup_error(translate(selected, "setup.password_mismatch"))
        diagnostic = diagnose_directory(music_root)
        if not diagnostic["readable"]:
            return setup_error(translate(selected, "setup.library_unreadable"))
        if api_key.strip():
            valid, detail = LastFmClient(api_key, selected).validate_api_key()
            if not valid:
                return setup_error(
                    f"{translate(selected, 'setup.key_invalid')} {detail}"
                )
        config.save_initial(
            username=username,
            password_hash=hash_password(password),
            music_root=Path(music_root),
            locale=selected,
            lastfm_api_key=api_key,
        )
        runtime.start()
        request.session.clear()
        request.session.update(
            {"authenticated": True, "csrf": str(uuid.uuid4()), "locale": selected}
        )
        return redirect("/")

    @app.post("/api/setup/directory-test")
    def setup_directory_test(request: Request, data: DirectoryTestRequest):
        require_setup_access(request, data.setup_token)
        return diagnose_directory(data.path)

    @app.post("/api/setup/directory-browse")
    def setup_directory_browse(request: Request, data: DirectoryBrowseRequest):
        require_setup_access(request, data.setup_token)
        try:
            return browse_directories(data.path)
        except ValueError as error:
            raise HTTPException(
                status_code=422,
                detail=translate(
                    request_locale(request), "browser.unavailable", detail=str(error)
                ),
            ) from error

    @app.post("/api/setup/lastfm-test")
    def setup_lastfm_test(request: Request, data: ApiKeyTestRequest):
        require_setup_access(request, data.setup_token)
        locale = request_locale(request)
        api_key = data.api_key.strip()
        if config.installed and not api_key:
            api_key = config.load().lastfm_api_key
        if not api_key:
            return {
                "ok": True,
                "optional": True,
                "message": translate(locale, "lastfm.key_optional"),
            }
        ok, detail = LastFmClient(api_key, locale).validate_api_key()
        return {
            "ok": ok,
            "optional": False,
            "message": translate(locale, "lastfm.key_ok")
            if ok
            else translate(locale, "lastfm.key_error", detail=detail),
        }

    @app.get("/login", response_class=HTMLResponse)
    def login_page(request: Request):
        if not config.installed:
            return redirect("/setup")
        if request.session.get("authenticated") is True:
            return redirect("/")
        return templates.TemplateResponse(
            request, "login.html", context(request, error=None)
        )

    @app.post("/login", response_class=HTMLResponse)
    def login(
        request: Request,
        username: str = Form(...),
        password: str = Form(...),
        csrf: str = Form(...),
    ):
        require_installed()
        validate_csrf(request, csrf)
        locale = request_locale(request)
        client = request.client.host if request.client else "unknown"
        if not login_allowed(client):
            return templates.TemplateResponse(
                request,
                "login.html",
                context(request, error=translate(locale, "login.rate_limited")),
                status_code=429,
            )
        settings = config.load()
        if username != settings.username or not verify_password(settings.password_hash, password):
            record_failed_login(client)
            return templates.TemplateResponse(
                request,
                "login.html",
                context(request, error=translate(locale, "login.invalid")),
                status_code=401,
            )
        clear_failed_logins(client)
        request.session.clear()
        request.session.update(
            {"authenticated": True, "csrf": str(uuid.uuid4()), "locale": locale}
        )
        return redirect("/")

    @app.post("/logout")
    def logout(request: Request, csrf: str = Form(...)):
        require_login(request)
        validate_csrf(request, csrf)
        locale = request_locale(request)
        request.session.clear()
        request.session["locale"] = locale
        return redirect("/login")

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        if not config.installed:
            return redirect("/setup")
        if request.session.get("authenticated") is not True:
            return redirect("/login")
        settings = config.load()
        return templates.TemplateResponse(
            request,
            "index.html",
            context(request, username=settings.username, image_filename=settings.image_filename),
        )

    @app.get("/settings", response_class=HTMLResponse)
    def settings_page(request: Request, saved: bool = False):
        require_login(request)
        settings = config.load()
        return templates.TemplateResponse(
            request,
            "settings.html",
            context(
                request,
                username=settings.username,
                music_root=str(settings.music_root),
                has_api_key=bool(settings.lastfm_api_key),
                saved=saved,
                error=None,
                lastfm_account_url=LASTFM_API_ACCOUNT_URL,
            ),
        )

    @app.post("/settings", response_class=HTMLResponse)
    def save_settings(
        request: Request,
        music_root: str = Form(...),
        api_key: str = Form(""),
        remove_api_key: bool = Form(False),
        locale: str = Form("en"),
        csrf: str = Form(...),
    ):
        require_login(request)
        validate_csrf(request, csrf)
        selected = normalize_locale(locale)
        diagnostic = diagnose_directory(music_root)
        current = config.load()
        error = None
        if not diagnostic["readable"]:
            error = translate(selected, "setup.library_unreadable")
        key_update: str | None = None
        if remove_api_key:
            key_update = ""
        elif api_key.strip():
            valid, detail = LastFmClient(api_key, selected).validate_api_key()
            if not valid:
                error = f"{translate(selected, 'setup.key_invalid')} {detail}"
            else:
                key_update = api_key
        if error:
            return templates.TemplateResponse(
                request,
                "settings.html",
                context(
                    request,
                    username=current.username,
                    music_root=music_root,
                    has_api_key=bool(current.lastfm_api_key),
                    saved=False,
                    error=error,
                    lastfm_account_url=LASTFM_API_ACCOUNT_URL,
                ),
                status_code=422,
            )
        config.update(
            music_root=Path(music_root), locale=selected, lastfm_api_key=key_update
        )
        runtime.reload()
        request.session["locale"] = selected
        return redirect("/settings?saved=true")

    @app.get("/api/messages")
    def messages(request: Request):
        return dict(catalog(request_locale(request)))

    def load_job_report(job_id: str, kind: str) -> dict:
        settings, store, _ = runtime.require()
        try:
            uuid.UUID(job_id)
        except ValueError as error:
            raise HTTPException(status_code=400, detail="Invalid identifier") from error
        job = store.get(job_id)
        if job is None or job["kind"] != kind:
            raise HTTPException(status_code=404, detail="Report not found")
        if job["status"] != "completed" or not job.get("output_path"):
            raise HTTPException(status_code=409, detail="Processing is not complete")
        path = Path(job["output_path"]).resolve()
        try:
            path.relative_to(settings.reports_dir.resolve())
        except ValueError as error:
            raise HTTPException(status_code=400, detail="Invalid report path") from error
        return read_report(path)

    @app.get("/api/status")
    def library_status(request: Request):
        require_login(request)
        settings, _, _ = runtime.require()
        root = settings.music_root
        available = root.is_dir() and os.access(root, os.R_OK | os.X_OK)
        writable = False
        artist_count = 0
        image_count = 0
        if available:
            try:
                writable = os.access(root, os.W_OK) and not bool(
                    os.statvfs(root).f_flag & os.ST_RDONLY
                )
                folders = [
                    path
                    for path in root.iterdir()
                    if path.is_dir() and not path.is_symlink()
                ]
                artist_count = len(folders)
                image_count = sum(
                    any(
                        child.is_file()
                        and child.name.casefold() == settings.image_filename.casefold()
                        for child in folder.iterdir()
                    )
                    for folder in folders
                )
            except OSError:
                available = False
                writable = False
        return {
            "root": str(root),
            "available": available,
            "writable": writable,
            "artist_count": artist_count,
            "image_count": image_count,
        }

    @app.get("/api/jobs")
    def jobs(request: Request):
        require_login(request)
        _, store, _ = runtime.require()
        return store.list()

    @app.get("/api/jobs/{job_id}")
    def job(request: Request, job_id: str):
        require_login(request)
        _, store, _ = runtime.require()
        result = store.get(job_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Job not found")
        return result

    @app.post("/api/jobs/scan")
    def create_scan(request: Request):
        require_login(request)
        validate_csrf(request, request.headers.get("X-CSRF-Token"))
        settings, store, worker = runtime.require()
        if not settings.music_root.is_dir():
            raise HTTPException(status_code=409, detail="Music library unavailable")
        job_id = store.create("scan", {})
        worker.notify()
        return JSONResponse({"id": job_id, "status": "queued"}, status_code=202)

    @app.get("/api/reports/scan/{job_id}")
    def scan_report(request: Request, job_id: str):
        require_login(request)
        return load_job_report(job_id, "scan")

    @app.get("/api/reports/apply/{job_id}")
    def apply_report(request: Request, job_id: str):
        require_login(request)
        return load_job_report(job_id, "apply")

    @app.post("/api/resolve")
    def resolve_artist(request: Request, data: ResolveRequest):
        require_login(request)
        validate_csrf(request, request.headers.get("X-CSRF-Token"))
        settings, _, worker = runtime.require()
        try:
            return worker.client.resolve_manual(
                {
                    "folder": data.folder,
                    "path": str(settings.music_root / data.folder),
                    "status": "review",
                },
                data.url,
            )
        except (RuntimeError, ValueError) as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    @app.post("/api/candidates/preview")
    def candidate_previews(request: Request, data: CandidatePreviewRequest):
        require_login(request)
        validate_csrf(request, request.headers.get("X-CSRF-Token"))
        _, _, worker = runtime.require()
        urls = list(dict.fromkeys(data.urls))

        def preview(url: str) -> dict[str, object]:
            try:
                match = worker.client.artist_page(url)
                return {
                    "requested_url": url,
                    "name": match["name"],
                    "url": match["url"],
                    "image_url": match["image_url"],
                }
            except (RuntimeError, ValueError) as error:
                return {"requested_url": url, "error": str(error)}

        with ThreadPoolExecutor(max_workers=min(3, len(urls))) as executor:
            items = list(executor.map(preview, urls))
        return {"items": items}

    @app.get("/api/image")
    def image(request: Request, url: str = Query(..., min_length=20, max_length=1000)):
        require_login(request)
        _, _, worker = runtime.require()
        if not usable_image_url(url):
            raise HTTPException(status_code=400, detail="Image URL is not allowed")
        try:
            content, _, _ = worker.client.validated_image(url)
        except (RuntimeError, ValueError) as error:
            raise HTTPException(status_code=502, detail=str(error)) from error
        return Response(
            content=content,
            media_type="image/jpeg",
            headers={"Cache-Control": "private, max-age=3600"},
        )

    @app.post("/api/uploads")
    async def upload_artist_photo(
        request: Request,
        scan_job_id: Annotated[str, Form(min_length=36, max_length=36)],
        folder: Annotated[str, Form(min_length=1, max_length=255)],
        photo: Annotated[UploadFile, File()],
    ):
        require_login(request)
        validate_csrf(request, request.headers.get("X-CSRF-Token"))
        locale = request_locale(request)
        settings, _, _ = runtime.require()
        report = load_job_report(scan_job_id, "scan")
        item = next(
            (
                entry
                for entry in report["items"]
                if isinstance(entry, dict) and entry.get("folder") == folder
            ),
            None,
        )
        if item is None or item.get("status") != "review":
            raise HTTPException(
                status_code=409, detail=translate(locale, "upload.review_required")
            )
        artist_folder = (settings.music_root / folder).resolve()
        if artist_folder.parent != settings.music_root.resolve() or not artist_folder.is_dir():
            raise HTTPException(status_code=422, detail=translate(locale, "upload.invalid_artist"))
        if existing_artist_image(artist_folder, settings.image_filename):
            raise HTTPException(status_code=409, detail=translate(locale, "upload.already_exists"))
        if photo.content_type not in {"image/jpeg", "image/jpg", "image/pjpeg"}:
            raise HTTPException(status_code=422, detail=translate(locale, "upload.jpeg_only"))
        try:
            content = await photo.read(MAX_DOWNLOAD + 1)
        finally:
            await photo.close()
        if len(content) > MAX_DOWNLOAD:
            raise HTTPException(status_code=413, detail=translate(locale, "upload.too_large"))
        try:
            staged = stage_upload(
                settings.data_dir,
                scan_job_id=scan_job_id,
                folder=folder,
                original_name=photo.filename or "photo.jpg",
                data=content,
                locale=locale,
            )
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return {
            "folder": folder,
            "path": str(artist_folder),
            "status": "ready",
            "match": {
                "name": folder,
                "selected_manually": True,
                "uploaded_manually": True,
            },
            "upload_token": staged["token"],
            "width": staged["width"],
            "height": staged["height"],
            "bytes": staged["bytes"],
        }

    @app.get("/api/uploads/{upload_token}")
    def uploaded_photo_preview(request: Request, upload_token: str):
        require_login(request)
        settings, _, _ = runtime.require()
        try:
            content, _ = load_staged_upload(
                settings.data_dir,
                upload_token,
                locale=request_locale(request),
            )
        except (OSError, ValueError):
            raise HTTPException(status_code=404, detail="Uploaded photo not found") from None
        return Response(
            content=content,
            media_type="image/jpeg",
            headers={"Cache-Control": "private, no-store"},
        )

    @app.get("/api/library-photo")
    def library_photo(
        request: Request, folder: str = Query(..., min_length=1, max_length=255)
    ):
        require_login(request)
        settings, _, _ = runtime.require()
        root = settings.music_root.resolve()
        artist_folder = (root / folder).resolve()
        if artist_folder.parent != root or not artist_folder.is_dir():
            raise HTTPException(status_code=404, detail="Artist photo not found")
        target = existing_artist_image(artist_folder, settings.image_filename)
        if target is None or target.is_symlink():
            raise HTTPException(status_code=404, detail="Artist photo not found")
        try:
            content = target.read_bytes()
        except OSError:
            raise HTTPException(status_code=404, detail="Artist photo not found") from None
        return Response(
            content=content,
            media_type="image/jpeg",
            headers={"Cache-Control": "private, no-store"},
        )

    @app.post("/api/jobs/apply")
    def create_apply(request: Request, data: ApplyRequest):
        require_login(request)
        validate_csrf(request, request.headers.get("X-CSRF-Token"))
        settings, store, worker = runtime.require()
        load_job_report(data.scan_job_id, "scan")
        if len(data.overrides) > 500:
            raise HTTPException(status_code=422, detail="Too many manual selections")
        if len(data.uploads) > 500:
            raise HTTPException(status_code=422, detail="Too many uploaded photo selections")
        diagnostic = diagnose_directory(str(settings.music_root))
        if not diagnostic["writable"]:
            raise HTTPException(status_code=409, detail="The library is read-only")
        job_id = store.create("apply", data.model_dump())
        worker.notify()
        return JSONResponse({"id": job_id, "status": "queued"}, status_code=202)

    return app


def run() -> None:
    uvicorn.run(
        "artist_photo_manager.main:create_app",
        factory=True,
        host=os.getenv("APM_HOST", "0.0.0.0"),
        port=int(os.getenv("APM_PORT", "8000")),
        proxy_headers=False,
    )
