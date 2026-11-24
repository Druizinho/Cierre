"""Application configuration loaded dynamically from environment and .env files."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

import dotenv

_ENV_LOADED = False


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
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    signed_url_expires_in: int = 3600

    @property
    def jwks_url(self) -> str:
        return f"{self.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"


def get_settings() -> Settings:
    """Build Settings from the current environment after ensuring .env is loaded."""
    _ensure_env_loaded()

    raw_expires = os.getenv("SIGNED_URL_EXPIRES_IN", "3600").strip()
    try:
        signed_url_expires_in = int(raw_expires) if raw_expires else 3600
    except ValueError:
        signed_url_expires_in = 3600

    storage_bucket = os.getenv("STORAGE_BUCKET", "statements-files").strip() or "statements-files"
    cors_origins = (
        os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").strip()
        or "http://localhost:5173,http://127.0.0.1:5173"
    )

    return Settings(
        supabase_url=os.getenv("SUPABASE_URL", "").strip(),
        supabase_anon_key=os.getenv("SUPABASE_ANON_KEY", "").strip(),
        supabase_service_role_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip(),
        supabase_jwt_secret=os.getenv("SUPABASE_JWT_SECRET", "").strip(),
        storage_bucket=storage_bucket,
        cors_origins=cors_origins,
        signed_url_expires_in=signed_url_expires_in,
    )
