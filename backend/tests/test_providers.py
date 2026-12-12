import httpx
import pytest

from app.config import Settings


@pytest.mark.asyncio
async def test_trakt_refresh_uses_the_current_authentication_host():
    from app.tools.oauth import TokenManager

    def respond(request):
        import json

        assert request.url.host == "auth.trakt.tv"
        assert request.url.path == "/oauth/token"
        assert json.loads(request.content) == {
            "grant_type": "refresh_token",
            "refresh_token": "refresh",
            "client_id": "id",
        }
        return httpx.Response(200, json={"access_token": "access", "expires_in": 3600})

    cfg = Settings(
        _env_file=None,
        trakt_client_id="id",
        trakt_refresh_token="refresh",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        assert await TokenManager(client, cfg).access("trakt") == "access"


@pytest.mark.asyncio
async def test_trakt_tool_is_available_with_public_client_and_refresh_token():
    from app.tools.cache import AsyncTTLCache
    from app.tools.registry import create_registry

    async with httpx.AsyncClient() as client:
        registry = create_registry(
            Settings(
                _env_file=None, trakt_client_id="id", trakt_refresh_token="refresh"
            ),
            client,
            AsyncTTLCache(),
        )
        assert registry.tools["get_watching"].available


@pytest.mark.asyncio
async def test_trakt_public_history_uses_the_named_profile_without_oauth():
    from app.tools.cache import AsyncTTLCache
    from app.tools.providers import Providers

    class NoOAuth:
        async def access(self, provider):
            pytest.fail("Public reads must not request an account access token")

    requests = []

    def respond(request):
        requests.append(request.url.path)
        assert "authorization" not in request.headers
        assert request.headers["trakt-api-key"] == "client-id"
        if request.url.path == "/users/example-owner":
            return httpx.Response(
                200, json={"username": "example-owner", "private": False}
            )
        assert request.url.path == "/users/example-owner/history"
        return httpx.Response(
            200,
            json=[
                {
                    "movie": {
                        "title": "Example movie",
                        "year": 2026,
                        "ids": {"slug": "example-movie"},
                    },
                    "watched_at": "2026-12-12T00:00:00Z",
                }
            ],
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        providers = Providers(
            client,
            Settings(
                _env_file=None,
                trakt_client_id="client-id",
                trakt_username="example-owner",
            ),
            AsyncTTLCache(),
            NoOAuth(),
        )
        result = await providers.watching("history")
    assert result["data"][0]["title"] == "Example movie"
    assert result["access"] == "public"
    assert requests == ["/users/example-owner", "/users/example-owner/history"]


@pytest.mark.asyncio
@pytest.mark.parametrize("profile", [{"private": True}, {}])
async def test_trakt_public_mode_requires_an_explicitly_public_profile(profile):
    from app.tools.cache import AsyncTTLCache
    from app.tools.providers import Providers

    def respond(request):
        assert request.url.path == "/users/example-owner"
        return httpx.Response(200, json=profile)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        providers = Providers(
            client,
            Settings(
                _env_file=None, trakt_client_id="id", trakt_username="example-owner"
            ),
            AsyncTTLCache(),
        )
        with pytest.raises(ValueError, match="public"):
            await providers.watching("history")


@pytest.mark.asyncio
async def test_trakt_tool_is_available_with_a_public_profile_without_refresh_token():
    from app.tools.cache import AsyncTTLCache
    from app.tools.registry import create_registry

    async with httpx.AsyncClient() as client:
        registry = create_registry(
            Settings(
                _env_file=None, trakt_client_id="id", trakt_username="example-owner"
            ),
            client,
            AsyncTTLCache(),
        )
        assert registry.tools["get_watching"].available


@pytest.mark.asyncio
async def test_refresh_token_replacement_is_saved_before_another_token_refresh():
    from app.tools.oauth import TokenManager

    class Store:
        token = "old"

        async def read(self, provider, fallback):
            return self.token

        async def write(self, provider, token):
            self.token = token

    store = Store()

    def respond(request):
        return httpx.Response(
            200,
            json={
                "access_token": "access",
                "expires_in": 3600,
                "refresh_token": "replacement",
            },
        )

    cfg = Settings(
        _env_file=None,
        spotify_client_id="id",
        spotify_client_secret="secret",
        spotify_refresh_token="old",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        tokens = TokenManager(client, cfg, store)
        assert await tokens.access("spotify") == "access"
    assert store.token == "replacement"


@pytest.mark.asyncio
async def test_search_is_scoped_to_aditya_and_does_not_scrape_every_result():
    from app.tools.cache import AsyncTTLCache
    from app.tools.providers import Providers

    def respond(request):
        import json

        payload = json.loads(request.content)
        assert '"Aditya Tapshalkar"' in payload["query"]
        assert "scrapeOptions" not in payload
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "web": [
                        {
                            "title": "A talk",
                            "url": "https://example.com/talk",
                            "description": "Aditya speaks",
                        }
                    ]
                },
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        providers = Providers(
            client, Settings(_env_file=None, firecrawl_api_key="key"), AsyncTTLCache()
        )
        result = await providers.web_search("talks")
    assert result["data"][0]["url"] == "https://example.com/talk"
    assert "key" not in str(result)


@pytest.mark.asyncio
async def test_scrape_rejects_internal_or_credential_bearing_urls():
    from app.tools.cache import AsyncTTLCache
    from app.tools.providers import Providers

    async with httpx.AsyncClient() as client:
        providers = Providers(client, Settings(_env_file=None), AsyncTTLCache())
        for url in [
            "http://127.0.0.1/",
            "https://user:password@example.com/",
            "http://host.local/",
            "http://169.254.169.254/",
        ]:
            with pytest.raises(ValueError):
                await providers.web_page(url)


@pytest.mark.asyncio
async def test_spotify_nothing_playing_is_a_successful_observation():
    from app.tools.cache import AsyncTTLCache
    from app.tools.providers import Providers

    def respond(request):
        if "api/token" in request.url.path:
            return httpx.Response(
                200, json={"access_token": "access", "expires_in": 3600}
            )
        return httpx.Response(204)

    cfg = Settings(
        _env_file=None,
        spotify_client_id="id",
        spotify_client_secret="secret",
        spotify_refresh_token="refresh",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        result = await Providers(client, cfg, AsyncTTLCache()).listening("current")
    assert result["data"] == {"is_playing": False}
