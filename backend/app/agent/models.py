from langchain.chat_models import init_chat_model

from app.config import Settings


class ModelConfigurationError(ValueError):
    pass


def bind_for_phase(model, tool_definitions, provider: str, *, final: bool = False):
    if not final:
        return model.bind_tools(tool_definitions)
    # Anthropic treats the string "none" as the name of a forced tool.
    choice = {"type": "none"} if provider == "anthropic" else "none"
    return model.bind_tools(tool_definitions, tool_choice=choice)


def create_model(settings: Settings):
    provider = {"google": "google_genai", "gemini": "google_genai"}.get(
        settings.llm_provider, settings.llm_provider
    )
    keys = {
        "anthropic": settings.anthropic_api_key,
        "openai": settings.openai_api_key,
        "google_genai": settings.google_api_key,
    }
    if not provider or not settings.llm_model:
        raise ModelConfigurationError(
            "Chat needs LLM_PROVIDER and LLM_MODEL configured on the backend."
        )
    if provider not in keys:
        raise ModelConfigurationError(
            "Supported model providers: anthropic, openai, google_genai."
        )
    if not keys[provider] and not (provider == "openai" and settings.llm_base_url):
        raise ModelConfigurationError(
            "The selected model provider needs its API credential configured."
        )
    options = {
        "model": settings.llm_model,
        "model_provider": provider,
        "api_key": keys[provider] or "local",
        "max_tokens": settings.llm_max_tokens,
        "timeout": settings.llm_timeout_seconds,
        "max_retries": 0,
    }
    if settings.llm_base_url:
        if provider == "google_genai":
            raise ModelConfigurationError(
                "LLM_BASE_URL is supported for OpenAI-compatible and Anthropic endpoints."
            )
        options["base_url"] = settings.llm_base_url
    return init_chat_model(**options)
