"""Application configuration loaded dynamically from environment and .env files."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

import dotenv

_ENV_LOADED = False
DEFAULT_CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"


def parse_cors_origins(raw: str | None) -> list[str]:
    """Parse comma-separated CORS origins, stripping whitespace and trailing slashes."""
    if raw is not None:
        cleaned = [origin.strip().rstrip("/") for origin in raw.split(",")]
        origins = [origin for origin in cleaned if origin]
        if origins:
            return origins
    return [origin.strip().rstrip("/") for origin in DEFAULT_CORS_ORIGINS.split(",") if origin.strip()]


def _ensure_env_loaded() -> None:
    """Load .env from repo root or backend root once without overriding existing env vars."""
    global _ENV_LOADED
    if _ENV_LOADED:
        return

    resolved = Path(__file__).resolve()
    root_env = resolved.parents[3] / ".env"
    back_env = resolved.parents[2] / ".env"

    if root_env.is_file():
        dotenv.load_dotenv(dotenv_path=root_env, override=False)
    elif back_env.is_file():
        dotenv.load_dotenv(dotenv_path=back_env, override=False)

    _ENV_LOADED = True


_ensure_env_loaded()


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings for Supabase integration and CORS."""

    supabase_url: str
    supabase_anon_key: str
    supabase_service_role_key: str
    supabase_jwt_secret: str
    storage_bucket: str = "statements-files"
    cors_origins: str = DEFAULT_CORS_ORIGINS
    signed_url_expires_in: int = 3600

    @property
    def jwks_url(self) -> str:
        return f"{self.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"

    @property
    def cors_origins_list(self) -> list[str]:
        return parse_cors_origins(self.cors_origins)


def get_settings() -> Settings:
    """Build Settings from the current environment after ensuring .env is loaded."""
    _ensure_env_loaded()

    raw_expires = os.getenv("SIGNED_URL_EXPIRES_IN", "3600").strip()
    try:
        signed_url_expires_in = int(raw_expires) if raw_expires else 3600
    except ValueError:
        signed_url_expires_in = 3600

    storage_bucket = os.getenv("STORAGE_BUCKET", "statements-files").strip() or "statements-files"
    cors_origins = ",".join(parse_cors_origins(os.getenv("CORS_ORIGINS", DEFAULT_CORS_ORIGINS)))

    return Settings(
        supabase_url=os.getenv("SUPABASE_URL", "").strip(),
        supabase_anon_key=os.getenv("SUPABASE_ANON_KEY", "").strip(),
        supabase_service_role_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip(),
        supabase_jwt_secret=os.getenv("SUPABASE_JWT_SECRET", "").strip(),
        storage_bucket=storage_bucket,
        cors_origins=cors_origins,
        signed_url_expires_in=signed_url_expires_in,
    )
