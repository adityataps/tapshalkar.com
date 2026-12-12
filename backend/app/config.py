from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    allowed_origin_pattern: str = r"https://(?:[a-z0-9-]+\.)?tapshalkar\.com"
    resend_api_key: str = ""
    llm_provider: str = ""
    llm_model: str = ""
    llm_base_url: str = ""
    llm_max_tokens: int = Field(default=1600, ge=128, le=8192)
    llm_timeout_seconds: float = Field(default=45, ge=1, le=90)
    max_tool_rounds: int = Field(default=6, ge=1, le=12)
    max_tool_calls: int = Field(default=16, ge=1, le=32)
    tool_timeout_seconds: float = Field(default=25, ge=1, le=60)
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    google_api_key: str = ""
    firecrawl_api_key: str = ""
    github_token: str = ""
    github_username: str = "adityataps"
    resume_repo: str = "adityataps/resume"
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

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()
