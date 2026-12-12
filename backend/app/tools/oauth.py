"""Refresh access tokens, persisting rotated refresh credentials on Cloud Run."""

import asyncio
import base64
import time

import httpx

from app.config import Settings

TRAKT_AUTH_ORIGIN = "https://auth.trakt.tv"


class RefreshTokenStore:
    def __init__(self, project_id: str):
        self.project_id = project_id
        self.local: dict[str, str] = {}

    async def read(self, provider: str, fallback: str) -> str:
        if not self.project_id:
            return self.local.get(provider, fallback)
        from google.cloud import secretmanager

        name = f"projects/{self.project_id}/secrets/{provider}-refresh-token/versions/latest"

        def fetch():
            with secretmanager.SecretManagerServiceClient() as client:
                return client.access_secret_version(
                    request={"name": name}
                ).payload.data.decode()

        return await asyncio.to_thread(fetch)

    async def _write_secret(self, secret_id: str, value: str) -> None:
        if self.project_id:
            from google.cloud import secretmanager

            parent = f"projects/{self.project_id}/secrets/{secret_id}"

            def save():
                with secretmanager.SecretManagerServiceClient() as client:
                    client.add_secret_version(
                        request={"parent": parent, "payload": {"data": value.encode()}}
                    )

            await asyncio.to_thread(save)

    async def write(self, provider: str, value: str) -> None:
        await self._write_secret(f"{provider}-refresh-token", value)
        self.local[provider] = value

    async def write_client_id(self, provider: str, value: str) -> None:
        # Used only by the owner reconnect command; runtime IAM remains unchanged.
        await self._write_secret(f"{provider}-client-id", value)


class TokenManager:
    def __init__(self, client: httpx.AsyncClient, settings: Settings, store=None):
        self.client, self.settings = client, settings
        self.store = store or RefreshTokenStore(settings.gcp_project_id)
        self.tokens: dict[str, tuple[str, float]] = {}
        self.locks = {name: asyncio.Lock() for name in ("spotify", "trakt")}

    async def access(self, provider: str) -> str:
        async with self.locks[provider]:
            cached = self.tokens.get(provider)
            if cached and cached[1] > time.monotonic():
                return cached[0]
            cfg = self.settings
            initial = getattr(cfg, f"{provider}_refresh_token")
            for attempt in range(3):
                refresh = await self.store.read(provider, initial)
                client_id = getattr(cfg, f"{provider}_client_id")
                if not all((refresh, client_id)) or (
                    provider == "spotify" and not cfg.spotify_client_secret
                ):
                    raise ValueError(f"{provider.title()} is not connected")
                if provider == "spotify":
                    credentials = base64.b64encode(
                        f"{client_id}:{cfg.spotify_client_secret}".encode()
                    ).decode()
                    response = await self.client.post(
                        "https://accounts.spotify.com/api/token",
                        headers={"Authorization": f"Basic {credentials}"},
                        data={"grant_type": "refresh_token", "refresh_token": refresh},
                    )
                else:
                    response = await self.client.post(
                        f"{TRAKT_AUTH_ORIGIN}/oauth/token",
                        json={
                            "grant_type": "refresh_token",
                            "refresh_token": refresh,
                            "client_id": client_id,
                        },
                    )
                if (
                    response.status_code == 400
                    and attempt < 2
                    and self.settings.gcp_project_id
                ):
                    # Another instance may have just rotated the token. Re-read the
                    # latest Secret Manager version before a bounded retry.
                    await asyncio.sleep(0.3 * (attempt + 1))
                    continue
                response.raise_for_status()
                data = response.json()
                replacement = data.get("refresh_token")
                if replacement and replacement != refresh:
                    await self.store.write(provider, replacement)
                self.tokens[provider] = (
                    data["access_token"],
                    time.monotonic() + max(0, data.get("expires_in", 3600) - 60),
                )
                return data["access_token"]
            raise ValueError(f"Reconnect {provider.title()}")
