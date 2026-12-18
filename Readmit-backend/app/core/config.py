
from pathlib import Path
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]
PLACEHOLDER_JWT_SECRETS = {
    "replace-with-a-long-random-secret",
    "dev-insecure-change-me-in-env",
    "changeme",
    "secret",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "ReadmitAI"
    app_env: str = "development"
    debug: bool = False
    api_prefix: str = "/api"
    host: str = "0.0.0.0"
    port: int = 8000

    cors_origins: str = "http://localhost:3000"

    weekly_call_limit: int = 50
    data_dir: Path = ROOT_DIR / "app" / "data"
    model_dir: Path = ROOT_DIR / "models"

    mongodb_uri: str
    mongodb_database: str = "readmit_ai"
    log_level: str = "INFO"

    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    auth_cookie_name: str = "readmit_access_token"
    csrf_cookie_name: str = "readmit_csrf_token"
    cookie_samesite: str = "lax"
    login_rate_limit_attempts: int = 5
    login_rate_limit_window_seconds: int = 300
    care_gap_scheduler_enabled: bool = True
    care_gap_scheduler_interval_seconds: int = 300
    care_gap_approaching_days: int = 2

    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""
    razorpay_mode: str = "test"
    razorpay_payment_page_url: str = "https://razorpay.me/@jvasant"
    frontend_base_url: str = "http://localhost:3000"

    calcom_booking_url: str = "https://cal.com/vasant-jevengekarwork-oe5n4x/readmit-ai?overlayCalendar=true"
    calcom_api_key: str = ""
    calcom_webhook_secret: str = ""
    calcom_api_base_url: str = "https://api.cal.com/v2"

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_jwt_secret_key(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped or stripped.lower() in PLACEHOLDER_JWT_SECRETS:
            raise ValueError(
                "JWT_SECRET_KEY must be set to a strong non-placeholder secret."
            )
        if len(stripped) < 32:
            raise ValueError(
                "JWT_SECRET_KEY must be at least 32 characters long."
            )
        return stripped

    @property
    def cookie_secure(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def cors_origin_list(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.cors_origins.split(",")
            if origin.strip()
        ]


settings = Settings()