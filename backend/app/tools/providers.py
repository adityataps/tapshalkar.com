import ipaddress
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx

from app.config import Settings
from app.tools.cache import AsyncTTLCache
from app.tools.oauth import TokenManager


def observation(source: str, data, url: str = "") -> dict:
    return {
        "source": source,
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "url": url,
        "data": data,
    }


def public_url(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    if (
        parsed.scheme not in {"http", "https"}
        or not host
        or parsed.username
        or parsed.password
    ):
        raise ValueError("A public HTTP(S) URL is required")
    if (
        "." not in host
        or host.endswith((".local", ".internal", ".localhost"))
        or host == "localhost"
    ):
        raise ValueError("Internal URLs cannot be fetched")
    try:
        if not ipaddress.ip_address(host).is_global:
            raise ValueError("Internal URLs cannot be fetched")
    except ValueError as error:
        if str(error) == "Internal URLs cannot be fetched":
            raise
    return url


class Providers:
    def __init__(
        self,
        client: httpx.AsyncClient,
        settings: Settings,
        cache: AsyncTTLCache,
        tokens=None,
    ):
        self.client, self.settings, self.cache = client, settings, cache
        self.tokens = tokens or TokenManager(client, settings)

    async def json(self, url: str, **kwargs):
        response = await self.client.get(url, **kwargs)
        response.raise_for_status()
        if response.status_code == 204:
            return None
        if len(response.content) > 2_000_000:
            raise ValueError("Provider response exceeded the size limit")
        return response.json()

    async def listening(
        self, view: str = "recent", period: str = "medium_term"
    ) -> dict:
        async def load():
            token = await self.tokens.access("spotify")
            headers = {"Authorization": f"Bearer {token}"}
            paths = {
                "current": "me/player/currently-playing",
                "recent": "me/player/recently-played",
                "top_artists": "me/top/artists",
                "top_tracks": "me/top/tracks",
            }
            payload = await self.json(
                f"https://api.spotify.com/v1/{paths[view]}",
                headers=headers,
                params={}
                if view == "current"
                else {
                    "limit": 10,
                    **({"time_range": period} if view.startswith("top_") else {}),
                },
            )

            def track(item):
                return {
                    "title": item.get("name", ""),
                    "artists": [a["name"] for a in item.get("artists", [])],
                    "url": item.get("external_urls", {}).get("spotify", ""),
                }

            if view == "current":
                data = (
                    {"is_playing": False}
                    if not payload or not payload.get("item")
                    else {
                        **track(payload["item"]),
                        "is_playing": payload.get("is_playing", False),
                    }
                )
            elif view == "recent":
                data = [
                    {**track(i["track"]), "played_at": i["played_at"]}
                    for i in payload.get("items", [])
                ]
            elif view == "top_artists":
                data = [
                    {
                        "name": i["name"],
                        "genres": i.get("genres", []),
                        "url": i.get("external_urls", {}).get("spotify", ""),
                    }
                    for i in payload.get("items", [])
                ]
            else:
                data = [track(i) for i in payload.get("items", [])]
            return observation("Spotify", data, "https://open.spotify.com/")

        return await self.cache.get(
            f"spotify:{view}:{period}",
            load,
            ttl=30 if view == "current" else 180,
            stale_ttl=0 if view == "current" else self.settings.recent_stale_seconds,
        )

    async def watching(self, view: str = "history") -> dict:
        username = self.settings.trakt_username

        async def load():
            headers = {
                "trakt-api-key": self.settings.trakt_client_id,
                "trakt-api-version": "2",
            }
            if username:

                async def profile():
                    return await self.json(
                        f"https://api.trakt.tv/users/{username}", headers=headers
                    )

                details = await self.cache.get(
                    f"trakt:profile:{username}", profile, ttl=300
                )
                if not isinstance(details, dict) or details.get("private") is not False:
                    raise ValueError(
                        "Trakt profile must be explicitly public for reads without OAuth"
                    )
            else:
                token = await self.tokens.access("trakt")
                headers["Authorization"] = f"Bearer {token}"
            endpoint = "watching" if view == "current" else view
            payload = await self.json(
                f"https://api.trakt.tv/users/{username or 'me'}/{endpoint}",
                headers=headers,
                params={"limit": 10},
            )
            records = (
                []
                if payload is None
                else payload
                if isinstance(payload, list)
                else [payload]
            )
            data = []
            for record in records[:10]:
                media_type = "movie" if "movie" in record else "show"
                item = record.get(media_type, {})
                slug = item.get("ids", {}).get("slug")
                data.append(
                    {
                        "title": item.get("title", ""),
                        "year": item.get("year"),
                        "type": media_type,
                        "watched_at": record.get("watched_at"),
                        "url": f"https://trakt.tv/{'movies' if media_type == 'movie' else 'shows'}/{slug}"
                        if slug
                        else "",
                    }
                )
            return {
                **observation(
                    "Trakt",
                    data,
                    f"https://trakt.tv/users/{username}"
                    if username
                    else "https://trakt.tv/",
                ),
                "access": "public" if username else "oauth",
            }

        return await self.cache.get(
            f"trakt:{username or 'me'}:{view}",
            load,
            ttl=60 if view == "current" else 180,
            stale_ttl=0 if view == "current" else self.settings.recent_stale_seconds,
        )

    async def games(self, view: str = "recent") -> dict:
        async def load():
            params = {
                "key": self.settings.steam_api_key,
                "steamid": self.settings.steam_user_id,
                "include_appinfo": "true",
                "format": "json",
            }
            endpoint = "GetRecentlyPlayedGames" if view == "recent" else "GetOwnedGames"
            payload = await self.json(
                f"https://api.steampowered.com/IPlayerService/{endpoint}/v0001/",
                params=params,
            )
            records = payload.get("response", {}).get("games", [])
            if view == "most_played":
                records.sort(key=lambda g: g.get("playtime_forever", 0), reverse=True)
            data = [
                {
                    "name": g["name"],
                    "app_id": g["appid"],
                    "total_hours": round(g.get("playtime_forever", 0) / 60, 1),
                    "recent_hours": round(g.get("playtime_2weeks", 0) / 60, 1),
                    "url": f"https://store.steampowered.com/app/{g['appid']}/",
                }
                for g in records[:10]
            ]
            return observation(
                "Steam",
                data,
                f"https://steamcommunity.com/profiles/{self.settings.steam_user_id}/games/",
            )

        return await self.cache.get(
            f"steam:{view}", load, ttl=300, stale_ttl=self.settings.recent_stale_seconds
        )

    async def projects(self, query: str = "", repo: str = "") -> dict:
        cfg = self.settings
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if cfg.github_token:
            headers["Authorization"] = f"Bearer {cfg.github_token}"

        async def load():
            if repo:
                payload = await self.json(
                    f"https://api.github.com/repos/{cfg.github_username}/{repo}",
                    headers=headers,
                )
                if payload.get("private"):
                    raise ValueError("Only public projects can be retrieved")
                readme = await self.client.get(
                    f"https://api.github.com/repos/{cfg.github_username}/{repo}/readme",
                    headers={**headers, "Accept": "application/vnd.github.raw+json"},
                )
                if readme.status_code not in {200, 404}:
                    readme.raise_for_status()
                return observation(
                    "GitHub",
                    {
                        "name": payload["name"],
                        "description": payload.get("description"),
                        "topics": payload.get("topics", []),
                        "readme": readme.text[:10000]
                        if readme.status_code == 200
                        else "",
                        "updated_at": payload.get("pushed_at"),
                    },
                    payload["html_url"],
                )
            payload = await self.json(
                f"https://api.github.com/users/{cfg.github_username}/repos",
                headers=headers,
                params={"sort": "updated", "per_page": 60, "type": "owner"},
            )
            terms = query.lower().split()
            records = [
                r
                for r in payload
                if not r.get("private")
                and (
                    not terms
                    or any(
                        t
                        in f"{r['name']} {r.get('description')} {r.get('topics', [])}".lower()
                        for t in terms
                    )
                )
            ]
            return observation(
                "GitHub",
                [
                    {
                        "name": r["name"],
                        "description": r.get("description"),
                        "topics": r.get("topics", []),
                        "language": r.get("language"),
                        "updated_at": r.get("pushed_at"),
                        "url": r["html_url"],
                    }
                    for r in records[:12]
                ],
                f"https://github.com/{cfg.github_username}",
            )

        return await self.cache.get(
            f"projects:{query}:{repo}",
            load,
            ttl=180,
            stale_ttl=self.settings.content_stale_seconds,
        )

    async def web_search(self, query: str = "") -> dict:
        async def load():
            response = await self.client.post(
                "https://api.firecrawl.dev/v2/search",
                headers={"Authorization": f"Bearer {self.settings.firecrawl_api_key}"},
                json={
                    "query": f'"Aditya Tapshalkar" {query}',
                    "limit": 5,
                    "sources": ["web"],
                },
            )
            response.raise_for_status()
            payload = response.json()
            if payload.get("success") is False:
                raise ValueError("Web search was unavailable")
            data = payload.get("data", {})
            records = data if isinstance(data, list) else data.get("web", [])
            return observation(
                "Firecrawl",
                [
                    {
                        "title": r.get("title", ""),
                        "url": r.get("url", ""),
                        "description": r.get("description", "")[:1000],
                    }
                    for r in records[:5]
                ],
            )

        return await self.cache.get(f"search:{query}", load, ttl=300)

    async def web_page(self, url: str) -> dict:
        public_url(url)

        async def load():
            response = await self.client.post(
                "https://api.firecrawl.dev/v2/scrape",
                headers={"Authorization": f"Bearer {self.settings.firecrawl_api_key}"},
                json={
                    "url": url,
                    "formats": ["markdown"],
                    "onlyMainContent": True,
                    "timeout": 20000,
                },
            )
            response.raise_for_status()
            payload = response.json()
            if payload.get("success") is False:
                raise ValueError("The page could not be retrieved")
            data = payload.get("data", {})
            return observation(
                "Firecrawl",
                {
                    "title": data.get("metadata", {}).get("title", ""),
                    "content": data.get("markdown", "")[:12000],
                },
                url,
            )

        return await self.cache.get(f"page:{url}", load, ttl=600)
