import asyncio
import json
import os
import stat
import subprocess
import sys
import base64
import hashlib
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app.config import Settings


@pytest.mark.parametrize("provider", ["spotify", "trakt"])
def test_cli_names_missing_configuration_without_exposing_credentials(
    tmp_path, provider
):
    (tmp_path / ".env").write_text('FIRECRAWL_API_KEY="private-firecrawl-key"\n')
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("SPOTIFY_", "TRAKT_"))
    }
    environment["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    result = subprocess.run(
        [sys.executable, "-m", "app.tools.connect", provider],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode != 0
    assert f"{provider.upper()}_CLIENT_ID" in result.stderr
    if provider == "spotify":
        assert "SPOTIFY_CLIENT_SECRET" in result.stderr
    else:
        assert "TRAKT_CLIENT_SECRET" not in result.stderr
    assert str(tmp_path / ".env") in result.stderr
    assert "private-firecrawl-key" not in result.stderr + result.stdout


def test_spotify_callback_requires_the_expected_path_state_and_single_code():
    from app.tools.connect import callback_code

    assert callback_code("/callback?state=expected&code=one", "expected") == "one"
    for path in [
        "/callback?state=wrong&code=one",
        "/callback?state=expected&code=a&code=b",
        "/wrong?state=expected&code=one",
        "/callback?state=expected&error=access_denied",
    ]:
        with pytest.raises(ValueError):
            callback_code(path, "expected")


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["spotify", "trakt"])
async def test_authorization_uses_s256_and_binds_the_code_to_the_original_verifier(
    monkeypatch, provider
):
    from app.tools import connect

    authorization = {}
    redirect = "http://127.0.0.1:8765/callback"

    async def receive(url, state, redirect_uri, name):
        authorization.update(parse_qs(urlsplit(url).query))
        assert authorization["state"] == [state]
        assert authorization["code_challenge_method"] == ["S256"]
        assert authorization["redirect_uri"] == [redirect_uri]
        assert name.lower() == provider
        return "one-time-code"

    monkeypatch.setattr(connect, "receive_authorization_code", receive, raising=False)
    monkeypatch.setattr(
        connect.webbrowser,
        "open",
        lambda *_: pytest.fail("The test must use the callback stub"),
    )

    def respond(request):
        assert request.url.path.endswith("/token")
        payload = (
            json.loads(request.content)
            if provider == "trakt"
            else {
                key: values[0]
                for key, values in parse_qs(request.content.decode()).items()
            }
        )
        verifier = payload["code_verifier"]
        assert 43 <= len(verifier) <= 128
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .rstrip(b"=")
            .decode()
        )
        assert authorization["code_challenge"] == [challenge]
        assert payload["code"] == "one-time-code"
        assert payload["redirect_uri"] == redirect
        assert "client_secret" not in payload
        if provider == "trakt":
            assert request.url.host == "auth.trakt.tv"
            assert payload["client_id"] == "trakt-id"
            assert "authorization" not in request.headers
            assert authorization["scope"] == ["public offline_access"]
        else:
            assert request.headers["authorization"].startswith("Basic ")
        return httpx.Response(200, json={"refresh_token": "replacement"})

    cfg = Settings(
        _env_file=None,
        spotify_client_id="spotify-id",
        spotify_client_secret="spotify-secret",
        trakt_client_id="trakt-id",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        result = (
            await connect.authorize_spotify(client, cfg, 8765)
            if provider == "spotify"
            else await connect.authorize_trakt(client, cfg, redirect)
        )
    assert result["refresh_token"] == "replacement"


@pytest.mark.asyncio
async def test_trakt_unrecognized_app_has_safe_actionable_guidance(monkeypatch):
    from app.tools import connect

    async def receive(*args):
        return "one-time-code"

    monkeypatch.setattr(connect, "receive_authorization_code", receive)

    def respond(request):
        return httpx.Response(
            401,
            json={
                "error": "invalid_client",
                "error_description": "private-client-value not found",
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(connect.ReconnectConfigurationError) as error:
            await connect.authorize_trakt(
                client,
                Settings(_env_file=None, trakt_client_id="private-client-value"),
                "http://127.0.0.1:8765/callback",
            )
    guidance = str(error.value)
    assert "TRAKT_CLIENT_ID" in guidance
    assert "TRAKT_CLIENT_SECRET" not in guidance
    assert "https://developer.trakt.tv/apps" in guidance
    assert "invalid_client" in guidance
    assert "private-client-value" not in guidance


def test_https_callback_requires_matching_origin_path_state_and_single_code():
    from app.tools.connect import redirect_code

    redirect = "https://aditya.tapshalkar.com/"
    assert (
        redirect_code(redirect + "?state=expected&code=one", redirect, "expected")
        == "one"
    )
    for returned in [
        "https://evil.example/?state=expected&code=one",
        "https://aditya.tapshalkar.com/wrong?state=expected&code=one",
        redirect + "?state=wrong&code=one",
        redirect + "?state=expected&code=one&code=two",
    ]:
        with pytest.raises(ValueError):
            redirect_code(returned, redirect, "expected")


@pytest.mark.asyncio
@pytest.mark.parametrize("denied", [False, True])
async def test_loopback_callback_rejects_wrong_state_and_finishes_real_http_exchange(
    monkeypatch, unused_tcp_port, denied
):
    from app.tools import connect

    redirect = f"http://127.0.0.1:{unused_tcp_port}/callback"
    task = None

    async def browser():
        async with httpx.AsyncClient() as client:
            invalid = await client.get(
                redirect, params={"state": "wrong", "code": "wrong"}
            )
            assert invalid.status_code == 400
            result = await client.get(
                redirect,
                params={
                    "state": "expected",
                    **({"error": "access_denied"} if denied else {"code": "correct"}),
                },
            )
            assert result.status_code == (400 if denied else 200)
            assert result.headers["cache-control"] == "no-store"

    def open_browser(_):
        nonlocal task
        task = asyncio.create_task(browser())

    monkeypatch.setattr(connect.webbrowser, "open", open_browser)
    receive = connect.receive_authorization_code(
        "https://auth.trakt.tv/oauth/authorize", "expected", redirect, "Trakt"
    )
    if denied:
        with pytest.raises(connect.ReconnectConfigurationError):
            await asyncio.wait_for(receive, timeout=3)
    else:
        assert await asyncio.wait_for(receive, timeout=3) == "correct"
    await task


@pytest.mark.asyncio
async def test_reconnection_updates_the_cloud_client_id_for_the_new_public_app(
    tmp_path,
):
    from app.tools.connect import save_refresh_token

    class Store:
        saved = []

        async def write(self, provider, value):
            self.saved.append((provider, "refresh", value))

        async def write_client_id(self, provider, value):
            self.saved.append((provider, "client_id", value))

    path = tmp_path / ".env"
    path.write_text('TRAKT_CLIENT_ID="new-public-client"\nFIRECRAWL_API_KEY="keep"\n')
    store = Store()
    await save_refresh_token(
        "trakt",
        {"refresh_token": "replacement"},
        Settings(
            _env_file=None,
            gcp_project_id="project",
            trakt_client_id="new-public-client",
        ),
        path,
        store,
    )
    assert store.saved == [
        ("trakt", "refresh", "replacement"),
        ("trakt", "client_id", "new-public-client"),
    ]
    assert 'FIRECRAWL_API_KEY="keep"' in path.read_text()
    assert 'TRAKT_REFRESH_TOKEN="replacement"' in path.read_text()


@pytest.mark.asyncio
async def test_reconnection_saves_to_secret_manager_and_private_local_env(tmp_path):
    from app.tools.connect import save_refresh_token

    class Store:
        saved = []

        async def write(self, provider, value):
            self.saved.append((provider, value))

    path = tmp_path / ".env"
    path.write_text('FIRECRAWL_API_KEY="existing"\nSPOTIFY_REFRESH_TOKEN="old"\n')
    store = Store()
    await save_refresh_token(
        "spotify",
        {"refresh_token": "replacement"},
        Settings(_env_file=None),
        path,
        store,
    )
    assert store.saved == [("spotify", "replacement")]
    assert 'FIRECRAWL_API_KEY="existing"' in path.read_text()
    assert 'SPOTIFY_REFRESH_TOKEN="replacement"' in path.read_text()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
