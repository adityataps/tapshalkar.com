"""Owner-only local OAuth setup. Run from backend/: uv run python -m app.tools.connect."""

import argparse
import asyncio
import base64
import hashlib
import getpass
import json
import logging
import os
import re
import secrets
import sys
import tempfile
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from app.config import Settings
from app.tools.oauth import TRAKT_AUTH_ORIGIN, RefreshTokenStore


class ReconnectConfigurationError(ValueError):
    """Safe setup guidance that contains setting names, never credential values."""


def callback_code(
    path: str, expected_state: str, expected_path: str = "/callback"
) -> str:
    parsed = urlsplit(path)
    query = parse_qs(parsed.query)
    if (
        parsed.path == expected_path
        and query.get("state") == [expected_state]
        and "error" in query
    ):
        raise ReconnectConfigurationError(
            "Authorization was denied or the provider rejected the request. Check app settings and retry."
        )
    if (
        parsed.path != expected_path
        or query.get("state") != [expected_state]
        or len(query.get("code", [])) != 1
        or "error" in query
    ):
        raise ValueError(
            "Authorization callback was denied or did not match this request"
        )
    return query["code"][0]


def redirect_code(url: str, expected_uri: str, state: str) -> str:
    actual, expected = urlsplit(url), urlsplit(expected_uri)
    if (actual.scheme, actual.netloc, actual.path or "/") != (
        expected.scheme,
        expected.netloc,
        expected.path or "/",
    ):
        raise ReconnectConfigurationError(
            "The pasted URL does not match the registered redirect URI."
        )
    return callback_code(
        (actual.path or "/") + "?" + actual.query, state, expected.path or "/"
    )


def pkce_request(endpoint: str, client_id: str, redirect: str, scope: str, **extra):
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    url = (
        endpoint
        + "?"
        + urlencode(
            {
                "client_id": client_id,
                "response_type": "code",
                "redirect_uri": redirect,
                "state": state,
                "code_challenge_method": "S256",
                "code_challenge": challenge,
                "scope": scope,
                **extra,
            }
        )
    )
    return url, state, verifier


async def receive_authorization_code(
    url: str, state: str, redirect: str, name: str
) -> str:
    parsed = urlsplit(redirect)
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ReconnectConfigurationError(
            "Use a registered redirect URI without credentials, query, or fragment."
        )
    if parsed.scheme == "https" and parsed.hostname:
        if not sys.stdin.isatty():
            raise ReconnectConfigurationError(
                "Run the reconnect command in an interactive terminal to enter the HTTPS callback URL."
            )
        print(f"Approve {name} access in the browser: {url}", flush=True)
        print(
            "After the redirect, copy the full address from the browser and paste it at the hidden prompt.",
            flush=True,
        )
        webbrowser.open(url)
        returned = await asyncio.to_thread(getpass.getpass, "Redirect URL (hidden): ")
        return redirect_code(returned.strip(), redirect, state)
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not parsed.port:
        raise ReconnectConfigurationError(
            "Use the registered HTTPS redirect URI, or an explicitly registered http://127.0.0.1:PORT/callback for local setup."
        )
    results: list[str | Exception] = []

    class Callback(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(5)

        def do_GET(self):
            try:
                code = callback_code(self.path, state, parsed.path or "/")
            except ReconnectConfigurationError as error:
                results.append(error)
                self.send_response(400)
                body = b"Authorization was not completed. Return to the terminal."
            except ValueError:
                self.send_response(400)
                body = b"Authorization callback rejected. Return to the terminal."
            else:
                results.append(code)
                self.send_response(200)
                body = b"Authorization received. Return to the terminal to check the result."
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass  # Callback URLs contain one-time authorization codes.

    with HTTPServer(("127.0.0.1", parsed.port), Callback) as server:
        server.timeout = 1
        print(
            f"Register {redirect} in your {name} app's Redirect URIs if needed.",
            flush=True,
        )
        print(f"Approve {name} access in the browser: {url}", flush=True)
        webbrowser.open(url)
        deadline = time.monotonic() + 300
        while not results and time.monotonic() < deadline:
            await asyncio.to_thread(server.handle_request)
        if not results:
            raise ReconnectConfigurationError(
                "No callback received. Check the registered redirect URI and retry."
            )
    if isinstance(results[0], Exception):
        raise results[0]
    return results[0]


async def authorize_spotify(
    client: httpx.AsyncClient, cfg: Settings, port: int
) -> dict:
    redirect = f"http://127.0.0.1:{port}/callback"
    url, state, verifier = pkce_request(
        "https://accounts.spotify.com/authorize",
        cfg.spotify_client_id,
        redirect,
        "user-read-recently-played user-top-read user-read-currently-playing",
        show_dialog="true",
    )
    code = await receive_authorization_code(url, state, redirect, "Spotify")
    response = await client.post(
        "https://accounts.spotify.com/api/token",
        auth=httpx.BasicAuth(cfg.spotify_client_id, cfg.spotify_client_secret),
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect,
            "code_verifier": verifier,
        },
    )
    response.raise_for_status()
    return response.json()


async def authorize_trakt(
    client: httpx.AsyncClient, cfg: Settings, redirect: str
) -> dict:
    url, state, verifier = pkce_request(
        f"{TRAKT_AUTH_ORIGIN}/oauth/authorize",
        cfg.trakt_client_id,
        redirect,
        "public offline_access",
    )
    code = await receive_authorization_code(url, state, redirect, "Trakt")
    response = await client.post(
        f"{TRAKT_AUTH_ORIGIN}/oauth/token",
        json={
            "grant_type": "authorization_code",
            "code": code,
            "client_id": cfg.trakt_client_id,
            "redirect_uri": redirect,
            "code_verifier": verifier,
        },
    )
    if response.status_code == 401:
        try:
            details = response.json()
        except ValueError:
            details = {}
        if isinstance(details, dict) and details.get("error") == "invalid_client":
            raise ReconnectConfigurationError(
                "Trakt did not recognize TRAKT_CLIENT_ID (HTTP 401, invalid_client). "
                "Check the app at https://developer.trakt.tv/apps and update "
                f"TRAKT_CLIENT_ID in {Path('.env').resolve()}. If it already matches, check app approval."
            )
    response.raise_for_status()
    return response.json()


async def save_refresh_token(
    provider: str, payload: dict, cfg: Settings, env_file: Path, store=None
):
    token = payload.get("refresh_token")
    if not isinstance(token, str) or not token:
        raise ValueError("No replacement refresh token was issued")
    content = env_file.read_text()  # Require the existing configured local environment.
    target = store or RefreshTokenStore(cfg.gcp_project_id)
    await target.write(provider, token)
    if provider == "trakt" and cfg.gcp_project_id:
        await target.write_client_id(provider, cfg.trakt_client_id)
    name = f"{provider.upper()}_REFRESH_TOKEN"
    pattern = rf"(?m)^\s*{name}\s*=.*$"
    line = f"{name}={json.dumps(token)}"
    updated = (
        re.sub(pattern, lambda _: line, content)
        if re.search(pattern, content)
        else content.rstrip() + "\n" + line + "\n"
    )
    descriptor, temporary = tempfile.mkstemp(dir=env_file.parent, prefix=".oauth-")
    try:
        with os.fdopen(descriptor, "w") as output:
            output.write(updated)
        os.replace(temporary, env_file)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


async def main():
    parser = argparse.ArgumentParser(
        description="Reconnect the website owner's media account without printing tokens."
    )
    parser.add_argument("provider", choices=("spotify", "trakt"))
    parser.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Spotify loopback callback port (default: 8765)",
    )
    parser.add_argument(
        "--redirect-uri",
        help="Exact registered Trakt redirect URI (overrides TRAKT_REDIRECT_URI)",
    )
    args = parser.parse_args()
    cfg = Settings()
    missing = [
        f"{args.provider}_{field}".upper()
        for field in (
            ("client_id", "client_secret")
            if args.provider == "spotify"
            else ("client_id",)
        )
        if not getattr(cfg, f"{args.provider}_{field}")
    ]
    if missing:
        raise ReconnectConfigurationError(
            f"Missing {', '.join(missing)} in {Path('.env').resolve()}. "
            "Restore these settings from Secret Manager before reconnecting."
        )
    logging.getLogger("httpx").setLevel(logging.WARNING)

    async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
        payload = (
            await authorize_spotify(client, cfg, args.port)
            if args.provider == "spotify"
            else await authorize_trakt(
                client,
                cfg,
                args.redirect_uri
                or cfg.trakt_redirect_uri
                or f"http://127.0.0.1:{args.port}/callback",
            )
        )
    await save_refresh_token(args.provider, payload, cfg, Path(".env"))
    target = "Secret Manager and local .env" if cfg.gcp_project_id else "local .env"
    print(
        f"Saved {args.provider.title()} refresh token to {target}. Restart the local backend."
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        raise SystemExit("Authorization cancelled.") from None
    except ReconnectConfigurationError as error:
        raise SystemExit(str(error)) from None
    except Exception as error:
        # Exception messages from HTTP clients can contain URLs/callback data.
        raise SystemExit(
            f"Reconnection failed ({type(error).__name__}). Check app settings and try again."
        ) from None
