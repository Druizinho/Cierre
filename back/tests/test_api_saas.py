"""Integration tests for SaaS JWT authentication, RBAC, tenant isolation, and PDF processing."""

from __future__ import annotations

import base64
import datetime
import importlib
import inspect
import json
import sys
import types
import typing
import unittest
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

BACK_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACK_DIR.parent
SAMPLES_DIR = REPO_ROOT / "samples"
BDV_PDF = (
    SAMPLES_DIR / "estado-de-cuenta-BDV.pdf"
    if (SAMPLES_DIR / "estado-de-cuenta-BDV.pdf").exists()
    else SAMPLES_DIR / "2026-11-19-EstadoDeCuenta.pdf  OCTUBRE CYBER.pdf"
)
BDT_PDF = (
    SAMPLES_DIR / "estado-de-cuenta-BDT.pdf"
    if (SAMPLES_DIR / "estado-de-cuenta-BDT.pdf").exists()
    else SAMPLES_DIR / "OCTUBRE 2026  BICENTENARIO CYBER.pdf"
)

if str(BACK_DIR) not in sys.path:
    sys.path.insert(0, str(BACK_DIR))


from starlette.formparsers import MultiPartParser as StarletteMultiPartParser

# Keep large sample PDF uploads (e.g. 7.3 MB BDV PDF) in memory so Starlette's
# UploadFile does not shell out to anyio worker threads during sync ASGI tests.
StarletteMultiPartParser.spool_max_size = 50 * 1024 * 1024


class _SyncASGITransport(httpx.BaseTransport):
    """Synchronous in-process ASGI transport avoiding anyio BlockingPortal socketpair deadlocks."""

    def __init__(self, asgi_app: Any) -> None:
        self.asgi_app = asgi_app

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        import anyio.to_thread

        body = request.read()
        raw_path = request.url.raw_path
        path_bytes, _, query_bytes = raw_path.partition(b"?")
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": request.method,
            "scheme": request.url.scheme or "http",
            "path": request.url.path,
            "raw_path": path_bytes,
            "query_string": query_bytes,
            "headers": [(k.lower(), v) for k, v in request.headers.raw],
            "server": (request.url.host or "testserver", request.url.port or 80),
            "client": ("testclient", 50000),
        }

        async def _invoke() -> tuple[int, list[tuple[bytes, bytes]], bytes]:
            response_status = 500
            response_headers: list[tuple[bytes, bytes]] = []
            body_chunks: list[bytes] = []
            body_sent = False

            async def receive() -> dict[str, Any]:
                nonlocal body_sent
                if not body_sent:
                    body_sent = True
                    return {"type": "http.request", "body": body, "more_body": False}
                return {"type": "http.disconnect"}

            async def send(message: dict[str, Any]) -> None:
                nonlocal response_status, response_headers
                msg_type = message.get("type")
                if msg_type == "http.response.start":
                    response_status = int(message["status"])
                    response_headers = list(message.get("headers", []))
                elif msg_type == "http.response.body":
                    chunk = message.get("body", b"")
                    if chunk:
                        body_chunks.append(chunk)

            await self.asgi_app(scope, receive, send)
            return response_status, response_headers, b"".join(body_chunks)

        async def _inline_run_sync(
            func: Callable[..., Any], *args: Any, **kwargs: Any
        ) -> Any:
            return func(*args)

        original_run_sync = anyio.to_thread.run_sync
        anyio.to_thread.run_sync = _inline_run_sync  # type: ignore[assignment]
        coro = _invoke()
        try:
            coro.send(None)
        except StopIteration as stop:
            status_code, raw_headers, response_body = stop.value
        else:
            coro.close()
            raise RuntimeError("ASGI coroutine yielded unexpectedly in sync test transport.")
        finally:
            anyio.to_thread.run_sync = original_run_sync

        return httpx.Response(
            status_code=status_code,
            headers=raw_headers,
            content=response_body,
            request=request,
        )


class _SyncTestClient(httpx.Client):
    """Drop-in synchronous TestClient over _SyncASGITransport without OS socketpair."""

    def __init__(self, asgi_app: Any, base_url: str = "http://testserver") -> None:
        super().__init__(transport=_SyncASGITransport(asgi_app), base_url=base_url)
        self.app = asgi_app


def _ensure_fastapi_compat_shim() -> None:
    """Register a Starlette-backed FastAPI compatibility shim if fastapi is not installed."""
    try:
        import fastapi  # noqa: F401

        return
    except ModuleNotFoundError:
        pass

    from pydantic import BaseModel, ValidationError
    from starlette import status as starlette_status
    from starlette.applications import Starlette
    from starlette.datastructures import UploadFile as StarletteUploadFile
    from starlette.middleware.cors import CORSMiddleware as StarletteCORSMiddleware
    from starlette.requests import Request
    from starlette.responses import JSONResponse as StarletteJSONResponse
    from starlette.responses import Response as StarletteResponse

    class HTTPException(Exception):
        def __init__(
            self,
            status_code: int,
            detail: Any = None,
            headers: dict[str, str] | None = None,
        ) -> None:
            super().__init__(str(detail) if detail is not None else f"HTTP {status_code}")
            self.status_code = status_code
            self.detail = detail
            self.headers = headers

    class _Depends:
        def __init__(self, dependency: Callable[..., Any]) -> None:
            self.dependency = dependency

    def Depends(dependency: Callable[..., Any]) -> Any:
        return _Depends(dependency)

    class _ParamMarker:
        def __init__(self, kind: str, default: Any = ...) -> None:
            self.kind = kind
            self.default = default

    def Query(default: Any = ..., **kwargs: Any) -> Any:
        return _ParamMarker("query", default)

    def Form(default: Any = ..., **kwargs: Any) -> Any:
        return _ParamMarker("form", default)

    def File(default: Any = ..., **kwargs: Any) -> Any:
        return _ParamMarker("file", default)

    class HTTPAuthorizationCredentials(BaseModel):
        scheme: str
        credentials: str

    class HTTPBearer:
        def __init__(self, auto_error: bool = True) -> None:
            self.auto_error = auto_error

        def __call__(self, request: Request) -> HTTPAuthorizationCredentials | None:
            authorization = request.headers.get("Authorization")
            if not authorization:
                if self.auto_error:
                    raise HTTPException(status_code=403, detail="Not authenticated")
                return None
            scheme, _, credentials = authorization.partition(" ")
            if not scheme or not credentials:
                if self.auto_error:
                    raise HTTPException(status_code=403, detail="Invalid authentication credentials")
                return None
            return HTTPAuthorizationCredentials(scheme=scheme, credentials=credentials.strip())

    def _serialize_payload(value: Any) -> Any:
        if isinstance(value, BaseModel):
            return value.model_dump(mode="json")
        if isinstance(value, list):
            return [_serialize_payload(item) for item in value]
        if isinstance(value, dict):
            return {k: _serialize_payload(v) for k, v in value.items()}
        return value

    class APIRouter:
        def __init__(self, prefix: str = "", tags: list[str] | None = None) -> None:
            self.prefix = prefix
            self.tags = tags or []
            self.routes: list[tuple[str, str, Callable[..., Any], int]] = []

        def _add_route(
            self,
            path: str,
            method: str,
            status_code: int = 200,
        ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
            def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
                self.routes.append((path, method, fn, status_code))
                return fn

            return decorator

        def get(
            self,
            path: str,
            *,
            response_model: Any = None,
            status_code: int = 200,
            tags: list[str] | None = None,
        ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
            return self._add_route(path, "GET", status_code)

        def post(
            self,
            path: str,
            *,
            response_model: Any = None,
            status_code: int = 200,
            tags: list[str] | None = None,
        ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
            return self._add_route(path, "POST", status_code)

        def patch(
            self,
            path: str,
            *,
            response_model: Any = None,
            status_code: int = 200,
            tags: list[str] | None = None,
        ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
            return self._add_route(path, "PATCH", status_code)

        def put(
            self,
            path: str,
            *,
            response_model: Any = None,
            status_code: int = 200,
            tags: list[str] | None = None,
        ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
            return self._add_route(path, "PUT", status_code)

        def delete(
            self,
            path: str,
            *,
            response_model: Any = None,
            status_code: int = 200,
            tags: list[str] | None = None,
        ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
            return self._add_route(path, "DELETE", status_code)

    class FastAPI:
        def __init__(self, **kwargs: Any) -> None:
            self._starlette = Starlette()
            self.dependency_overrides: dict[Callable[..., Any], Callable[..., Any]] = {}

        def add_middleware(self, middleware_class: Any, **options: Any) -> None:
            self._starlette.add_middleware(middleware_class, **options)

        async def _resolve_dependency(
            self,
            dep: Callable[..., Any],
            request: Request,
            cache: dict[Any, Any],
        ) -> Any:
            target = self.dependency_overrides.get(dep, dep)
            if target in cache:
                return cache[target]

            if isinstance(target, HTTPBearer):
                value = target(request)
                if inspect.isawaitable(value):
                    value = await value
                cache[target] = value
                return value

            sig = inspect.signature(target)
            dep_kwargs: dict[str, Any] = {}
            for name, param in sig.parameters.items():
                if isinstance(param.default, _Depends):
                    dep_kwargs[name] = await self._resolve_dependency(
                        param.default.dependency,
                        request,
                        cache,
                    )
                elif name == "request" or param.annotation is Request:
                    dep_kwargs[name] = request

            value = target(**dep_kwargs)
            if inspect.isawaitable(value):
                value = await value
            cache[target] = value
            return value

        def _register_route(
            self,
            full_path: str,
            method: str,
            endpoint_fn: Callable[..., Any],
            status_code: int,
        ) -> None:
            app_ref = self
            sig = inspect.signature(endpoint_fn)
            try:
                type_hints = typing.get_type_hints(endpoint_fn)
            except Exception:
                type_hints = {}

            async def route_handler(request: Request) -> StarletteResponse:
                form_data = None
                try:
                    kwargs: dict[str, Any] = {}
                    dep_cache: dict[Any, Any] = {}

                    # 1. Resolve Depends(...) first so auth/RBAC errors short-circuit before body parsing.
                    for name, param in sig.parameters.items():
                        if isinstance(param.default, _Depends):
                            kwargs[name] = await app_ref._resolve_dependency(
                                param.default.dependency,
                                request,
                                dep_cache,
                            )

                    # 2. Load multipart form data if any Form/File/UploadFile parameter is declared.
                    needs_form = any(
                        (isinstance(p.default, _ParamMarker) and p.default.kind in ("form", "file"))
                        or type_hints.get(name) is StarletteUploadFile
                        for name, p in sig.parameters.items()
                        if name not in kwargs
                    )
                    if needs_form:
                        form_data = await request.form()

                    # 3. Bind path, query, form/file, and Pydantic JSON body parameters.
                    json_body_loaded = False
                    json_body: Any = None
                    for name, param in sig.parameters.items():
                        if name in kwargs:
                            continue

                        ann_type = type_hints.get(name)
                        default = param.default

                        if name == "request" or ann_type is Request:
                            kwargs[name] = request
                            continue

                        if name in request.path_params:
                            kwargs[name] = request.path_params[name]
                            continue

                        if isinstance(default, _ParamMarker):
                            if default.kind == "query":
                                if name in request.query_params:
                                    kwargs[name] = request.query_params[name]
                                elif default.default is not ...:
                                    kwargs[name] = default.default
                                else:
                                    return StarletteJSONResponse(
                                        {"detail": f"Missing required query parameter: {name}"},
                                        status_code=422,
                                    )
                            elif default.kind in ("form", "file"):
                                if form_data is not None and name in form_data:
                                    kwargs[name] = form_data[name]
                                elif default.default is not ...:
                                    kwargs[name] = default.default
                                else:
                                    return StarletteJSONResponse(
                                        {"detail": f"Missing required form parameter: {name}"},
                                        status_code=422,
                                    )
                            continue

                        if ann_type is StarletteUploadFile:
                            if form_data is not None and name in form_data:
                                kwargs[name] = form_data[name]
                            elif default is not inspect.Parameter.empty:
                                kwargs[name] = default
                            else:
                                return StarletteJSONResponse(
                                    {"detail": f"Missing required file parameter: {name}"},
                                    status_code=422,
                                )
                            continue

                        if isinstance(ann_type, type) and issubclass(ann_type, BaseModel):
                            if not json_body_loaded:
                                json_body = await request.json()
                                json_body_loaded = True
                            try:
                                kwargs[name] = ann_type.model_validate(json_body)
                            except ValidationError as exc:
                                return StarletteJSONResponse(
                                    {"detail": exc.errors()},
                                    status_code=422,
                                )
                            continue

                        if name in request.query_params:
                            kwargs[name] = request.query_params[name]
                        elif default is not inspect.Parameter.empty:
                            kwargs[name] = default
                        else:
                            return StarletteJSONResponse(
                                {"detail": f"Missing required parameter: {name}"},
                                status_code=422,
                            )

                    # 4. Invoke endpoint and serialize result.
                    result = endpoint_fn(**kwargs)
                    if inspect.iscoroutinefunction(endpoint_fn) or inspect.isawaitable(result):
                        result = await result

                    if isinstance(result, StarletteResponse):
                        return result
                    return StarletteJSONResponse(_serialize_payload(result), status_code=status_code)
                except HTTPException as exc:
                    return StarletteJSONResponse(
                        {"detail": exc.detail},
                        status_code=exc.status_code,
                        headers=exc.headers,
                    )
                finally:
                    if form_data is not None:
                        await form_data.close()

            self._starlette.add_route(full_path, route_handler, methods=[method])

        def get(
            self,
            path: str,
            *,
            response_model: Any = None,
            status_code: int = 200,
            tags: list[str] | None = None,
        ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
            def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
                self._register_route(path, "GET", fn, status_code)
                return fn

            return decorator

        def post(
            self,
            path: str,
            *,
            response_model: Any = None,
            status_code: int = 200,
            tags: list[str] | None = None,
        ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
            def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
                self._register_route(path, "POST", fn, status_code)
                return fn

            return decorator

        def patch(
            self,
            path: str,
            *,
            response_model: Any = None,
            status_code: int = 200,
            tags: list[str] | None = None,
        ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
            def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
                self._register_route(path, "PATCH", fn, status_code)
                return fn

            return decorator

        def include_router(self, router: APIRouter) -> None:
            prefix = router.prefix.rstrip("/")
            for route_path, method, endpoint_fn, status_code in router.routes:
                sub = route_path if not route_path or route_path.startswith("/") else f"/{route_path}"
                full_path = f"{prefix}{sub}" or "/"
                self._register_route(full_path, method, endpoint_fn, status_code)

        async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
            await self._starlette(scope, receive, send)

    fastapi_mod = types.ModuleType("fastapi")
    fastapi_mod.__path__ = []  # type: ignore[attr-defined]
    fastapi_mod.FastAPI = FastAPI  # type: ignore[attr-defined]
    fastapi_mod.APIRouter = APIRouter  # type: ignore[attr-defined]
    fastapi_mod.Depends = Depends  # type: ignore[attr-defined]
    fastapi_mod.HTTPException = HTTPException  # type: ignore[attr-defined]
    fastapi_mod.Query = Query  # type: ignore[attr-defined]
    fastapi_mod.Form = Form  # type: ignore[attr-defined]
    fastapi_mod.File = File  # type: ignore[attr-defined]
    fastapi_mod.UploadFile = StarletteUploadFile  # type: ignore[attr-defined]
    fastapi_mod.status = starlette_status  # type: ignore[attr-defined]

    testclient_mod = types.ModuleType("fastapi.testclient")
    testclient_mod.TestClient = _SyncTestClient  # type: ignore[attr-defined]

    responses_mod = types.ModuleType("fastapi.responses")
    responses_mod.Response = StarletteResponse  # type: ignore[attr-defined]
    responses_mod.JSONResponse = StarletteJSONResponse  # type: ignore[attr-defined]

    middleware_mod = types.ModuleType("fastapi.middleware")
    middleware_mod.__path__ = []  # type: ignore[attr-defined]
    middleware_cors_mod = types.ModuleType("fastapi.middleware.cors")
    middleware_cors_mod.CORSMiddleware = StarletteCORSMiddleware  # type: ignore[attr-defined]
    middleware_mod.cors = middleware_cors_mod  # type: ignore[attr-defined]

    security_mod = types.ModuleType("fastapi.security")
    security_mod.HTTPAuthorizationCredentials = HTTPAuthorizationCredentials  # type: ignore[attr-defined]
    security_mod.HTTPBearer = HTTPBearer  # type: ignore[attr-defined]

    fastapi_mod.testclient = testclient_mod  # type: ignore[attr-defined]
    fastapi_mod.responses = responses_mod  # type: ignore[attr-defined]
    fastapi_mod.middleware = middleware_mod  # type: ignore[attr-defined]
    fastapi_mod.security = security_mod  # type: ignore[attr-defined]

    sys.modules["fastapi"] = fastapi_mod
    sys.modules["fastapi.testclient"] = testclient_mod
    sys.modules["fastapi.responses"] = responses_mod
    sys.modules["fastapi.middleware"] = middleware_mod
    sys.modules["fastapi.middleware.cors"] = middleware_cors_mod
    sys.modules["fastapi.security"] = security_mod

    if "app.main" in sys.modules and getattr(sys.modules["app.main"], "app", None) is None:
        for mod_name in (
            "app.routers.firms",
            "app.routers.companies",
            "app.routers.statements",
            "app.main",
        ):
            if mod_name in sys.modules:
                importlib.reload(sys.modules[mod_name])


_ensure_fastapi_compat_shim()

from app.core.supabase_client import SupabaseAPIError, get_supabase_client
from app.main import app


class FakeSupabaseServiceClient:
    """In-memory fake matching SupabaseServiceClient for deterministic API tests."""

    def __init__(self) -> None:
        self.auth_users: dict[str, dict[str, Any]] = {}
        self.profiles: dict[str, dict[str, Any]] = {}
        self.firms: dict[str, dict[str, Any]] = {}
        self.companies: dict[str, dict[str, Any]] = {}
        self.statements: list[dict[str, Any]] = []
        self.storage_objects: dict[str, dict[str, Any]] = {}
        self.buckets: dict[str, dict[str, Any]] = {}

    def get_auth_user(self, access_token: str) -> dict[str, Any]:
        user = self.auth_users.get(access_token)
        if user is None:
            raise SupabaseAPIError(status_code=401, message="Invalid token")
        return dict(user)

    def get_user_profile(self, user_id: str) -> dict[str, Any] | None:
        profile = self.profiles.get(user_id)
        return dict(profile) if profile is not None else None

    def list_auth_users(self, page: int = 1, per_page: int = 200) -> list[dict[str, Any]]:
        users = [dict(user) for user in self.auth_users.values()]
        start = max(page - 1, 0) * per_page
        return users[start : start + per_page]

    def create_auth_user(
        self,
        email: str,
        password: str,
        full_name: str | None = None,
        email_confirm: bool = True,
    ) -> dict[str, Any]:
        normalized_email = email.strip().lower()
        for existing in self.auth_users.values():
            if str(existing.get("email") or "").strip().lower() == normalized_email:
                raise SupabaseAPIError(
                    status_code=422,
                    message="A user with this email address has already been registered",
                )
        user_id = str(uuid.uuid4())
        record: dict[str, Any] = {
            "id": user_id,
            "email": email.strip(),
            "password": password,
            "email_confirmed_at": (
                datetime.datetime.now(datetime.timezone.utc).isoformat()
                if email_confirm
                else None
            ),
            "user_metadata": {"full_name": full_name} if full_name else {},
            "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        self.auth_users[user_id] = record
        return dict(record)

    def update_auth_user(
        self,
        user_id: str,
        *,
        email: str | None = None,
        password: str | None = None,
        email_confirm: bool | None = None,
        full_name: str | None = None,
    ) -> dict[str, Any]:
        user = self.auth_users.get(user_id)
        if user is None:
            raise SupabaseAPIError(status_code=404, message="User not found")
        if email is not None:
            normalized_email = email.strip().lower()
            for uid, existing in self.auth_users.items():
                if uid != user_id and str(existing.get("email") or "").strip().lower() == normalized_email:
                    raise SupabaseAPIError(
                        status_code=422,
                        message="A user with this email address has already been registered",
                    )
            user["email"] = email.strip()
        if password is not None:
            user["password"] = password
        if email_confirm is not None:
            user["email_confirmed_at"] = (
                datetime.datetime.now(datetime.timezone.utc).isoformat()
                if email_confirm
                else None
            )
        if full_name is not None:
            user["user_metadata"] = {"full_name": full_name}
        return dict(user)

    def delete_auth_user(self, user_id: str) -> None:
        if user_id not in self.auth_users:
            raise SupabaseAPIError(status_code=404, message="User not found")
        del self.auth_users[user_id]

    def update_user_profile(self, user_id: str, data: dict[str, Any]) -> dict[str, Any] | None:
        profile = self.profiles.get(user_id)
        if profile is None:
            return None
        profile.update(data)
        return dict(profile)

    def delete_user_profile(self, user_id: str) -> None:
        self.profiles.pop(user_id, None)

    def list_user_profiles(self) -> list[dict[str, Any]]:
        return [dict(profile) for profile in reversed(list(self.profiles.values()))]

    def create_user_profile(self, data: dict[str, Any]) -> dict[str, Any]:
        uid = str(data["id"])
        if uid in self.profiles:
            raise SupabaseAPIError(status_code=409, message="Duplicate user profile")
        record = {
            "id": uid,
            "role": data["role"],
            "full_name": data.get("full_name"),
            "firm_id": data.get("firm_id"),
            "company_id": data.get("company_id"),
            "created_at": data.get("created_at")
            or datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        self.profiles[uid] = record
        return dict(record)

    def upsert_user_profile(self, data: dict[str, Any]) -> dict[str, Any]:
        uid = str(data["id"])
        existing = self.profiles.get(uid, {})
        record = {
            "id": uid,
            "role": data["role"],
            "full_name": data.get("full_name"),
            "firm_id": data.get("firm_id"),
            "company_id": data.get("company_id"),
            "created_at": existing.get("created_at")
            or data.get("created_at")
            or datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        self.profiles[uid] = record
        return dict(record)

    def list_firms(self) -> list[dict[str, Any]]:
        return [dict(firm) for firm in reversed(list(self.firms.values()))]

    def get_firm(self, firm_id: str) -> dict[str, Any] | None:
        firm = self.firms.get(firm_id)
        return dict(firm) if firm is not None else None

    def create_firm(self, data: dict[str, Any]) -> dict[str, Any]:
        firm_id = str(data.get("id") or uuid.uuid4())
        record = {
            "id": firm_id,
            "name": data["name"],
            "rif": data.get("rif"),
            "contact_email": data.get("contact_email"),
            "is_active": data.get("is_active", True),
            "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        self.firms[firm_id] = record
        return dict(record)

    def update_firm(self, firm_id: str, data: dict[str, Any]) -> dict[str, Any] | None:
        firm = self.firms.get(firm_id)
        if firm is None:
            return None
        firm.update(data)
        return dict(firm)

    def delete_firm(self, firm_id: str) -> dict[str, Any] | None:
        firm = self.firms.pop(firm_id, None)
        if firm is None:
            return None
        for cid in [
            k for k, v in self.companies.items() if str(v.get("firm_id")) == str(firm_id)
        ]:
            self.companies.pop(cid, None)
        self.statements = [
            row for row in self.statements if str(row.get("firm_id")) != str(firm_id)
        ]
        return dict(firm)

    def list_companies(self, firm_id: str | None = None) -> list[dict[str, Any]]:
        items = list(self.companies.values())
        if firm_id is not None:
            items = [item for item in items if str(item.get("firm_id")) == str(firm_id)]
        return [dict(item) for item in reversed(items)]

    def get_company(self, company_id: str) -> dict[str, Any] | None:
        company = self.companies.get(company_id)
        return dict(company) if company is not None else None

    def create_company(self, data: dict[str, Any]) -> dict[str, Any]:
        for existing in self.companies.values():
            if existing["firm_id"] == data["firm_id"] and existing["rif"] == data["rif"]:
                raise SupabaseAPIError(status_code=409, message="Duplicate RIF in firm")
        company_id = str(data.get("id") or uuid.uuid4())
        record = {
            "id": company_id,
            "firm_id": str(data["firm_id"]),
            "business_name": data["business_name"],
            "rif": data["rif"],
            "default_bank": data.get("default_bank", "BDV"),
            "account_mask": data.get("account_mask"),
            "is_active": data.get("is_active", True),
            "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        self.companies[company_id] = record
        return dict(record)

    def update_company(self, company_id: str, data: dict[str, Any]) -> dict[str, Any] | None:
        company = self.companies.get(company_id)
        if company is None:
            return None
        company.update(data)
        return dict(company)

    def delete_company(self, company_id: str) -> dict[str, Any] | None:
        company = self.companies.pop(company_id, None)
        if company is None:
            return None
        self.statements = [
            row for row in self.statements if str(row.get("company_id")) != str(company_id)
        ]
        return dict(company)

    _VALID_STATEMENT_COLUMNS = frozenset(
        {
            "id",
            "firm_id",
            "company_id",
            "bank_code",
            "sudeban_code",
            "period_label",
            "original_pdf_filename",
            "pdf_storage_path",
            "excel_storage_path",
            "transactions_count",
            "unclassified_rows_count",
            "unclassified_rows_detail",
            "totals_summary",
            "created_by",
            "created_at",
        }
    )

    def insert_statement(self, data: dict[str, Any]) -> dict[str, Any]:
        unknown_columns = set(data.keys()) - self._VALID_STATEMENT_COLUMNS
        if unknown_columns:
            raise SupabaseAPIError(
                status_code=400,
                message="Unknown column in generated_statements",
            )
        stmt_id = str(data.get("id") or uuid.uuid4())
        record = {
            "id": stmt_id,
            "firm_id": str(data["firm_id"]),
            "company_id": str(data["company_id"]),
            "bank_code": data["bank_code"],
            "sudeban_code": data.get("sudeban_code"),
            "period_label": data["period_label"],
            "original_pdf_filename": data["original_pdf_filename"],
            "pdf_storage_path": data["pdf_storage_path"],
            "excel_storage_path": data["excel_storage_path"],
            "transactions_count": data.get("transactions_count", 0),
            "unclassified_rows_count": data.get("unclassified_rows_count", 0),
            "unclassified_rows_detail": data.get("unclassified_rows_detail", []),
            "totals_summary": data.get("totals_summary", {}),
            "created_by": data.get("created_by"),
            "created_at": data.get("created_at")
            or datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        self.statements.append(record)
        return dict(record)

    def list_statements(self, company_id: str, firm_id: str | None = None) -> list[dict[str, Any]]:
        rows = [
            row
            for row in self.statements
            if str(row.get("company_id")) == str(company_id)
            and (firm_id is None or str(row.get("firm_id")) == str(firm_id))
        ]
        return [dict(row) for row in reversed(rows)]

    def list_statements_by_firm(self, firm_id: str) -> list[dict[str, Any]]:
        rows = [row for row in self.statements if str(row.get("firm_id")) == str(firm_id)]
        return [dict(row) for row in reversed(rows)]

    def get_statement(self, statement_id: str) -> dict[str, Any] | None:
        for row in self.statements:
            if str(row.get("id")) == str(statement_id):
                return dict(row)
        return None

    def delete_statement(self, statement_id: str) -> dict[str, Any] | None:
        for idx, row in enumerate(self.statements):
            if str(row.get("id")) == str(statement_id):
                deleted = self.statements.pop(idx)
                return dict(deleted)
        return None

    def ensure_storage_bucket(self, bucket_name: str | None = None) -> dict[str, Any]:
        name = bucket_name or "statements-files"
        bucket = self.buckets.setdefault(name, {"id": name, "name": name, "public": False})
        return dict(bucket)

    def upload_file(
        self,
        storage_path: str,
        file_bytes: bytes,
        content_type: str,
        upsert: bool = True,
    ) -> str:
        clean_path = storage_path.lstrip("/")
        if not upsert and clean_path in self.storage_objects:
            raise SupabaseAPIError(status_code=409, message="Object already exists")
        self.storage_objects[clean_path] = {
            "bytes": file_bytes,
            "content_type": content_type,
        }
        return clean_path

    def delete_storage_file(self, storage_path: str, bucket: str | None = None) -> None:
        if not storage_path:
            return
        clean_path = storage_path.lstrip("/")
        self.storage_objects.pop(clean_path, None)

    def create_signed_url(self, storage_path: str, expires_in: int | None = None) -> str:
        clean_path = storage_path.lstrip("/")
        ttl = expires_in or 3600
        return f"https://mock.supabase.co/storage/v1/object/sign/statements-files/{clean_path}?token=mock&expires_in={ttl}"


class TestSaaSApi(unittest.TestCase):
    """End-to-end API tests covering RS256 JWT validation, RBAC, and tenant isolation."""

    private_key: rsa.RSAPrivateKey
    public_key: rsa.RSAPublicKey

    @classmethod
    def setUpClass(cls) -> None:
        cls.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.public_key = cls.private_key.public_key()

    def setUp(self) -> None:
        self.fake_supabase = FakeSupabaseServiceClient()

        self.superadmin_id = "00000000-0000-0000-0000-000000000001"
        self.firm_a_id = "11111111-1111-1111-1111-111111111111"
        self.firm_b_id = "22222222-2222-2222-2222-222222222222"
        self.firm_inactive_id = "33333333-3333-3333-3333-333333333333"

        self.firm_a_user_id = "00000000-0000-0000-0000-000000000011"
        self.firm_b_user_id = "00000000-0000-0000-0000-000000000022"
        self.inactive_firm_user_id = "00000000-0000-0000-0000-000000000033"
        self.client_user_id = "00000000-0000-0000-0000-000000000044"

        self.fake_supabase.firms[self.firm_a_id] = {
            "id": self.firm_a_id,
            "name": "Firma A Contadores C.A.",
            "rif": "J-40000001-1",
            "contact_email": "firmaa@example.com",
            "is_active": True,
            "created_at": "2026-10-01T00:00:00Z",
        }
        self.fake_supabase.firms[self.firm_b_id] = {
            "id": self.firm_b_id,
            "name": "Firma B Auditores C.A.",
            "rif": "J-40000002-2",
            "contact_email": "firmab@example.com",
            "is_active": True,
            "created_at": "2026-10-01T00:00:00Z",
        }
        self.fake_supabase.firms[self.firm_inactive_id] = {
            "id": self.firm_inactive_id,
            "name": "Firma Inactiva C.A.",
            "rif": "J-40000003-3",
            "contact_email": "inactiva@example.com",
            "is_active": False,
            "created_at": "2026-10-01T00:00:00Z",
        }

        self.company_a_id = "aaaa1111-1111-1111-1111-111111111111"
        self.company_b_id = "bbbb2222-2222-2222-2222-222222222222"

        self.fake_supabase.companies[self.company_a_id] = {
            "id": self.company_a_id,
            "firm_id": self.firm_a_id,
            "business_name": "COMERCIALIZADORA LOS ANDES, C.A.",
            "rif": "J-50360949-0",
            "default_bank": "BDT",
            "account_mask": "0175-****-4041",
            "is_active": True,
            "created_at": "2026-10-02T00:00:00Z",
        }
        self.fake_supabase.companies[self.company_b_id] = {
            "id": self.company_b_id,
            "firm_id": self.firm_b_id,
            "business_name": "Cliente Firma B C.A.",
            "rif": "J-50999999-9",
            "default_bank": "BDV",
            "account_mask": "0102-****-7885",
            "is_active": True,
            "created_at": "2026-10-02T00:00:00Z",
        }

        self.fake_supabase.profiles = {
            self.superadmin_id: {
                "id": self.superadmin_id,
                "role": "superadmin",
                "full_name": "Admin Global",
                "firm_id": None,
                "company_id": None,
            },
            self.firm_a_user_id: {
                "id": self.firm_a_user_id,
                "role": "accounting_firm",
                "full_name": "Contador Firma A",
                "firm_id": self.firm_a_id,
                "company_id": None,
            },
            self.firm_b_user_id: {
                "id": self.firm_b_user_id,
                "role": "accounting_firm",
                "full_name": "Contador Firma B",
                "firm_id": self.firm_b_id,
                "company_id": None,
            },
            self.inactive_firm_user_id: {
                "id": self.inactive_firm_user_id,
                "role": "accounting_firm",
                "full_name": "Contador Inactivo",
                "firm_id": self.firm_inactive_id,
                "company_id": None,
            },
            self.client_user_id: {
                "id": self.client_user_id,
                "role": "client_company",
                "full_name": "Usuario Cliente A",
                "firm_id": self.firm_a_id,
                "company_id": self.company_a_id,
            },
        }

        app.dependency_overrides[get_supabase_client] = lambda: self.fake_supabase
        self.addCleanup(app.dependency_overrides.clear)

        signing_patcher = patch(
            "app.core.auth._get_signing_key",
            side_effect=lambda token, jwks_url: self.public_key,
        )
        signing_patcher.start()
        self.addCleanup(signing_patcher.stop)

        self.client = _SyncTestClient(app)

    def _mint_rs256_token(
        self,
        user_id: str,
        *,
        email: str = "user@example.com",
        aud: str = "authenticated",
        expires_delta: datetime.timedelta = datetime.timedelta(minutes=30),
    ) -> str:
        now = datetime.datetime.now(datetime.timezone.utc)
        payload = {
            "sub": user_id,
            "email": email,
            "aud": aud,
            "iat": now,
            "exp": now + expires_delta,
        }
        return jwt.encode(payload, self.private_key, algorithm="RS256")

    def _auth_header(self, token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    def test_jwt_rs256_validation_and_rejections(self) -> None:
        # Missing Authorization header -> 401
        res_missing = self.client.get("/api/companies")
        self.assertEqual(res_missing.status_code, 401)

        # Expired RS256 token -> 401
        expired_token = self._mint_rs256_token(
            self.firm_a_user_id,
            expires_delta=datetime.timedelta(minutes=-5),
        )
        res_expired = self.client.get("/api/companies", headers=self._auth_header(expired_token))
        self.assertEqual(res_expired.status_code, 401)

        # Wrong audience (aud="anon") -> 401
        wrong_aud_token = self._mint_rs256_token(self.firm_a_user_id, aud="anon")
        res_aud = self.client.get("/api/companies", headers=self._auth_header(wrong_aud_token))
        self.assertEqual(res_aud.status_code, 401)

        # Unsupported algorithm (alg="none") -> 401
        header_b64 = (
            base64.urlsafe_b64encode(json.dumps({"alg": "none", "typ": "JWT"}).encode())
            .rstrip(b"=")
            .decode()
        )
        body_b64 = (
            base64.urlsafe_b64encode(
                json.dumps({"sub": self.firm_a_user_id, "aud": "authenticated"}).encode()
            )
            .rstrip(b"=")
            .decode()
        )
        none_token = f"{header_b64}.{body_b64}."
        res_alg = self.client.get("/api/companies", headers=self._auth_header(none_token))
        self.assertEqual(res_alg.status_code, 401)

        # Inactive accounting firm (is_active=False) -> 403
        inactive_token = self._mint_rs256_token(self.inactive_firm_user_id)
        res_inactive = self.client.get("/api/companies", headers=self._auth_header(inactive_token))
        self.assertEqual(res_inactive.status_code, 403)

        # Valid RS256 token with active profile -> 200
        valid_token = self._mint_rs256_token(self.firm_a_user_id)
        res_valid = self.client.get("/api/companies", headers=self._auth_header(valid_token))
        self.assertEqual(res_valid.status_code, 200)

    def test_superadmin_firms_crud_and_role_guard(self) -> None:
        firm_headers = self._auth_header(self._mint_rs256_token(self.firm_a_user_id))
        client_headers = self._auth_header(self._mint_rs256_token(self.client_user_id))
        super_headers = self._auth_header(self._mint_rs256_token(self.superadmin_id))

        # accounting_firm and client_company must be blocked with 403
        self.assertEqual(self.client.get("/api/firms", headers=firm_headers).status_code, 403)
        self.assertEqual(
            self.client.post("/api/firms", json={"name": "No Auth"}, headers=firm_headers).status_code,
            403,
        )
        self.assertEqual(self.client.get("/api/firms", headers=client_headers).status_code, 403)
        self.assertEqual(
            self.client.post("/api/firms", json={"name": "No Auth"}, headers=client_headers).status_code,
            403,
        )

        # superadmin POST /api/firms -> 201
        create_res = self.client.post(
            "/api/firms",
            json={
                "name": "Nueva Firma Contable C.A.",
                "rif": "J-40123456-7",
                "contact_email": "contacto@nuevafirma.com",
            },
            headers=super_headers,
        )
        self.assertEqual(create_res.status_code, 201)
        created_firm = create_res.json()
        self.assertEqual(created_firm["name"], "Nueva Firma Contable C.A.")
        firm_id = created_firm["id"]

        # superadmin GET /api/firms -> 200
        list_res = self.client.get("/api/firms", headers=super_headers)
        self.assertEqual(list_res.status_code, 200)
        self.assertTrue(any(item["id"] == firm_id for item in list_res.json()))

        # superadmin PATCH /api/firms/{firm_id} -> 200 with updated fields
        patch_res = self.client.patch(
            f"/api/firms/{firm_id}",
            json={"name": "Nueva Firma Actualizada C.A.", "is_active": False},
            headers=super_headers,
        )
        self.assertEqual(patch_res.status_code, 200)
        updated_firm = patch_res.json()
        self.assertEqual(updated_firm["name"], "Nueva Firma Actualizada C.A.")
        self.assertFalse(updated_firm["is_active"])

    def test_companies_crud_and_tenant_isolation(self) -> None:
        firm_a_headers = self._auth_header(self._mint_rs256_token(self.firm_a_user_id))
        client_headers = self._auth_header(self._mint_rs256_token(self.client_user_id))

        # Firm A creates company passing Firm B's firm_id -> must bind to Firm A
        create_res = self.client.post(
            "/api/companies",
            json={
                "business_name": "Comercial Los Andes C.A.",
                "rif": "J-50111222-3",
                "default_bank": "BDV",
                "firm_id": self.firm_b_id,
            },
            headers=firm_a_headers,
        )
        self.assertEqual(create_res.status_code, 201)
        created = create_res.json()
        self.assertEqual(created["firm_id"], self.firm_a_id)

        # Firm A GET /api/companies only sees Firm A companies
        list_res = self.client.get("/api/companies", headers=firm_a_headers)
        self.assertEqual(list_res.status_code, 200)
        returned_ids = {item["id"] for item in list_res.json()}
        self.assertIn(self.company_a_id, returned_ids)
        self.assertIn(created["id"], returned_ids)
        self.assertNotIn(self.company_b_id, returned_ids)
        self.assertTrue(all(item["firm_id"] == self.firm_a_id for item in list_res.json()))

        # Firm A PATCH on Firm B's company -> 403
        patch_cross = self.client.patch(
            f"/api/companies/{self.company_b_id}",
            json={"business_name": "Intento Cruzado"},
            headers=firm_a_headers,
        )
        self.assertEqual(patch_cross.status_code, 403)

        # Firm A creates company without default_bank or account_mask -> defaults to BDV
        multibank_res = self.client.post(
            "/api/companies",
            json={
                "business_name": "EMPRESA MULTIBANCO C.A.",
                "rif": "J-40999888-7",
            },
            headers=firm_a_headers,
        )
        self.assertEqual(multibank_res.status_code, 201, multibank_res.text)
        multibank_created = multibank_res.json()
        self.assertEqual(multibank_created["firm_id"], self.firm_a_id)
        self.assertEqual(multibank_created["default_bank"], "BDV")
        self.assertIsNone(multibank_created["account_mask"])

        # Short default_bank (< 2 chars) must fail validation
        short_bank_res = self.client.post(
            "/api/companies",
            json={
                "business_name": "EMPRESA INVALIDA C.A.",
                "rif": "J-40999888-8",
                "default_bank": "X",
            },
            headers=firm_a_headers,
        )
        self.assertEqual(short_bank_res.status_code, 422)

        # client_company GET /api/companies -> 403
        client_list = self.client.get("/api/companies", headers=client_headers)
        self.assertEqual(client_list.status_code, 403)

    def test_process_statement_bdv_and_bdt_end_to_end(self) -> None:
        self.assertTrue(BDT_PDF.exists(), f"Missing sample BDT PDF: {BDT_PDF}")
        firm_a_headers = self._auth_header(self._mint_rs256_token(self.firm_a_user_id))

        with BDT_PDF.open("rb") as fh:
            bdt_bytes = fh.read()

        res_bdt = self.client.post(
            "/api/statements/process",
            headers=firm_a_headers,
            data={"company_id": self.company_a_id, "period_label": "OCTUBRE 2026"},
            files={"file": (BDT_PDF.name, bdt_bytes, "application/pdf")},
        )
        self.assertEqual(res_bdt.status_code, 200, res_bdt.text)
        body = res_bdt.json()
        self.assertEqual(body["bank_code"], "BDT")
        self.assertEqual(body["bank_name"], "Banco Digital de los Trabajadores")
        self.assertEqual(body["sudeban_code"], "0175")
        self.assertEqual(body["account_number"], "0175-****-**-*****4041")
        self.assertEqual(body["transactions_count"], 230)
        self.assertGreater(body["unclassified_rows_count"], 0)
        self.assertEqual(body["totals_summary"]["debits_count"], 154)
        self.assertEqual(body["totals_summary"]["credits_count"], 76)
        self.assertTrue(body["excel_download_url"])
        self.assertTrue(body["pdf_download_url"])
        self.assertIn("statements-files", self.fake_supabase.buckets)

        prefix = f"{self.firm_a_id}/{self.company_a_id}/"
        self.assertEqual(len(self.fake_supabase.statements), 1)
        self.assertNotIn("bank_name", self.fake_supabase.statements[0])
        self.assertEqual(
            self.fake_supabase.statements[0]["totals_summary"].get("account_number"),
            "0175-****-**-*****4041",
        )
        stored_keys = list(self.fake_supabase.storage_objects.keys())
        self.assertEqual(len(stored_keys), 2)
        self.assertTrue(all(key.startswith(prefix) for key in stored_keys))
        self.assertTrue(any(key.endswith(".pdf") for key in stored_keys))
        self.assertTrue(any(key.endswith(".xlsx") for key in stored_keys))
        for key in stored_keys:
            self.assertGreater(len(self.fake_supabase.storage_objects[key]["bytes"]), 100)

        if BDV_PDF.exists():
            with BDV_PDF.open("rb") as fh:
                bdv_bytes = fh.read()
            res_bdv = self.client.post(
                "/api/statements/process",
                headers=firm_a_headers,
                data={"company_id": self.company_a_id, "period_label": "OCTUBRE 2026 BDV"},
                files={"file": (BDV_PDF.name, bdv_bytes, "application/pdf")},
            )
            self.assertEqual(res_bdv.status_code, 200, res_bdv.text)
            bdv_body = res_bdv.json()
            self.assertEqual(bdv_body["bank_code"], "BDV")
            self.assertEqual(bdv_body["bank_name"], "Banco de Venezuela")
            self.assertEqual(bdv_body["sudeban_code"], "0102")
            self.assertEqual(bdv_body["transactions_count"], 603)
            self.assertEqual(len(self.fake_supabase.statements), 2)

            list_res = self.client.get(
                "/api/statements",
                params={"company_id": self.company_a_id},
                headers=firm_a_headers,
            )
            self.assertEqual(list_res.status_code, 200, list_res.text)
            listed = list_res.json()
            self.assertEqual(len(listed), 2)
            by_bank = {item["bank_code"]: item for item in listed}
            self.assertEqual(by_bank["BDT"]["bank_name"], "Banco Digital de los Trabajadores")
            self.assertEqual(by_bank["BDT"]["account_number"], "0175-****-**-*****4041")
            self.assertEqual(by_bank["BDV"]["bank_name"], "Banco de Venezuela")
            self.assertEqual(by_bank["BDV"]["sudeban_code"], "0102")

    def test_process_and_list_statement_hydrates_bdv_account_and_tolerates_bucket_error(self) -> None:
        from app.schemas.statement import NormalizedTransaction, ParsedStatement, StatementTotalsSummary

        firm_a_headers = self._auth_header(self._mint_rs256_token(self.firm_a_user_id))
        parsed_bdv = ParsedStatement(
            bank_code="BDV",
            bank_name="Banco de Venezuela",
            sudeban_code="0102",
            company_name="COMERCIALIZADORA LOS ANDES, C.A.",
            rif="J-50360949-0",
            account_number="0102****7885",
            period_label="OCTUBRE 2026",
            transactions=[
                NormalizedTransaction(
                    row_index=1,
                    excel_row=8,
                    tx_date=datetime.date(2026, 10, 1),
                    reference="0000000000001",
                    description="PAGOMOVIL OTROS BANCOS",
                    movement_type="NC",
                    debit=0.0,
                    credit=150.0,
                    category_code="PAGO_MOVIL",
                    needs_review=False,
                )
            ],
            alerts=[],
            totals=StatementTotalsSummary(
                total_credits=150.0,
                total_debits=0.0,
                credits_count=1,
                debits_count=0,
            ),
        )

        with (
            patch("app.routers.statements.parse_uploaded_pdf_bytes", return_value=parsed_bdv),
            patch.object(
                self.fake_supabase,
                "ensure_storage_bucket",
                side_effect=SupabaseAPIError(status_code=403, message="Bucket inspect denied"),
            ),
        ):
            res_process = self.client.post(
                "/api/statements/process",
                headers=firm_a_headers,
                data={"company_id": self.company_a_id, "period_label": "OCTUBRE 2026"},
                files={"file": ("bdv_con_cuenta.pdf", b"%PDF-1.4 mock", "application/pdf")},
            )

        self.assertEqual(res_process.status_code, 200, res_process.text)
        processed = res_process.json()
        self.assertEqual(processed["bank_code"], "BDV")
        self.assertEqual(processed["bank_name"], "Banco de Venezuela")
        self.assertEqual(processed["sudeban_code"], "0102")
        self.assertEqual(processed["account_number"], "0102****7885")

        res_list = self.client.get(
            "/api/statements",
            params={"company_id": self.company_a_id},
            headers=firm_a_headers,
        )
        self.assertEqual(res_list.status_code, 200, res_list.text)
        items = res_list.json()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["bank_name"], "Banco de Venezuela")
        self.assertEqual(items[0]["sudeban_code"], "0102")
        self.assertEqual(items[0]["account_number"], "0102****7885")

        with self.assertRaises(SupabaseAPIError) as ctx:
            self.fake_supabase.insert_statement(
                {
                    "firm_id": self.firm_a_id,
                    "company_id": self.company_a_id,
                    "bank_code": "BDV",
                    "bank_name": "Banco de Venezuela",
                    "period_label": "OCTUBRE 2026",
                    "original_pdf_filename": "bad.pdf",
                    "pdf_storage_path": "p",
                    "excel_storage_path": "e",
                }
            )
        self.assertIn("Unknown column in generated_statements", ctx.exception.message)

    def test_process_statement_cross_tenant_blocked(self) -> None:
        firm_a_headers = self._auth_header(self._mint_rs256_token(self.firm_a_user_id))
        with BDT_PDF.open("rb") as fh:
            pdf_bytes = fh.read()

        res = self.client.post(
            "/api/statements/process",
            headers=firm_a_headers,
            data={"company_id": self.company_b_id, "period_label": "OCTUBRE 2026"},
            files={"file": (BDT_PDF.name, pdf_bytes, "application/pdf")},
        )
        self.assertEqual(res.status_code, 403)
        self.assertEqual(len(self.fake_supabase.storage_objects), 0)
        self.assertEqual(len(self.fake_supabase.statements), 0)

    def test_list_statements_and_signed_download_isolation(self) -> None:
        stmt_a = self.fake_supabase.insert_statement(
            {
                "firm_id": self.firm_a_id,
                "company_id": self.company_a_id,
                "bank_code": "BDT",
                "sudeban_code": "0175",
                "period_label": "OCTUBRE 2026",
                "original_pdf_filename": "bdt.pdf",
                "pdf_storage_path": f"{self.firm_a_id}/{self.company_a_id}/202610/original.pdf",
                "excel_storage_path": f"{self.firm_a_id}/{self.company_a_id}/202610/ESTADO.xlsx",
                "transactions_count": 230,
                "unclassified_rows_count": 10,
                "unclassified_rows_detail": [],
                "totals_summary": {
                    "debits_count": 154,
                    "credits_count": 76,
                    "bank_name": "Banco Digital de los Trabajadores",
                    "account_number": "0175-****-**-*****4041",
                    "sudeban_code": "0175",
                },
                "created_by": self.firm_a_user_id,
            }
        )
        stmt_b = self.fake_supabase.insert_statement(
            {
                "firm_id": self.firm_b_id,
                "company_id": self.company_b_id,
                "bank_code": "BDV",
                "sudeban_code": "0102",
                "period_label": "OCTUBRE 2026",
                "original_pdf_filename": "bdv.pdf",
                "pdf_storage_path": f"{self.firm_b_id}/{self.company_b_id}/202610/original.pdf",
                "excel_storage_path": f"{self.firm_b_id}/{self.company_b_id}/202610/ESTADO.xlsx",
                "transactions_count": 603,
                "unclassified_rows_count": 5,
                "unclassified_rows_detail": [],
                "totals_summary": {},
                "created_by": self.firm_b_user_id,
            }
        )

        firm_a_headers = self._auth_header(self._mint_rs256_token(self.firm_a_user_id))

        # Own company statements -> 200
        res_own_list = self.client.get(
            "/api/statements",
            params={"company_id": self.company_a_id},
            headers=firm_a_headers,
        )
        self.assertEqual(res_own_list.status_code, 200)
        self.assertEqual(len(res_own_list.json()), 1)
        self.assertEqual(res_own_list.json()[0]["id"], stmt_a["id"])
        self.assertEqual(res_own_list.json()[0]["bank_name"], "Banco Digital de los Trabajadores")
        self.assertEqual(res_own_list.json()[0]["account_number"], "0175-****-**-*****4041")

        # Cross-tenant company statements -> 403
        res_cross_list = self.client.get(
            "/api/statements",
            params={"company_id": self.company_b_id},
            headers=firm_a_headers,
        )
        self.assertEqual(res_cross_list.status_code, 403)

        # Own statement signed download xlsx and pdf -> 200
        res_dl_xlsx = self.client.get(
            f"/api/statements/{stmt_a['id']}/download",
            params={"file_type": "xlsx"},
            headers=firm_a_headers,
        )
        self.assertEqual(res_dl_xlsx.status_code, 200)
        self.assertTrue(res_dl_xlsx.json()["signed_url"])
        self.assertEqual(res_dl_xlsx.json()["file_type"], "xlsx")

        res_dl_pdf = self.client.get(
            f"/api/statements/{stmt_a['id']}/download",
            params={"file_type": "pdf"},
            headers=firm_a_headers,
        )
        self.assertEqual(res_dl_pdf.status_code, 200)
        self.assertTrue(res_dl_pdf.json()["signed_url"])
        self.assertEqual(res_dl_pdf.json()["file_type"], "pdf")

        # Cross-tenant statement signed download -> 403
        res_dl_cross = self.client.get(
            f"/api/statements/{stmt_b['id']}/download",
            params={"file_type": "xlsx"},
            headers=firm_a_headers,
        )
        self.assertEqual(res_dl_cross.status_code, 403)

    def test_firm_admin_provisioning_and_user_management(self) -> None:
        super_headers = self._auth_header(self._mint_rs256_token(self.superadmin_id))
        firm_headers = self._auth_header(self._mint_rs256_token(self.firm_a_user_id))
        client_headers = self._auth_header(self._mint_rs256_token(self.client_user_id))

        # 1. Partial admin credentials on POST /api/firms -> 422
        res_partial = self.client.post(
            "/api/firms",
            json={
                "name": "Firma Incompleta C.A.",
                "admin_email": "solo@firma.com",
            },
            headers=super_headers,
        )
        self.assertEqual(res_partial.status_code, 422)

        # Short admin password on POST /api/firms -> 422
        res_short_pw = self.client.post(
            "/api/firms",
            json={
                "name": "Firma Clave Corta C.A.",
                "admin_email": "corta@firma.com",
                "admin_password": "123",
            },
            headers=super_headers,
        )
        self.assertEqual(res_short_pw.status_code, 422)

        # 2. POST /api/firms with admin_email, admin_password, admin_full_name -> creates firm + accounting_firm profile
        res_firm_with_admin = self.client.post(
            "/api/firms",
            json={
                "name": "Firma Con Admin C.A.",
                "rif": "J-40999888-1",
                "admin_full_name": "Admin Firma Nueva",
                "admin_email": "admin@firmaconadmin.com",
                "admin_password": "password123",
            },
            headers=super_headers,
        )
        self.assertEqual(res_firm_with_admin.status_code, 201, res_firm_with_admin.text)
        created_firm = res_firm_with_admin.json()
        self.assertEqual(created_firm["name"], "Firma Con Admin C.A.")
        self.assertEqual(created_firm["contact_email"], "admin@firmaconadmin.com")

        admin_auth = next(
            (u for u in self.fake_supabase.auth_users.values() if u.get("email") == "admin@firmaconadmin.com"),
            None,
        )
        self.assertIsNotNone(admin_auth)
        assert admin_auth is not None
        admin_profile = self.fake_supabase.get_user_profile(admin_auth["id"])
        self.assertIsNotNone(admin_profile)
        assert admin_profile is not None
        self.assertEqual(admin_profile["role"], "accounting_firm")
        self.assertEqual(admin_profile["firm_id"], created_firm["id"])
        self.assertEqual(admin_profile["full_name"], "Admin Firma Nueva")

        # 3. Non-superadmin callers rejected on /api/firms/users -> 403
        self.assertEqual(self.client.get("/api/firms/users", headers=firm_headers).status_code, 403)
        self.assertEqual(self.client.get("/api/firms/users", headers=client_headers).status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/firms/users",
                json={
                    "email": "blocked@example.com",
                    "password": "password123",
                    "role": "superadmin",
                },
                headers=firm_headers,
            ).status_code,
            403,
        )

        # 4. POST /api/firms/users rejects accounting_firm without firm_id -> 422
        res_missing_firm = self.client.post(
            "/api/firms/users",
            json={
                "email": "sinfirma@example.com",
                "password": "password123",
                "role": "accounting_firm",
            },
            headers=super_headers,
        )
        self.assertEqual(res_missing_firm.status_code, 422)

        # 5. POST /api/firms/users creates superadmin (firm_id=None)
        res_super = self.client.post(
            "/api/firms/users",
            json={
                "email": "nuevo.super@example.com",
                "password": "password123",
                "full_name": "Nuevo SuperAdmin",
                "role": "superadmin",
                "firm_id": self.firm_a_id,
            },
            headers=super_headers,
        )
        self.assertEqual(res_super.status_code, 201, res_super.text)
        super_body = res_super.json()
        self.assertEqual(super_body["email"], "nuevo.super@example.com")
        self.assertEqual(super_body["role"], "superadmin")
        self.assertIsNone(super_body["firm_id"])
        self.assertEqual(super_body["full_name"], "Nuevo SuperAdmin")

        # 6. POST /api/firms/users creates accounting_firm bound to firm_a_id
        res_firm_user = self.client.post(
            "/api/firms/users",
            json={
                "email": "contador2@firmaa.com",
                "password": "password123",
                "full_name": "Contador Dos",
                "role": "accounting_firm",
                "firm_id": self.firm_a_id,
            },
            headers=super_headers,
        )
        self.assertEqual(res_firm_user.status_code, 201, res_firm_user.text)
        firm_user_body = res_firm_user.json()
        self.assertEqual(firm_user_body["email"], "contador2@firmaa.com")
        self.assertEqual(firm_user_body["role"], "accounting_firm")
        self.assertEqual(firm_user_body["firm_id"], self.firm_a_id)

        # 7. GET /api/firms/users lists profiles enriched with email
        res_list = self.client.get("/api/firms/users", headers=super_headers)
        self.assertEqual(res_list.status_code, 200, res_list.text)
        users_list = res_list.json()
        emails = {item["email"] for item in users_list if item.get("email")}
        self.assertIn("admin@firmaconadmin.com", emails)
        self.assertIn("nuevo.super@example.com", emails)
        self.assertIn("contador2@firmaa.com", emails)

    def test_superadmin_user_update_and_delete(self) -> None:
        super_headers = self._auth_header(self._mint_rs256_token(self.superadmin_id))
        firm_headers = self._auth_header(self._mint_rs256_token(self.firm_a_user_id))
        client_headers = self._auth_header(self._mint_rs256_token(self.client_user_id))

        created_res = self.client.post(
            "/api/firms/users",
            json={
                "email": "editor@firmaa.com",
                "password": "password123",
                "full_name": "Editor Inicial",
                "role": "accounting_firm",
                "firm_id": self.firm_a_id,
            },
            headers=super_headers,
        )
        self.assertEqual(created_res.status_code, 201, created_res.text)
        uid = created_res.json()["id"]

        # Non-superadmin blocked on PATCH and DELETE
        self.assertEqual(
            self.client.patch(
                f"/api/firms/users/{uid}",
                json={"full_name": "No Auth"},
                headers=firm_headers,
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.delete(f"/api/firms/users/{uid}", headers=client_headers).status_code,
            403,
        )

        # Short password rejected with 422
        short_pw_res = self.client.patch(
            f"/api/firms/users/{uid}",
            json={"password": "123"},
            headers=super_headers,
        )
        self.assertEqual(short_pw_res.status_code, 422)

        # Update email, password, full_name, and firm_id
        patch_res = self.client.patch(
            f"/api/firms/users/{uid}",
            json={
                "email": "editor.actualizado@firmab.com",
                "password": "newpassword456",
                "full_name": "Editor Actualizado",
                "role": "accounting_firm",
                "firm_id": self.firm_b_id,
            },
            headers=super_headers,
        )
        self.assertEqual(patch_res.status_code, 200, patch_res.text)
        body = patch_res.json()
        self.assertEqual(body["email"], "editor.actualizado@firmab.com")
        self.assertEqual(body["full_name"], "Editor Actualizado")
        self.assertEqual(body["role"], "accounting_firm")
        self.assertEqual(body["firm_id"], self.firm_b_id)
        self.assertEqual(self.fake_supabase.auth_users[uid]["email"], "editor.actualizado@firmab.com")
        self.assertEqual(self.fake_supabase.auth_users[uid]["password"], "newpassword456")
        self.assertEqual(
            self.fake_supabase.auth_users[uid]["user_metadata"].get("full_name"),
            "Editor Actualizado",
        )

        # Promote to superadmin clears firm_id
        promote_res = self.client.patch(
            f"/api/firms/users/{uid}",
            json={"role": "superadmin"},
            headers=super_headers,
        )
        self.assertEqual(promote_res.status_code, 200, promote_res.text)
        self.assertEqual(promote_res.json()["role"], "superadmin")
        self.assertIsNone(promote_res.json()["firm_id"])
        self.assertEqual(promote_res.json()["email"], "editor.actualizado@firmab.com")

        # Demoting back to accounting_firm without firm_id -> 422
        demote_missing_firm = self.client.patch(
            f"/api/firms/users/{uid}",
            json={"role": "accounting_firm"},
            headers=super_headers,
        )
        self.assertEqual(demote_missing_firm.status_code, 422)

        # Nonexistent user -> 404
        self.assertEqual(
            self.client.patch(
                "/api/firms/users/00000000-0000-0000-0000-000000009999",
                json={"full_name": "Ghost"},
                headers=super_headers,
            ).status_code,
            404,
        )

        # Self-delete guard -> 400
        self_delete_res = self.client.delete(
            f"/api/firms/users/{self.superadmin_id}",
            headers=super_headers,
        )
        self.assertEqual(self_delete_res.status_code, 400)
        self.assertIn("SuperAdmin", self_delete_res.json()["detail"])

        # Delete unknown user -> 404
        self.assertEqual(
            self.client.delete(
                "/api/firms/users/00000000-0000-0000-0000-000000009999",
                headers=super_headers,
            ).status_code,
            404,
        )

        # Delete created user -> 200 and removes auth + profile
        delete_res = self.client.delete(f"/api/firms/users/{uid}", headers=super_headers)
        self.assertEqual(delete_res.status_code, 200, delete_res.text)
        self.assertEqual(delete_res.json(), {"deleted": True, "id": uid})
        self.assertNotIn(uid, self.fake_supabase.auth_users)
        self.assertNotIn(uid, self.fake_supabase.profiles)

    def test_superadmin_delete_firm_cascades_all_resources(self) -> None:
        super_headers = self._auth_header(self._mint_rs256_token(self.superadmin_id))
        firm_headers = self._auth_header(self._mint_rs256_token(self.firm_a_user_id))

        # Non-superadmin -> 403
        self.assertEqual(
            self.client.delete(f"/api/firms/{self.firm_a_id}", headers=firm_headers).status_code,
            403,
        )
        # Missing firm -> 404
        self.assertEqual(
            self.client.delete(
                "/api/firms/99999999-9999-9999-9999-999999999999",
                headers=super_headers,
            ).status_code,
            404,
        )

        # Provision an auth-backed user for firm A
        user_res = self.client.post(
            "/api/firms/users",
            json={
                "email": "staff@firmaa.com",
                "password": "password123",
                "full_name": "Staff Firma A",
                "role": "accounting_firm",
                "firm_id": self.firm_a_id,
            },
            headers=super_headers,
        )
        self.assertEqual(user_res.status_code, 201)
        staff_uid = user_res.json()["id"]

        # Seed statements & storage objects for firm A and firm B
        pdf_a = f"{self.firm_a_id}/{self.company_a_id}/202610/original.pdf"
        xlsx_a = f"{self.firm_a_id}/{self.company_a_id}/202610/ESTADO.xlsx"
        pdf_b = f"{self.firm_b_id}/{self.company_b_id}/202610/original.pdf"
        xlsx_b = f"{self.firm_b_id}/{self.company_b_id}/202610/ESTADO.xlsx"
        self.fake_supabase.upload_file(pdf_a, b"%PDF-1.4 A", "application/pdf")
        self.fake_supabase.upload_file(xlsx_a, b"PK\x03\x04 A", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.fake_supabase.upload_file(pdf_b, b"%PDF-1.4 B", "application/pdf")
        self.fake_supabase.upload_file(xlsx_b, b"PK\x03\x04 B", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

        self.fake_supabase.insert_statement(
            {
                "firm_id": self.firm_a_id,
                "company_id": self.company_a_id,
                "bank_code": "BDT",
                "period_label": "OCTUBRE 2026",
                "original_pdf_filename": "a.pdf",
                "pdf_storage_path": pdf_a,
                "excel_storage_path": xlsx_a,
            }
        )
        self.fake_supabase.insert_statement(
            {
                "firm_id": self.firm_b_id,
                "company_id": self.company_b_id,
                "bank_code": "BDV",
                "period_label": "OCTUBRE 2026",
                "original_pdf_filename": "b.pdf",
                "pdf_storage_path": pdf_b,
                "excel_storage_path": xlsx_b,
            }
        )

        del_res = self.client.delete(f"/api/firms/{self.firm_a_id}", headers=super_headers)
        self.assertEqual(del_res.status_code, 200, del_res.text)
        self.assertEqual(del_res.json(), {"deleted": True, "id": self.firm_a_id})

        # Firm A + its users + its companies + its statements + its storage files are gone
        self.assertIsNone(self.fake_supabase.get_firm(self.firm_a_id))
        self.assertNotIn(staff_uid, self.fake_supabase.auth_users)
        self.assertNotIn(staff_uid, self.fake_supabase.profiles)
        self.assertNotIn(self.firm_a_user_id, self.fake_supabase.profiles)
        self.assertNotIn(self.client_user_id, self.fake_supabase.profiles)
        self.assertIsNone(self.fake_supabase.get_company(self.company_a_id))
        self.assertEqual(self.fake_supabase.list_statements_by_firm(self.firm_a_id), [])
        self.assertNotIn(pdf_a, self.fake_supabase.storage_objects)
        self.assertNotIn(xlsx_a, self.fake_supabase.storage_objects)

        # Superadmin and Firm B resources remain intact
        self.assertIn(self.superadmin_id, self.fake_supabase.profiles)
        self.assertIsNotNone(self.fake_supabase.get_firm(self.firm_b_id))
        self.assertIsNotNone(self.fake_supabase.get_company(self.company_b_id))
        self.assertEqual(len(self.fake_supabase.list_statements_by_firm(self.firm_b_id)), 1)
        self.assertIn(pdf_b, self.fake_supabase.storage_objects)
        self.assertIn(xlsx_b, self.fake_supabase.storage_objects)

    def test_delete_company_with_tenant_guard_and_storage_cleanup(self) -> None:
        firm_a_headers = self._auth_header(self._mint_rs256_token(self.firm_a_user_id))
        client_headers = self._auth_header(self._mint_rs256_token(self.client_user_id))
        super_headers = self._auth_header(self._mint_rs256_token(self.superadmin_id))

        pdf_a = f"{self.firm_a_id}/{self.company_a_id}/202610/original.pdf"
        xlsx_a = f"{self.firm_a_id}/{self.company_a_id}/202610/ESTADO.xlsx"
        pdf_b = f"{self.firm_b_id}/{self.company_b_id}/202610/original.pdf"
        xlsx_b = f"{self.firm_b_id}/{self.company_b_id}/202610/ESTADO.xlsx"
        self.fake_supabase.upload_file(pdf_a, b"%PDF A", "application/pdf")
        self.fake_supabase.upload_file(xlsx_a, b"XLSX A", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.fake_supabase.upload_file(pdf_b, b"%PDF B", "application/pdf")
        self.fake_supabase.upload_file(xlsx_b, b"XLSX B", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

        self.fake_supabase.insert_statement(
            {
                "firm_id": self.firm_a_id,
                "company_id": self.company_a_id,
                "bank_code": "BDT",
                "period_label": "OCTUBRE 2026",
                "original_pdf_filename": "a.pdf",
                "pdf_storage_path": pdf_a,
                "excel_storage_path": xlsx_a,
            }
        )
        self.fake_supabase.insert_statement(
            {
                "firm_id": self.firm_b_id,
                "company_id": self.company_b_id,
                "bank_code": "BDV",
                "period_label": "OCTUBRE 2026",
                "original_pdf_filename": "b.pdf",
                "pdf_storage_path": pdf_b,
                "excel_storage_path": xlsx_b,
            }
        )

        # client_company -> 403
        self.assertEqual(
            self.client.delete(
                f"/api/companies/{self.company_a_id}",
                headers=client_headers,
            ).status_code,
            403,
        )
        # Cross-firm -> 403
        self.assertEqual(
            self.client.delete(
                f"/api/companies/{self.company_b_id}",
                headers=firm_a_headers,
            ).status_code,
            403,
        )
        # Missing company -> 404
        self.assertEqual(
            self.client.delete(
                "/api/companies/99999999-9999-9999-9999-999999999999",
                headers=firm_a_headers,
            ).status_code,
            404,
        )

        # Own firm deletes company A -> 200
        del_a = self.client.delete(f"/api/companies/{self.company_a_id}", headers=firm_a_headers)
        self.assertEqual(del_a.status_code, 200, del_a.text)
        self.assertEqual(del_a.json(), {"deleted": True, "id": self.company_a_id})
        self.assertIsNone(self.fake_supabase.get_company(self.company_a_id))
        self.assertEqual(self.fake_supabase.list_statements(self.company_a_id), [])
        self.assertNotIn(pdf_a, self.fake_supabase.storage_objects)
        self.assertNotIn(xlsx_a, self.fake_supabase.storage_objects)

        # Company B remains intact, and superadmin can delete it
        self.assertIsNotNone(self.fake_supabase.get_company(self.company_b_id))
        self.assertIn(pdf_b, self.fake_supabase.storage_objects)
        del_b = self.client.delete(f"/api/companies/{self.company_b_id}", headers=super_headers)
        self.assertEqual(del_b.status_code, 200)
        self.assertIsNone(self.fake_supabase.get_company(self.company_b_id))
        self.assertNotIn(pdf_b, self.fake_supabase.storage_objects)
        self.assertNotIn(xlsx_b, self.fake_supabase.storage_objects)

    def test_delete_statement_with_tenant_guard_and_storage_cleanup(self) -> None:
        firm_a_headers = self._auth_header(self._mint_rs256_token(self.firm_a_user_id))
        client_headers = self._auth_header(self._mint_rs256_token(self.client_user_id))
        super_headers = self._auth_header(self._mint_rs256_token(self.superadmin_id))

        pdf_a = f"{self.firm_a_id}/{self.company_a_id}/202610/original.pdf"
        xlsx_a = f"{self.firm_a_id}/{self.company_a_id}/202610/ESTADO.xlsx"
        pdf_b = f"{self.firm_b_id}/{self.company_b_id}/202610/original.pdf"
        xlsx_b = f"{self.firm_b_id}/{self.company_b_id}/202610/ESTADO.xlsx"
        self.fake_supabase.upload_file(pdf_a, b"%PDF A", "application/pdf")
        self.fake_supabase.upload_file(xlsx_a, b"XLSX A", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.fake_supabase.upload_file(pdf_b, b"%PDF B", "application/pdf")
        self.fake_supabase.upload_file(xlsx_b, b"XLSX B", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

        stmt_a = self.fake_supabase.insert_statement(
            {
                "firm_id": self.firm_a_id,
                "company_id": self.company_a_id,
                "bank_code": "BDT",
                "period_label": "OCTUBRE 2026",
                "original_pdf_filename": "a.pdf",
                "pdf_storage_path": pdf_a,
                "excel_storage_path": xlsx_a,
            }
        )
        stmt_b = self.fake_supabase.insert_statement(
            {
                "firm_id": self.firm_b_id,
                "company_id": self.company_b_id,
                "bank_code": "BDV",
                "period_label": "OCTUBRE 2026",
                "original_pdf_filename": "b.pdf",
                "pdf_storage_path": pdf_b,
                "excel_storage_path": xlsx_b,
            }
        )

        # client_company -> 403
        self.assertEqual(
            self.client.delete(
                f"/api/statements/{stmt_a['id']}",
                headers=client_headers,
            ).status_code,
            403,
        )
        # Cross-firm -> 403
        self.assertEqual(
            self.client.delete(
                f"/api/statements/{stmt_b['id']}",
                headers=firm_a_headers,
            ).status_code,
            403,
        )
        # Missing statement -> 404
        self.assertEqual(
            self.client.delete(
                "/api/statements/99999999-9999-9999-9999-999999999999",
                headers=firm_a_headers,
            ).status_code,
            404,
        )

        # Own statement deletion -> 200 + storage cleanup, company still exists
        del_a = self.client.delete(f"/api/statements/{stmt_a['id']}", headers=firm_a_headers)
        self.assertEqual(del_a.status_code, 200, del_a.text)
        self.assertEqual(del_a.json(), {"deleted": True, "id": stmt_a["id"]})
        self.assertIsNone(self.fake_supabase.get_statement(stmt_a["id"]))
        self.assertNotIn(pdf_a, self.fake_supabase.storage_objects)
        self.assertNotIn(xlsx_a, self.fake_supabase.storage_objects)
        self.assertIsNotNone(self.fake_supabase.get_company(self.company_a_id))

        # Superadmin can delete statement B
        del_b = self.client.delete(f"/api/statements/{stmt_b['id']}", headers=super_headers)
        self.assertEqual(del_b.status_code, 200)
        self.assertIsNone(self.fake_supabase.get_statement(stmt_b["id"]))
        self.assertNotIn(pdf_b, self.fake_supabase.storage_objects)
        self.assertNotIn(xlsx_b, self.fake_supabase.storage_objects)

    def test_supabase_client_crud_storage_and_seed_company_name(self) -> None:
        from app.core.config import Settings
        from app.core.supabase_client import SupabaseServiceClient
        from scripts import seed_supabase as seed_mod

        self.assertEqual(seed_mod.DEMO_COMPANY_NAME, "COMERCIALIZADORA LOS ANDES, C.A.")
        self.assertNotIn("cyber", seed_mod.DEMO_COMPANY_NAME.lower())

        captured: list[tuple[str, str, str, Any]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            body_raw = request.content.decode("utf-8") if request.content else ""
            body_json = json.loads(body_raw) if body_raw else None
            captured.append((request.method, request.url.path, request.url.query.decode("utf-8"), body_json))
            if request.method == "DELETE" and request.url.path.endswith("/missing-404.pdf"):
                return httpx.Response(404, json={"message": "Object not found"})
            if request.method == "DELETE" and request.url.path.endswith("/missing-400.pdf"):
                return httpx.Response(400, json={"message": "not_found"})
            if request.method == "DELETE" and request.url.path.endswith("/error-500.pdf"):
                return httpx.Response(500, json={"message": "Storage unavailable"})
            if request.method == "GET" and request.url.path == "/rest/v1/generated_statements":
                return httpx.Response(200, json=[{"id": "s1", "firm_id": "f1"}])
            if request.method in ("PATCH", "DELETE") and request.url.path.startswith("/rest/v1/"):
                return httpx.Response(200, json=[{"id": "row-1"}])
            return httpx.Response(200, json={"id": "row-1", "email": "new@example.com"})

        client = SupabaseServiceClient(
            settings=Settings(
                supabase_url="https://example.supabase.co",
                supabase_anon_key="anon-key",
                supabase_service_role_key="service-key",
                supabase_jwt_secret="",
                storage_bucket="statements-files",
            ),
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        )

        client.update_auth_user("u1", email="new@example.com", password="secret123", full_name="New Name")
        client.update_user_profile("u1", {"role": "superadmin", "firm_id": None})
        client.delete_user_profile("u1")
        client.delete_firm("f1")
        client.delete_company("c1")
        stmts = client.list_statements_by_firm("f1")
        self.assertEqual(len(stmts), 1)
        client.delete_statement("s1")
        client.delete_storage_file("")
        client.delete_storage_file("f1/c1/missing-404.pdf")
        client.delete_storage_file("f1/c1/missing-400.pdf")
        client.delete_storage_file("f1/c1/ok.pdf")
        with self.assertRaises(SupabaseAPIError):
            client.delete_storage_file("f1/c1/error-500.pdf")

        self.assertEqual(captured[0][0:2], ("PUT", "/auth/v1/admin/users/u1"))
        self.assertEqual(captured[0][3]["email"], "new@example.com")
        self.assertEqual(captured[1][0:2], ("PATCH", "/rest/v1/user_profiles"))
        self.assertEqual(captured[2][0:2], ("DELETE", "/rest/v1/user_profiles"))
        self.assertEqual(captured[3][0:2], ("DELETE", "/rest/v1/accounting_firms"))
        self.assertEqual(captured[4][0:2], ("DELETE", "/rest/v1/client_companies"))
        self.assertEqual(captured[5][0:2], ("GET", "/rest/v1/generated_statements"))
        self.assertIn("firm_id=eq.f1", captured[5][2])
        self.assertEqual(captured[6][0:2], ("DELETE", "/rest/v1/generated_statements"))
        self.assertEqual(captured[9][0:2], ("DELETE", "/storage/v1/object/statements-files/f1/c1/ok.pdf"))


if __name__ == "__main__":
    unittest.main()
