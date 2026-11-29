import asyncio
import hashlib
import hmac
import json
import os
import re
import time
from contextlib import asynccontextmanager
from urllib.parse import urlparse

from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.routing import Route

import manifest

ROOT = manifest.ROOT
COOKIE_NAME = "ewlf_drop"
COOKIE_TTL = 30 * 86400
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_LOGIN_BYTES = 4096
RATE_WINDOW = 300
RATE_LIMIT = 5
RATE_MAX_IPS = 1024

SAFE_FILE = re.compile(r"^[a-zA-Z0-9._-]+$")
SAFE_ID = re.compile(r"^[a-zA-Z0-9_-]+$")
STATIC_FILES = {
    "style.css",
    "app.js",
    "favicon.ico",
    "og.png",
    "robots.txt",
    "sitemap.xml",
}

CSP_PUBLIC = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self'; font-src 'none'; object-src 'none'; base-uri 'none'; "
    "frame-ancestors 'none'; form-action 'self'"
)
CSP_DROP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self'; font-src 'none'; object-src 'none'; base-uri 'none'; "
    "frame-ancestors 'none'; form-action 'self'"
)

_ASSET_HASH = {
    name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()[:8]
    for name in ("style.css", "app.js")
}
_INDEX_HTML = (
    (ROOT / "index.html").read_text(encoding="utf-8")
    .replace('href="style.css"', f'href="style.css?v={_ASSET_HASH["style.css"]}"')
    .replace('src="app.js"', f'src="app.js?v={_ASSET_HASH["app.js"]}"')
)

_login_failures: dict[str, list[float]] = {}


def _drop_password() -> str:
    return os.environ.get("DROP_PASSWORD", "").strip()


def _signing_key(password: str) -> bytes:
    secret = os.environ.get("SESSION_SECRET", "")
    return hashlib.sha256(f"{secret}:{password}".encode("utf-8")).digest()


def _make_token(password: str) -> str:
    exp = str(int(time.time()) + COOKIE_TTL)
    sig = hmac.new(_signing_key(password), exp.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{exp}.{sig}"


def _verify_token(token: str, password: str) -> bool:
    if not token or "." not in token:
        return False
    exp_str, sig = token.split(".", 1)
    if not (exp_str.isascii() and exp_str.isdigit()) or int(exp_str) < int(time.time()):
        return False
    expected = hmac.new(_signing_key(password), exp_str.encode("ascii"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig.encode("utf-8"), expected.encode("ascii"))


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


def _is_secure(request: Request) -> bool:
    if request.url.scheme == "https":
        return True
    return request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower() == "https"


def _origin_ok(request: Request) -> bool:
    origin = request.headers.get("origin")
    if not origin:
        return True
    host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
    return urlparse(origin).netloc.lower() == host.lower()


def _require_drop_enabled() -> str | Response:
    pw = _drop_password()
    if not pw:
        return JSONResponse({"error": "DROP_PASSWORD not configured"}, status_code=503)
    return pw


def _require_auth(request: Request) -> Response | None:
    pw = _require_drop_enabled()
    if isinstance(pw, Response):
        return pw
    if not _verify_token(request.cookies.get(COOKIE_NAME, ""), pw):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and not _origin_ok(request):
        return JSONResponse({"error": "forbidden origin"}, status_code=403)
    return None


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        is_drop = request.url.path.startswith("/drop")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        response.headers.setdefault("Content-Security-Policy", CSP_DROP if is_drop else CSP_PUBLIC)
        if is_drop:
            response.headers["X-Robots-Tag"] = "noindex, nofollow"
            response.headers["Cache-Control"] = "no-store"
        return response


@asynccontextmanager
async def lifespan(_app: Starlette):
    stats = await asyncio.to_thread(manifest.build_manifest)
    print(
        f"Startup manifest sync: {stats['built']} built, {stats['cached']} cached, "
        f"{stats['removed']} stale removed ({stats['total']} total).",
        flush=True,
    )
    yield


async def healthz(_request: Request) -> Response:
    return JSONResponse({"ok": True})


async def index(_request: Request) -> Response:
    return HTMLResponse(_INDEX_HTML, headers={"Cache-Control": "no-cache"})


async def static_root(request: Request) -> Response:
    name = request.path_params["name"]
    if name not in STATIC_FILES:
        return Response(status_code=404)
    if name in _ASSET_HASH and request.query_params.get("v") == _ASSET_HASH[name]:
        cc = "public, max-age=31536000, immutable"
    elif name in ("robots.txt", "sitemap.xml"):
        cc = "public, max-age=86400"
    else:
        cc = "public, max-age=2592000"
    return FileResponse(ROOT / name, headers={"Cache-Control": cc})


async def photos_json(_request: Request) -> Response:
    if not manifest.MANIFEST.exists():
        return JSONResponse([], headers={"Cache-Control": "no-cache"})
    return FileResponse(
        manifest.MANIFEST,
        media_type="application/json",
        headers={"Cache-Control": "no-cache"},
    )


async def serve_photo(request: Request) -> Response:
    kind = request.path_params["kind"]
    name = request.path_params["name"]
    if kind not in ("thumbs", "full") or not SAFE_FILE.match(name):
        return Response(status_code=404)
    base = manifest.THUMBS_DIR if kind == "thumbs" else manifest.FULL_DIR
    path = (base / name).resolve()
    if path.parent != base.resolve() or not path.is_file():
        return Response(status_code=404)
    return FileResponse(
        path,
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


async def drop_page(_request: Request) -> Response:
    pw = _require_drop_enabled()
    if isinstance(pw, Response):
        return pw
    return FileResponse(ROOT / "drop.html")


async def drop_login(request: Request) -> Response:
    pw = _require_drop_enabled()
    if isinstance(pw, Response):
        return pw
    if not _origin_ok(request):
        return JSONResponse({"error": "forbidden origin"}, status_code=403)

    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > MAX_LOGIN_BYTES:
            return JSONResponse({"error": "payload too large"}, status_code=413)

    ip = _client_ip(request)
    now = time.monotonic()
    if len(_login_failures) > 256:
        for k in list(_login_failures):
            kept = [t for t in _login_failures[k] if now - t < RATE_WINDOW]
            if kept:
                _login_failures[k] = kept
            else:
                _login_failures.pop(k, None)
        if len(_login_failures) > RATE_MAX_IPS:
            for k in list(_login_failures)[: len(_login_failures) - RATE_MAX_IPS]:
                _login_failures.pop(k, None)

    recent = [t for t in _login_failures.get(ip, []) if now - t < RATE_WINDOW]
    if len(recent) >= RATE_LIMIT:
        _login_failures[ip] = recent
        retry_after = max(1, int(RATE_WINDOW - (now - recent[0])))
        return JSONResponse(
            {"error": "too many attempts"},
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )

    try:
        body = json.loads(raw.decode("utf-8"))
    except Exception:
        recent.append(now)
        _login_failures[ip] = recent
        print(f"drop login failed: {ip}", flush=True)
        return JSONResponse({"error": "invalid payload"}, status_code=400)

    candidate = str(body.get("password", "")) if isinstance(body, dict) else ""
    if not hmac.compare_digest(candidate.encode("utf-8"), pw.encode("utf-8")):
        recent.append(now)
        _login_failures[ip] = recent
        print(f"drop login failed: {ip}", flush=True)
        return JSONResponse({"error": "wrong password"}, status_code=401)

    _login_failures.pop(ip, None)
    resp = JSONResponse({"ok": True})
    resp.set_cookie(
        COOKIE_NAME,
        _make_token(pw),
        max_age=COOKIE_TTL,
        path="/drop",
        httponly=True,
        samesite="lax",
        secure=_is_secure(request),
    )
    return resp


async def drop_logout(request: Request) -> Response:
    if not _origin_ok(request):
        return JSONResponse({"error": "forbidden origin"}, status_code=403)
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE_NAME, path="/drop")
    return resp


async def drop_list(request: Request) -> Response:
    err = _require_auth(request)
    if err:
        return err
    return JSONResponse(manifest.read_manifest())


async def drop_upload(request: Request) -> Response:
    err = _require_auth(request)
    if err:
        return err

    try:
        form = await request.form(max_files=50, max_part_size=MAX_UPLOAD_BYTES)
    except Exception:
        return JSONResponse({"error": "invalid form data"}, status_code=400)
    files = [item for item in form.getlist("files") if hasattr(item, "read")]
    if not files:
        return JSONResponse({"error": "no files provided"}, status_code=400)

    added: list[str] = []
    skipped: list[str] = []
    errors: list[str] = []

    for item in files:
        filename = getattr(item, "filename", "") or ""
        chunks: list[bytes] = []
        size = 0
        too_large = False
        try:
            while True:
                chunk = await item.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    too_large = True
                    break
                chunks.append(chunk)
        finally:
            close = getattr(item, "close", None)
            if close:
                await close()
        if too_large:
            errors.append(f"{filename}: exceeds 25 MB limit")
            continue
        raw = b"".join(chunks)
        if not raw:
            errors.append(f"{filename}: empty file")
            continue
        try:
            stem, status = await asyncio.to_thread(manifest.save_original, filename, raw)
            if status == "duplicate":
                skipped.append(stem)
            else:
                added.append(stem)
        except ValueError as exc:
            errors.append(f"{filename}: {exc}")

    stats = None
    if added:
        stats = await asyncio.to_thread(manifest.build_manifest)
        print(f"drop upload: added={len(added)} skipped={len(skipped)} errors={len(errors)}", flush=True)

    return JSONResponse({
        "added": added,
        "skipped": skipped,
        "errors": errors,
        "stats": stats,
        "photos": manifest.read_manifest(),
    })


async def drop_delete(request: Request) -> Response:
    err = _require_auth(request)
    if err:
        return err
    photo_id = request.path_params["photo_id"]
    if not SAFE_ID.match(photo_id):
        return JSONResponse({"error": "invalid photo id"}, status_code=400)
    deleted = await asyncio.to_thread(manifest.delete_photo, photo_id)
    if not deleted:
        return JSONResponse({"error": "not found"}, status_code=404)
    print(f"drop delete: {photo_id}", flush=True)
    return JSONResponse({"deleted": photo_id, "photos": manifest.read_manifest()})


routes = [
    Route("/healthz", healthz, methods=["GET"]),
    Route("/", index, methods=["GET"]),
    Route("/photos.json", photos_json, methods=["GET"]),
    Route("/photos/{kind:str}/{name:str}", serve_photo, methods=["GET"]),
    Route("/drop", drop_page, methods=["GET"]),
    Route("/drop/login", drop_login, methods=["POST"]),
    Route("/drop/logout", drop_logout, methods=["POST"]),
    Route("/drop/photos", drop_list, methods=["GET"]),
    Route("/drop/upload", drop_upload, methods=["POST"]),
    Route("/drop/photos/{photo_id:str}", drop_delete, methods=["DELETE"]),
    Route("/{name:str}", static_root, methods=["GET"]),
]

app = Starlette(routes=routes, lifespan=lifespan)
app.add_middleware(SecurityHeadersMiddleware)
