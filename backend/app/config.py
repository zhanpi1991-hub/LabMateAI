from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ANTHROPIC_MODEL = "claude-opus-5-5"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    llm_provider: str = "auto"
    ai_provider: str = ""  # AI_PROVIDER; same meaning as LLM_PROVIDER
    anthropic_api_key: str = ""
    anthropic_model: str = DEFAULT_ANTHROPIC_MODEL
    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = ""
    llm_timeout_seconds: float = Field(default=90.0, gt=0, le=600)
    llm_max_output_tokens: int = Field(default=16000, ge=500, le=64000)
    llm_max_retries: int = Field(default=1, ge=0, le=3)  # Anthropic SDK retries (429, 5xx, connection errors)
    ai_requests_per_minute: int = 20

    data_dir: Path = BACKEND_DIR / "data"
    database_url: str = ""
    max_upload_mb: float = 5.0
    max_rows: int = 50_000
    max_columns: int = 100
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173"
    # Host headers this API answers to. Blocks DNS-rebinding attacks on a local, unauthenticated server.
    allowed_hosts: str = "localhost,127.0.0.1,::1"

    @field_validator("anthropic_model")
    @classmethod
    def _default_model(cls, value: str) -> str:
        # "ANTHROPIC_MODEL=" in an env file means "use the default", not "use no model"
        return value.strip() or DEFAULT_ANTHROPIC_MODEL

    @property
    def provider_choice(self) -> str:
        """AI_PROVIDER or LLM_PROVIDER. "none" in either wins, so offline can never be overridden by accident."""
        first, second = self.ai_provider.strip().lower(), self.llm_provider.strip().lower()
        if "none" in (first, second):
            return "none"
        return first or second or "auto"

    @property
    def resolved_database_url(self) -> str:
        return self.database_url or f"sqlite:///{(self.data_dir / 'labmate.db').as_posix()}"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def max_upload_bytes(self) -> int:
        return int(self.max_upload_mb * 1024 * 1024)

    @property
    def allowed_host_list(self) -> list[str]:
        return [h.strip().lower() for h in self.allowed_hosts.split(",") if h.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]
