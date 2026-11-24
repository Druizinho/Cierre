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


def _ensure_fastapi_compat_shim() -> None:
    """Register a Starlette-backed FastAPI compatibility shim if fastapi is not installed."""
    try:
        import fastapi  # noqa: F401

        return
    except ModuleNotFoundError:
        pass

    import httpx
    from pydantic import BaseModel, ValidationError
    from starlette import status as starlette_status
    from starlette.applications import Starlette
    from starlette.datastructures import UploadFile as StarletteUploadFile
    from starlette.formparsers import MultiPartParser as StarletteMultiPartParser
    from starlette.middleware.cors import CORSMiddleware as StarletteCORSMiddleware
    from starlette.requests import Request
    from starlette.responses import JSONResponse as StarletteJSONResponse
    from starlette.responses import Response as StarletteResponse

    # Keep large sample PDF uploads (e.g. 7.3 MB BDV PDF) in memory so Starlette's
    # UploadFile does not shell out to anyio worker threads during sync ASGI tests.
    StarletteMultiPartParser.spool_max_size = 50 * 1024 * 1024

    class _SyncASGITransport(httpx.BaseTransport):
        def __init__(self, asgi_app: Any) -> None:
            self.asgi_app = asgi_app

        def handle_request(self, request: httpx.Request) -> httpx.Response:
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

            coro = _invoke()
            try:
                coro.send(None)
            except StopIteration as stop:
                status_code, raw_headers, response_body = stop.value
            else:
                coro.close()
                raise RuntimeError("ASGI coroutine yielded unexpectedly in sync test transport.")

            return httpx.Response(
                status_code=status_code,
                headers=raw_headers,
                content=response_body,
                request=request,
            )

    class StarletteTestClient(httpx.Client):
        def __init__(self, asgi_app: Any, base_url: str = "http://testserver") -> None:
            super().__init__(transport=_SyncASGITransport(asgi_app), base_url=base_url)
            self.app = asgi_app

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
    testclient_mod.TestClient = StarletteTestClient  # type: ignore[attr-defined]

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

from fastapi.testclient import TestClient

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

    def insert_statement(self, data: dict[str, Any]) -> dict[str, Any]:
        stmt_id = str(data.get("id") or uuid.uuid4())
        record = {
            "id": stmt_id,
            "firm_id": str(data["firm_id"]),
            "company_id": str(data["company_id"]),
            "bank_code": data["bank_code"],
            "bank_name": data.get("bank_name"),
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
            "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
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

    def get_statement(self, statement_id: str) -> dict[str, Any] | None:
        for row in self.statements:
            if str(row.get("id")) == str(statement_id):
                return dict(row)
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
            "business_name": "CYBER BROTHER 3000 C.A.",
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

        self.client = TestClient(app)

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
        self.assertEqual(body["sudeban_code"], "0175")
        self.assertEqual(body["transactions_count"], 230)
        self.assertGreater(body["unclassified_rows_count"], 0)
        self.assertEqual(body["totals_summary"]["debits_count"], 154)
        self.assertEqual(body["totals_summary"]["credits_count"], 76)
        self.assertTrue(body["excel_download_url"])
        self.assertTrue(body["pdf_download_url"])

        prefix = f"{self.firm_a_id}/{self.company_a_id}/"
        self.assertEqual(len(self.fake_supabase.statements), 1)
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
            self.assertEqual(bdv_body["sudeban_code"], "0102")
            self.assertEqual(bdv_body["transactions_count"], 603)
            self.assertEqual(len(self.fake_supabase.statements), 2)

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
                "bank_name": "Banco Digital de los Trabajadores",
                "sudeban_code": "0175",
                "period_label": "OCTUBRE 2026",
                "original_pdf_filename": "bdt.pdf",
                "pdf_storage_path": f"{self.firm_a_id}/{self.company_a_id}/202610/original.pdf",
                "excel_storage_path": f"{self.firm_a_id}/{self.company_a_id}/202610/ESTADO.xlsx",
                "transactions_count": 230,
                "unclassified_rows_count": 10,
                "unclassified_rows_detail": [],
                "totals_summary": {"debits_count": 154, "credits_count": 76},
                "created_by": self.firm_a_user_id,
            }
        )
        stmt_b = self.fake_supabase.insert_statement(
            {
                "firm_id": self.firm_b_id,
                "company_id": self.company_b_id,
                "bank_code": "BDV",
                "bank_name": "Banco de Venezuela",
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


if __name__ == "__main__":
    unittest.main()
