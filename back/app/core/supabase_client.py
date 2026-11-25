"""Lightweight HTTPX client for Supabase Auth, PostgREST, and Storage APIs."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

from app.core.config import Settings, get_settings


class SupabaseAPIError(Exception):
    """Error raised when a Supabase HTTP API request fails."""

    def __init__(self, status_code: int, message: str, payload: Any = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.payload = payload


def _extract_error_message(status_code: int, payload: Any) -> str:
    if isinstance(payload, dict):
        for key in ("message", "msg", "error_description", "error"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    elif isinstance(payload, str) and payload.strip():
        return payload.strip()
    return f"Supabase API error ({status_code})"


def _first_or_none(payload: Any) -> dict[str, Any] | None:
    if isinstance(payload, list):
        return payload[0] if payload else None
    if isinstance(payload, dict):
        return payload
    return None


class SupabaseServiceClient:
    """Service-role Supabase REST and Storage client backed directly by httpx."""

    def __init__(self, settings: Settings | None = None, http_client: Any = None) -> None:
        self.settings = settings or get_settings()
        self.base_url = self.settings.supabase_url.rstrip("/")
        self._http_client = http_client

    def _service_headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "apikey": self.settings.supabase_service_role_key,
            "Authorization": f"Bearer {self.settings.supabase_service_role_key}",
        }
        if extra:
            headers.update(extra)
        return headers

    def _request(
        self,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
        json: Any = None,
        content: bytes | None = None,
    ) -> Any:
        if not self.base_url:
            raise SupabaseAPIError(status_code=500, message="SUPABASE_URL is not configured.")

        url = f"{self.base_url}{path}"
        request_headers = self._service_headers() if headers is None else headers

        try:
            if self._http_client is not None:
                response = self._http_client.request(
                    method,
                    url,
                    headers=request_headers,
                    params=params,
                    json=json,
                    content=content,
                )
            else:
                with httpx.Client(timeout=30.0) as client:
                    response = client.request(
                        method,
                        url,
                        headers=request_headers,
                        params=params,
                        json=json,
                        content=content,
                    )
        except httpx.HTTPError as exc:
            raise SupabaseAPIError(
                status_code=502,
                message=f"Supabase request failed: {exc}",
                payload=None,
            ) from exc

        payload: Any = None
        if response.content:
            try:
                payload = response.json()
            except ValueError:
                payload = response.text

        if response.status_code >= 400:
            raise SupabaseAPIError(
                status_code=response.status_code,
                message=_extract_error_message(response.status_code, payload),
                payload=payload,
            )

        return payload

    def get_auth_user(self, access_token: str) -> dict[str, Any]:
        api_key = self.settings.supabase_anon_key or self.settings.supabase_service_role_key
        payload = self._request(
            "GET",
            "/auth/v1/user",
            headers={
                "apikey": api_key,
                "Authorization": f"Bearer {access_token}",
            },
        )
        return payload if isinstance(payload, dict) else {}

    def get_user_profile(self, user_id: str) -> dict[str, Any] | None:
        payload = self._request(
            "GET",
            "/rest/v1/user_profiles",
            params={"id": f"eq.{user_id}", "select": "*"},
        )
        return _first_or_none(payload)

    def list_auth_users(self, page: int = 1, per_page: int = 200) -> list[dict[str, Any]]:
        payload = self._request(
            "GET",
            "/auth/v1/admin/users",
            headers=self._service_headers(),
            params={"page": str(page), "per_page": str(per_page)},
        )
        if isinstance(payload, dict):
            users = payload.get("users", [])
            return users if isinstance(users, list) else []
        if isinstance(payload, list):
            return payload
        return []

    def create_auth_user(
        self,
        email: str,
        password: str,
        full_name: str | None = None,
        email_confirm: bool = True,
    ) -> dict[str, Any]:
        json_body: dict[str, Any] = {
            "email": email,
            "password": password,
            "email_confirm": email_confirm,
            "user_metadata": {"full_name": full_name} if full_name else {},
        }
        payload = self._request(
            "POST",
            "/auth/v1/admin/users",
            headers=self._service_headers(),
            json=json_body,
        )
        return payload if isinstance(payload, dict) else {}

    def update_auth_user(
        self,
        user_id: str,
        *,
        email: str | None = None,
        password: str | None = None,
        email_confirm: bool | None = None,
        full_name: str | None = None,
    ) -> dict[str, Any]:
        json_body: dict[str, Any] = {}
        if email is not None:
            json_body["email"] = email
        if password is not None:
            json_body["password"] = password
        if email_confirm is not None:
            json_body["email_confirm"] = email_confirm
        if full_name is not None:
            json_body["user_metadata"] = {"full_name": full_name}

        encoded_id = quote(user_id, safe="")
        payload = self._request(
            "PUT",
            f"/auth/v1/admin/users/{encoded_id}",
            headers=self._service_headers(),
            json=json_body,
        )
        return payload if isinstance(payload, dict) else {}

    def delete_auth_user(self, user_id: str) -> None:
        encoded_id = quote(user_id, safe="")
        self._request(
            "DELETE",
            f"/auth/v1/admin/users/{encoded_id}",
            headers=self._service_headers(),
        )

    def update_user_profile(self, user_id: str, data: dict[str, Any]) -> dict[str, Any] | None:
        payload = self._request(
            "PATCH",
            "/rest/v1/user_profiles",
            headers=self._service_headers({"Prefer": "return=representation"}),
            params={"id": f"eq.{user_id}"},
            json=data,
        )
        return _first_or_none(payload)

    def delete_user_profile(self, user_id: str) -> None:
        self._request(
            "DELETE",
            "/rest/v1/user_profiles",
            headers=self._service_headers(),
            params={"id": f"eq.{user_id}"},
        )

    def list_user_profiles(self) -> list[dict[str, Any]]:
        payload = self._request(
            "GET",
            "/rest/v1/user_profiles",
            params={"select": "*", "order": "created_at.desc"},
        )
        return payload if isinstance(payload, list) else []

    def create_user_profile(self, data: dict[str, Any]) -> dict[str, Any]:
        payload = self._request(
            "POST",
            "/rest/v1/user_profiles",
            headers=self._service_headers({"Prefer": "return=representation"}),
            json=data,
        )
        return _first_or_none(payload) or {}

    def upsert_user_profile(self, data: dict[str, Any]) -> dict[str, Any]:
        payload = self._request(
            "POST",
            "/rest/v1/user_profiles",
            headers=self._service_headers(
                {"Prefer": "resolution=merge-duplicates,return=representation"}
            ),
            params={"on_conflict": "id"},
            json=data,
        )
        return _first_or_none(payload) or {}

    def list_firms(self) -> list[dict[str, Any]]:
        payload = self._request(
            "GET",
            "/rest/v1/accounting_firms",
            params={"select": "*", "order": "created_at.desc"},
        )
        return payload if isinstance(payload, list) else []

    def get_firm(self, firm_id: str) -> dict[str, Any] | None:
        payload = self._request(
            "GET",
            "/rest/v1/accounting_firms",
            params={"id": f"eq.{firm_id}", "select": "*"},
        )
        return _first_or_none(payload)

    def create_firm(self, data: dict[str, Any]) -> dict[str, Any]:
        payload = self._request(
            "POST",
            "/rest/v1/accounting_firms",
            headers=self._service_headers({"Prefer": "return=representation"}),
            json=data,
        )
        return _first_or_none(payload) or {}

    def update_firm(self, firm_id: str, data: dict[str, Any]) -> dict[str, Any] | None:
        payload = self._request(
            "PATCH",
            "/rest/v1/accounting_firms",
            headers=self._service_headers({"Prefer": "return=representation"}),
            params={"id": f"eq.{firm_id}"},
            json=data,
        )
        return _first_or_none(payload)

    def delete_firm(self, firm_id: str) -> dict[str, Any] | None:
        payload = self._request(
            "DELETE",
            "/rest/v1/accounting_firms",
            headers=self._service_headers({"Prefer": "return=representation"}),
            params={"id": f"eq.{firm_id}"},
        )
        return _first_or_none(payload)

    def list_companies(self, firm_id: str | None = None) -> list[dict[str, Any]]:
        params: dict[str, str] = {"select": "*", "order": "created_at.desc"}
        if firm_id:
            params["firm_id"] = f"eq.{firm_id}"
        payload = self._request(
            "GET",
            "/rest/v1/client_companies",
            params=params,
        )
        return payload if isinstance(payload, list) else []

    def get_company(self, company_id: str) -> dict[str, Any] | None:
        payload = self._request(
            "GET",
            "/rest/v1/client_companies",
            params={"id": f"eq.{company_id}", "select": "*"},
        )
        return _first_or_none(payload)

    def create_company(self, data: dict[str, Any]) -> dict[str, Any]:
        payload = self._request(
            "POST",
            "/rest/v1/client_companies",
            headers=self._service_headers({"Prefer": "return=representation"}),
            json=data,
        )
        return _first_or_none(payload) or {}

    def update_company(self, company_id: str, data: dict[str, Any]) -> dict[str, Any] | None:
        payload = self._request(
            "PATCH",
            "/rest/v1/client_companies",
            headers=self._service_headers({"Prefer": "return=representation"}),
            params={"id": f"eq.{company_id}"},
            json=data,
        )
        return _first_or_none(payload)

    def delete_company(self, company_id: str) -> dict[str, Any] | None:
        payload = self._request(
            "DELETE",
            "/rest/v1/client_companies",
            headers=self._service_headers({"Prefer": "return=representation"}),
            params={"id": f"eq.{company_id}"},
        )
        return _first_or_none(payload)

    def insert_statement(self, data: dict[str, Any]) -> dict[str, Any]:
        payload = self._request(
            "POST",
            "/rest/v1/generated_statements",
            headers=self._service_headers({"Prefer": "return=representation"}),
            json=data,
        )
        return _first_or_none(payload) or {}

    def list_statements(self, company_id: str, firm_id: str | None = None) -> list[dict[str, Any]]:
        params: dict[str, str] = {
            "company_id": f"eq.{company_id}",
            "select": "*",
            "order": "created_at.desc",
        }
        if firm_id:
            params["firm_id"] = f"eq.{firm_id}"
        payload = self._request(
            "GET",
            "/rest/v1/generated_statements",
            params=params,
        )
        return payload if isinstance(payload, list) else []

    def list_statements_by_firm(self, firm_id: str) -> list[dict[str, Any]]:
        payload = self._request(
            "GET",
            "/rest/v1/generated_statements",
            params={"select": "*", "firm_id": f"eq.{firm_id}", "order": "created_at.desc"},
        )
        return payload if isinstance(payload, list) else []

    def get_statement(self, statement_id: str) -> dict[str, Any] | None:
        payload = self._request(
            "GET",
            "/rest/v1/generated_statements",
            params={"id": f"eq.{statement_id}", "select": "*"},
        )
        return _first_or_none(payload)

    def delete_statement(self, statement_id: str) -> dict[str, Any] | None:
        payload = self._request(
            "DELETE",
            "/rest/v1/generated_statements",
            headers=self._service_headers({"Prefer": "return=representation"}),
            params={"id": f"eq.{statement_id}"},
        )
        return _first_or_none(payload)

    def ensure_storage_bucket(self, bucket_name: str | None = None) -> dict[str, Any]:
        bucket = (bucket_name or self.settings.storage_bucket).strip()
        encoded_bucket = quote(bucket, safe="")
        try:
            payload = self._request("GET", f"/storage/v1/bucket/{encoded_bucket}")
            return payload if isinstance(payload, dict) else {"id": bucket, "name": bucket}
        except SupabaseAPIError as exc:
            if exc.status_code not in (400, 404):
                raise

        created = self._request(
            "POST",
            "/storage/v1/bucket",
            json={"id": bucket, "name": bucket, "public": False},
        )
        return created if isinstance(created, dict) else {"id": bucket, "name": bucket, "public": False}

    def upload_file(
        self,
        storage_path: str,
        file_bytes: bytes,
        content_type: str,
        upsert: bool = True,
    ) -> str:
        bucket = self.settings.storage_bucket.strip()
        clean_path = storage_path.lstrip("/")
        encoded_bucket = quote(bucket, safe="")
        encoded_path = quote(clean_path, safe="/")
        self._request(
            "POST",
            f"/storage/v1/object/{encoded_bucket}/{encoded_path}",
            headers=self._service_headers(
                {
                    "Content-Type": content_type,
                    "x-upsert": "true" if upsert else "false",
                }
            ),
            content=file_bytes,
        )
        return clean_path

    def delete_storage_file(self, storage_path: str, bucket: str | None = None) -> None:
        if not storage_path:
            return
        target_bucket = (bucket or self.settings.storage_bucket).strip()
        clean_path = storage_path.lstrip("/")
        if not clean_path:
            return
        encoded_bucket = quote(target_bucket, safe="")
        encoded_path = quote(clean_path, safe="/")
        try:
            self._request(
                "DELETE",
                f"/storage/v1/object/{encoded_bucket}/{encoded_path}",
                headers=self._service_headers(),
            )
        except SupabaseAPIError as exc:
            if exc.status_code not in (400, 404):
                raise

    def create_signed_url(self, storage_path: str, expires_in: int | None = None) -> str:
        bucket = self.settings.storage_bucket.strip()
        clean_path = storage_path.lstrip("/")
        encoded_bucket = quote(bucket, safe="")
        encoded_path = quote(clean_path, safe="/")
        ttl = expires_in or self.settings.signed_url_expires_in
        payload = self._request(
            "POST",
            f"/storage/v1/object/sign/{encoded_bucket}/{encoded_path}",
            json={"expiresIn": ttl},
        )
        raw_url = None
        if isinstance(payload, dict):
            raw_url = payload.get("signedURL") or payload.get("signedUrl")
        if not isinstance(raw_url, str) or not raw_url.strip():
            raise SupabaseAPIError(
                status_code=500,
                message="Supabase did not return a signed URL.",
                payload=payload,
            )

        signed_url = raw_url.strip()
        if signed_url.startswith("http://") or signed_url.startswith("https://"):
            return signed_url
        if signed_url.startswith("/storage/v1"):
            return f"{self.base_url}{signed_url}"
        if signed_url.startswith("storage/v1"):
            return f"{self.base_url}/{signed_url}"
        if signed_url.startswith("/"):
            return f"{self.base_url}/storage/v1{signed_url}"
        return f"{self.base_url}/storage/v1/{signed_url}"


def get_supabase_client() -> SupabaseServiceClient:
    """Construct a SupabaseServiceClient using current Settings."""
    return SupabaseServiceClient(settings=get_settings())
