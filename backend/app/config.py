from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ANTHROPIC_MODEL = "claude-opus-5-5"


# Never taken from the process environment, so a variable already on this computer cannot supply a credential,
# choose a model or redirect requests. They come from backend/.env only (or from code, in tests).
_ENV_FILE_ONLY = (
    "anthropic_api_key", "anthropic_model", "llm_api_key", "llm_model", "llm_base_url",
    "local_qwen_base_url", "local_qwen_model",
)


def _environment_may_set(name: str, value) -> bool:
    """The process environment may turn live AI off, never on."""
    text = str(value).strip().lower()
    if name in ("labmate_live_ai", "local_qwen_enabled"):
        return text in ("false", "0", "no", "off")
    if name in ("llm_provider", "ai_provider"):
        return text == "none"
    return name not in _ENV_FILE_ONLY


class Settings(BaseSettings):
    # input values are hidden in validation errors, so a mistyped setting cannot print a secret
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore", hide_input_in_errors=True)

    # LABMATE_LIVE_AI: the explicit opt-in. Without it the app is offline, even if a key is present.
    labmate_live_ai: bool = False
    llm_provider: str = "auto"
    ai_provider: str = ""  # AI_PROVIDER; same meaning as LLM_PROVIDER
    anthropic_api_key: SecretStr = SecretStr("")
    anthropic_model: str = DEFAULT_ANTHROPIC_MODEL
    llm_api_key: SecretStr = SecretStr("")
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = ""
    llm_timeout_seconds: float = Field(default=90.0, gt=0, le=600)
    llm_max_output_tokens: int = Field(default=16000, ge=500, le=64000)
    ai_requests_per_minute: int = 20

    # A model on this computer (llama-server). Separate from every cloud setting above; loopback only.
    # Nothing is sent to it unless the user selects Local Qwen in Settings and presses a button.
    local_qwen_enabled: bool = True
    local_qwen_base_url: str = "http://127.0.0.1:8080"
    local_qwen_model: str = "Qwen3-0.6B"
    local_qwen_timeout_seconds: float = Field(default=120.0, gt=0, le=600)

    data_dir: Path = BACKEND_DIR / "data"
    database_url: str = ""
    max_upload_mb: float = 5.0
    max_rows: int = 50_000
    max_columns: int = 100
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173"
    # Host headers this API answers to. Blocks DNS-rebinding attacks on a local, unauthenticated server.
    allowed_hosts: str = "localhost,127.0.0.1,::1"

    @classmethod
    def settings_customise_sources(
        cls, settings_cls, init_settings, env_settings, dotenv_settings, file_secret_settings,
    ):
        def from_environment() -> dict:
            return {name: value for name, value in env_settings().items() if _environment_may_set(name, value)}

        return init_settings, from_environment, dotenv_settings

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
