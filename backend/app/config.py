from pydantic import Field, field_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    allowed_origin_pattern: str = r"https://(?:[a-z0-9-]+\.)?tapshalkar\.com"
    resend_api_key: str = ""
    llm_provider: str = ""
    llm_model: str = ""
    llm_base_url: str = ""
    llm_max_tokens: int = Field(default=1600, ge=128, le=8192)
    llm_timeout_seconds: float = Field(default=45, ge=1, le=90)
    max_tool_rounds: int = Field(default=8, ge=1, le=12)
    max_tool_calls: int = Field(default=24, ge=1, le=32)
    tool_timeout_seconds: float = Field(default=25, ge=1, le=60)
    tool_concurrency: int = Field(default=4, ge=1, le=8)
    run_timeout_seconds: float = Field(default=90, ge=5, le=110)
    run_output_tokens: int = Field(default=4000, ge=128, le=32000)
    final_response_tokens: int = Field(default=1000, ge=0, le=8192)
    model_input_token_limit: int = Field(default=64000, ge=1024, le=200000)
    fallback_provider: str = ""
    fallback_model: str = ""
    fallback_base_url: str = ""
    llm_input_usd_per_million: float | None = Field(default=None, gt=0)
    llm_output_usd_per_million: float | None = Field(default=None, gt=0)
    fallback_input_usd_per_million: float | None = Field(default=None, gt=0)
    fallback_output_usd_per_million: float | None = Field(default=None, gt=0)
    gateway_required: bool = False
    gateway_url: str = ""
    gateway_shared_secret: str = ""
    chat_requests_per_minute: int = Field(default=30, ge=1)
    browser_requests_per_hour: int = Field(default=30, ge=1)
    browser_concurrency: int = Field(default=1, ge=1)
    chat_global_concurrency: int = Field(default=4, ge=1)
    contact_requests_per_hour: int = Field(default=3, ge=1)
    budget_daily_usd: float = Field(default=0, ge=0)
    budget_monthly_usd: float = Field(default=0, ge=0)
    circuit_failure_threshold: int = Field(default=3, ge=1)
    circuit_cooldown_seconds: int = Field(default=60, ge=1)
    circuit_max_cooldown_seconds: int = Field(default=300, ge=1)
    billing_cooldown_seconds: int = Field(default=900, ge=1)
    provider_retries: int = Field(default=1, ge=0, le=3)
    retry_base_seconds: float = Field(default=0.5, ge=0, le=5)
    recent_stale_seconds: int = Field(default=86400, ge=0)
    content_stale_seconds: int = Field(default=604800, ge=0)
    owner_alert_email: str = ""
    alert_from_email: str = "site@tapshalkar.com"
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    google_api_key: str = ""
    firecrawl_api_key: str = ""
    github_token: str = ""
    github_username: str = "adityataps"
    resume_repo: str = "adityataps/resume"
    resume_url: str = "https://adityataps.github.io/resume/resume.pdf"
    website_repo: str = "adityataps/tapshalkar.com"
    content_cache_seconds: int = 300
    spotify_client_id: str = ""
    spotify_client_secret: str = ""
    spotify_refresh_token: str = ""
    trakt_client_id: str = ""
    trakt_username: str = Field(default="", pattern=r"^[a-zA-Z0-9_-]{0,80}$")
    trakt_redirect_uri: str = ""
    trakt_refresh_token: str = ""
    steam_api_key: str = ""
    steam_user_id: str = ""
    gcp_project_id: str = ""
    model_armor_template: str = (
        ""  # full resource name, e.g. projects/p/locations/r/templates/t
    )

    @field_validator(
        "llm_input_usd_per_million",
        "llm_output_usd_per_million",
        "fallback_input_usd_per_million",
        "fallback_output_usd_per_million",
        mode="before",
    )
    @classmethod
    def optional_price(cls, value):
        return None if value == "" else value

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()
