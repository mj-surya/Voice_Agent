"""Environment-driven configuration. Provider-specific settings stay server-side only."""
from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "dev-insecure-secret-change-me-0123456789abcdef"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Auralink"
    app_env: str = "development"  # development | test | production
    debug: bool = False

    secret_key: str = DEV_SECRET
    encryption_key: str = ""  # Fernet key (urlsafe base64, 32 bytes). Required in production.
    access_token_minutes: int = 15
    refresh_token_days: int = 14
    email_token_hours: int = 24
    password_reset_minutes: int = 30

    database_url: str = "sqlite:///./auralink.db"
    redis_url: str = ""  # empty => in-process fallbacks (rate limiting, eager tasks)

    frontend_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    public_app_url: str = "http://localhost:5173"
    public_api_url: str = "http://localhost:8000"

    demo_mode: bool = True
    admin_bootstrap_token: str = ""  # enables POST /auth/bootstrap-admin when no super admin exists

    # Email: "console" logs mail to stdout (dev); "smtp" sends via SMTP.
    email_backend: str = "console"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = True
    email_from: str = "Auralink <no-reply@auralink.local>"

    # Internal provider configuration (never sent to clients).
    voice_ai_api_key: str = Field(default="", validation_alias="ELEVENLABS_API_KEY")
    voice_ai_base_url: str = Field(default="https://api.elevenlabs.io", validation_alias="ELEVENLABS_BASE_URL")
    voice_ai_webhook_secret: str = Field(default="", validation_alias="ELEVENLABS_WEBHOOK_SECRET")
    exotel_account_sid: str = ""
    exotel_api_key: str = ""
    exotel_api_token: str = ""
    exotel_region: str = Field(default="in", pattern="^(in|sg)$")
    exotel_trial_number: str = Field(default="+919513886363", validation_alias="EXOTEL_TRIAL_NUMBER",
                                     pattern=r"^\+[1-9][0-9]{7,14}$")
    exotel_voice_app_id: str = ""  # platform-owned inbound AI call flow
    telephony_webhook_token: str = ""  # shared secret embedded in telephony callback URLs
    payments_key_id: str = Field(default="", validation_alias="RAZORPAY_KEY_ID")
    payments_key_secret: str = Field(default="", validation_alias="RAZORPAY_KEY_SECRET")
    payments_webhook_secret: str = Field(default="", validation_alias="RAZORPAY_WEBHOOK_SECRET")

    upload_max_bytes: int = 20 * 1024 * 1024
    storage_dir: str = "./storage"  # uploaded knowledge files (mount a volume / object storage in production)

    @field_validator("app_env")
    @classmethod
    def _env(cls, v: str) -> str:
        v = v.lower()
        if v not in {"development", "test", "production"}:
            raise ValueError("APP_ENV must be development, test or production")
        return v

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.frontend_origins.split(",") if o.strip()]

    def assert_production_safe(self) -> None:
        if not self.is_production:
            return
        problems = []
        if self.secret_key == DEV_SECRET or len(self.secret_key) < 32:
            problems.append("SECRET_KEY must be a unique value of at least 32 characters")
        if not self.encryption_key:
            problems.append("ENCRYPTION_KEY is required")
        if self.database_url.startswith("sqlite"):
            problems.append("DATABASE_URL must point to PostgreSQL")
        if self.demo_mode:
            problems.append("DEMO_MODE must be false")
        if problems:
            raise RuntimeError("Unsafe production configuration: " + "; ".join(problems))


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
