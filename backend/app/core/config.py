"""Application settings, read from environment variables (see /.env.example)."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR.parent / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "SAMANVAYA"
    environment: str = "development"
    # SQLite by default so the platform runs with zero setup; set a postgresql+psycopg:// URL for Postgres.
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'samanvaya.db').as_posix()}"

    jwt_secret: str = "change-me-in-production-please-use-a-long-random-string"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60 * 12

    # Demo login (one-click role switching for judges). Disable in production.
    demo_mode: bool = True

    # Gemini — server side only. When the key is empty the deterministic demo provider is used.
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    # Tried in order when the primary model is overloaded (5xx/429) or retired (404).
    gemini_fallback_models: str = "gemini-3.5-flash,gemini-3.5-flash-lite,gemini-3.1-flash-lite"
    gemini_timeout_seconds: int = 15
    # Real-time voice (Gemini Live API, native audio). Needs api_version v1beta.
    gemini_live_model: str = "gemini-3.8-live"
    gemini_live_fallback_model: str = "gemini-3.1-flash-live-preview"
    gemini_live_voice: str = "Kore"
    ai_provider: str = "auto"  # auto | gemini | demo
    # Gemini through Vertex AI (Google Cloud): no API key; the server's service account signs in.
    # Billed to the Google Cloud project, so cloud credits apply. Set GEMINI_VERTEX=true on Cloud Run.
    gemini_vertex: bool = False
    google_cloud_project: str = ""
    google_cloud_location: str = "global"  # text models
    gemini_live_location: str = "asia-south1"  # Live API needs a regional endpoint (Mumbai, close to callers)
    gemini_live_fallback_location: str = "us-central1"

    upload_dir: Path = BACKEND_DIR / "uploads"
    # Built frontend (vite dist). When set, the API also serves the web app: one service, one URL (Cloud Run).
    web_dir: Path | None = None
    max_upload_mb: int = 8

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    rate_limit_per_minute: int = 120
    assistant_rate_limit_per_minute: int = 20

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def gemini_enabled(self) -> bool:
        return bool(self.gemini_api_key.strip()) or (self.gemini_vertex and bool(self.google_cloud_project))

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()
