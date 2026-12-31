from pydantic_settings import BaseSettings
from pydantic import model_validator
from typing import List

DEV_SECRET_KEY = "dev-secret-key-change-in-production"


class Settings(BaseSettings):
    DATABASE_URL: str = "postgresql+asyncpg://postgres:password@localhost:5432/interviewlens"
    SECRET_KEY: str = DEV_SECRET_KEY
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480

    JUDGE0_URL: str = "https://ce.judge0.com"

    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"

    ENV: str = "development"

    # Public base URL of the deployment. Render sets RENDER_EXTERNAL_URL
    # automatically; FRONTEND_URL and OAUTH_REDIRECT_URI default from it.
    RENDER_EXTERNAL_URL: str = ""

    # OAuth Configuration
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GITHUB_CLIENT_ID: str = ""
    GITHUB_CLIENT_SECRET: str = ""
    OAUTH_REDIRECT_URI: str = "http://localhost:5173/auth/callback"
    FRONTEND_URL: str = "http://localhost:5173"

    # Email (candidate invites). Leave SMTP_HOST empty to write emails to
    # EMAIL_OUTBOX_DIR instead of sending them — handy for local development.
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_USE_TLS: bool = True          # STARTTLS on 587; set False and use port 465 for implicit SSL
    EMAIL_FROM: str = "InterviewLens <no-reply@interviewlens.local>"
    EMAIL_OUTBOX_DIR: str = "outbox"

    # Photos behind flags and identity photos are deleted after this many days
    EVIDENCE_DAYS: int = 30

    # TURN server (optional): relays live video and audio when a strict network blocks a
    # direct connection. Use TURN_SECRET with coturn's use-auth-secret, or the fixed
    # username and credential a hosted provider gives you.
    TURN_URLS: str = ""          # comma-separated, e.g. turns:turn.example.com:443?transport=tcp
    TURN_SECRET: str = ""
    TURN_USERNAME: str = ""
    TURN_CREDENTIAL: str = ""

    # Claude API (optional). Without a key, AI answers are unavailable and follow-up
    # questions come from built-in templates.
    ANTHROPIC_API_KEY: str = ""
    AI_MODEL: str = "claude-opus-5-6"

    # Directory holding the built frontend (served by FastAPI in production)
    STATIC_DIR: str = "static"

    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    RAZORPAY_WEBHOOK_SECRET: str = ""

    @model_validator(mode="after")
    def _derive(self):
        # Hosting providers hand out postgres:// / postgresql:// URLs; SQLAlchemy's
        # async engine needs the asyncpg driver spelled out
        for prefix in ("postgres://", "postgresql://"):
            if self.DATABASE_URL.startswith(prefix):
                self.DATABASE_URL = "postgresql+asyncpg://" + self.DATABASE_URL[len(prefix):]

        public = self.RENDER_EXTERNAL_URL.rstrip("/")
        if public:
            if "FRONTEND_URL" not in self.model_fields_set:
                self.FRONTEND_URL = public
            if "OAUTH_REDIRECT_URI" not in self.model_fields_set:
                self.OAUTH_REDIRECT_URI = f"{public}/api/auth/oauth/callback"

        if self.ENV == "production" and self.SECRET_KEY == DEV_SECRET_KEY:
            raise ValueError("SECRET_KEY must be set in production")
        if self.ENV == "production" and not all([
            self.RAZORPAY_KEY_ID,
            self.RAZORPAY_KEY_SECRET,
            self.RAZORPAY_WEBHOOK_SECRET,
        ]):
            raise ValueError("RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET, and RAZORPAY_WEBHOOK_SECRET must be set in production")
        # Guard against the alembic.ini localhost placeholder leaking into production.
        # Render always sets DATABASE_URL via the fromDatabase binding in render.yaml.
        if self.ENV == "production":
            url_lower = self.DATABASE_URL.lower()
            if "localhost" in url_lower or "127.0.0.1" in url_lower or "@::1" in url_lower:
                raise ValueError(
                    "DATABASE_URL resolves to localhost in production. "
                    "Ensure the DATABASE_URL environment variable is set in Render "
                    "and is not falling back to the alembic.ini placeholder."
                )
        return self

    @property
    def cors_origins_list(self) -> List[str]:
        origins = [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]
        if self.FRONTEND_URL not in origins:
            origins.append(self.FRONTEND_URL)
        return origins

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
