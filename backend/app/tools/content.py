"""Read authored sources at a pinned Git revision, without an export pipeline."""

import asyncio
import hashlib
import re
from datetime import datetime, timezone
from pathlib import Path

import httpx
import yaml

from app.tools.cache import AsyncTTLCache

CONTENT = Path(__file__).resolve().parents[2] / "content"
MONTHS = {
    name.lower(): i
    for i, name in enumerate(
        [
            "January",
            "February",
            "March",
            "April",
            "May",
            "June",
            "July",
            "August",
            "September",
            "October",
            "November",
            "December",
        ],
        1,
    )
}
DATE = re.compile(r"\b(" + "|".join(MONTHS) + r")\s+(\d{4})\b", re.I)


def parse_markdown(raw: str) -> tuple[dict, str]:
    match = re.match(r"\A---\s*\n(.*?)\n---\s*\n?(.*)\Z", raw, re.S)
    if not match:
        return {}, raw
    data = yaml.safe_load(match[1]) or {}
    if not isinstance(data, dict):
        raise ValueError("Entry front matter must be a mapping")
    return data, match[2].strip()


def date_value(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if re.fullmatch(r"\d{4}(?:-\d{2})?(?:-\d{2})?", text):
        return text
    found = DATE.search(text)
    if found:
        return f"{found[2]}-{MONTHS[found[1].lower()]:02d}"
    if re.fullmatch(r"\d{4}", text):
        return text
    return None


def normalize_entry(
    raw: str, entry_id: str, category: str, owner: str, commit: str, url: str
) -> list[dict]:
    data, body = parse_markdown(raw)
    title = data.get("title", "")
    # The current resume profile combines degrees in one untitled Markdown entry.
    # Preserve its authored claims, splitting only the explicit degree/date bullets.
    if category == "education" and not title:
        organization = next(
            (
                re.sub(r"[*_`\\]", "", line).strip()
                for line in body.splitlines()
                if line.strip() and not line.startswith("-")
            ),
            "",
        )
        entries = []
        for line in body.splitlines():
            found = DATE.search(line)
            if line.startswith("- ") and found:
                degree = re.sub(r"[*_`\\]", "", line[2 : found.start()]).strip()
                synthetic = (
                    "---\n"
                    + yaml.safe_dump(
                        {"title": degree, "subtitle": organization, "dates": found[0]}
                    )
                    + "---\n"
                )
                identity = hashlib.sha256(
                    f"{degree.casefold()}:{found[0].casefold()}".encode()
                ).hexdigest()[:10]
                entries.extend(
                    normalize_entry(
                        synthetic,
                        f"{entry_id}-{identity}",
                        category,
                        owner,
                        commit,
                        url,
                    )
                )
        if entries:
            return entries
    dates = str(data.get("dates", ""))
    parts = re.split(r"\s*(?:–|—|\s-\s|\sto\s)\s*", dates, maxsplit=1)
    start = date_value(data.get("start")) or date_value(parts[0])
    is_current = len(parts) > 1 and parts[1].strip().lower() in {
        "present",
        "current",
        "now",
    }
    end = date_value(data.get("end")) or (
        date_value(parts[1]) if len(parts) > 1 else start
    )
    if len(parts) == 1 and data.get("start") and "end" in data and data["end"] is None:
        is_current = True
    return [
        {
            "id": f"{owner}:{data.get('id', entry_id)}",
            "category": category,
            "title": str(title or entry_id.replace("-", " ")),
            "organization": str(data.get("subtitle", data.get("organization", ""))),
            "dates": dates,
            "start": start,
            "end": None if is_current else end,
            "is_current": is_current,
            "description": body[:8000],
            "tags": [str(t) for t in data.get("tags", [])][:12],
            "url": str(data.get("url") or url),
            "source_commit": commit,
            "source": owner,
        }
    ]


class GitContentLoader:
    def __init__(
        self,
        client: httpx.AsyncClient,
        cache: AsyncTTLCache,
        resume_repo: str = "adityataps/resume",
        website_repo: str = "adityataps/tapshalkar.com",
        token: str = "",
        ttl: int = 300,
        stale_ttl: int = 604800,
    ):
        self.client, self.cache = client, cache
        self.resume_repo, self.website_repo = resume_repo, website_repo
        self.headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if token:
            self.headers["Authorization"] = f"Bearer {token}"
        self.ttl, self.stale_ttl = ttl, stale_ttl

    async def get(
        self, repo: str, path: str, raw: bool = False, **params
    ) -> httpx.Response:
        headers = {
            **self.headers,
            **({"Accept": "application/vnd.github.raw+json"} if raw else {}),
        }
        response = await self.client.get(
            f"https://api.github.com/repos/{repo}/{path}",
            params=params,
            headers=headers,
        )
        response.raise_for_status()
        if len(response.content) > 2_000_000:
            raise ValueError("Content response is too large")
        return response

    async def revision(self, repo: str) -> tuple[str, set[str]]:
        response = await self.get(repo, "commits/main")
        sha = response.json()["sha"]
        tree = (await self.get(repo, f"git/trees/{sha}", recursive="1")).json()
        if tree.get("truncated"):
            raise ValueError("Repository tree is too large")
        return sha, {item["path"] for item in tree["tree"] if item["type"] == "blob"}

    async def read(self, repo: str, path: str, sha: str) -> str:
        response = await self.get(repo, f"contents/{path}", raw=True, ref=sha)
        if len(response.content) > 100_000:
            raise ValueError("Source file is too large")
        return response.text

    async def resume_entries(self) -> dict:
        async def load():
            repo = self.resume_repo
            sha, paths = await self.revision(repo)
            profile = yaml.safe_load(
                await self.read(repo, "profiles/default.yaml", sha)
            )
            selected: dict[str, str] = {}
            for section in profile.get("sections", []):
                name = str(section.get("title", "")).lower()
                category = (
                    "education"
                    if "education" in name
                    else "research"
                    if "research" in name
                    else "experience"
                    if "experience" in name
                    else None
                )
                if category:
                    for entry_id in section.get("entries", []):
                        selected[str(entry_id)] = category
            if not selected:
                raise ValueError(
                    "Resume profile has no education or experience entries"
                )
            available = {
                p.rsplit("/", 1)[-1][:-3]: p
                for p in paths
                if p.startswith("content/") and p.endswith(".md")
            }
            if any(key not in available for key in selected):
                raise ValueError("Resume profile references a missing entry")
            ids = list(selected)
            texts = await asyncio.gather(
                *(self.read(repo, available[key], sha) for key in ids)
            )
            entries = []
            for key, raw in zip(ids, texts):
                url = f"https://github.com/{repo}/blob/{sha}/{available[key]}"
                entries.extend(
                    normalize_entry(raw, key, selected[key], "resume", sha, url)
                )
            return {
                "entries": entries,
                "source": repo,
                "source_commit": sha,
                "observed_at": datetime.now(timezone.utc).isoformat(),
            }

        return await self.cache.get(
            f"resume:{self.resume_repo}", load, self.ttl, stale_ttl=self.stale_ttl
        )

    async def website_content(self) -> dict:
        async def load():
            repo = self.website_repo
            sha, paths = await self.revision(repo)
            wanted = sorted(
                p
                for p in paths
                if (
                    p.startswith("backend/content/timeline/")
                    or p.startswith("frontend/content/blog/")
                    or p == "backend/content/bio.md"
                )
                and p.endswith(".md")
            )[:60]
            texts = await asyncio.gather(*(self.read(repo, p, sha) for p in wanted))
            entries, writing, bio = [], [], ""
            for path, raw in zip(wanted, texts):
                url = f"https://github.com/{repo}/blob/{sha}/{path}"
                meta, body = parse_markdown(raw)
                if path.startswith("backend/content/timeline/"):
                    entries.extend(
                        normalize_entry(
                            raw,
                            Path(path).stem,
                            str(meta.get("category", "milestone")),
                            "website",
                            sha,
                            url,
                        )
                    )
                elif path.endswith("/bio.md"):
                    bio = body
                elif not meta.get("draft", False):
                    writing.append(
                        {
                            "title": meta.get("title", Path(path).stem),
                            "content": body[:8000],
                            "url": f"https://aditya.tapshalkar.com/blog/{Path(path).stem}/",
                            "source_url": url,
                        }
                    )
            if not bio and (CONTENT / "bio.md").exists():
                bio = (CONTENT / "bio.md").read_text()
            if not any(p.startswith("backend/content/timeline/") for p in wanted):
                for path in sorted((CONTENT / "timeline").glob("*.md")):
                    raw = path.read_text()
                    meta, _ = parse_markdown(raw)
                    entries.extend(
                        normalize_entry(
                            raw,
                            path.stem,
                            str(meta.get("category", "milestone")),
                            "website",
                            "bundled",
                            f"https://github.com/{repo}/blob/main/backend/content/timeline/{path.name}",
                        )
                    )
            return {
                "entries": entries,
                "writing": writing,
                "bio": bio,
                "source": repo,
                "source_commit": sha,
                "observed_at": datetime.now(timezone.utc).isoformat(),
            }

        return await self.cache.get(
            f"website:{self.website_repo}", load, self.ttl, stale_ttl=self.stale_ttl
        )

    async def timeline(self) -> dict:
        resume, website = await asyncio.gather(
            self.resume_entries(), self.website_content(), return_exceptions=True
        )
        entries, sources, errors, usable, failures = [], [], [], [], []
        for name, result in [("resume", resume), ("website", website)]:
            if isinstance(result, Exception):
                errors.append(f"{name} content is temporarily unavailable")
                from app.resilience.services import classify

                failures.append(classify(result, "GitHub").public())
            else:
                usable.append(result)
                if result.get("cache_failure"):
                    failures.append(result["cache_failure"])
                entries.extend(result["entries"])
                sources.append(
                    {
                        k: result[k]
                        for k in (
                            "source",
                            "source_commit",
                            "observed_at",
                            "cache_status",
                        )
                    }
                )
        if not sources:
            raise ValueError("Timeline sources are unavailable")
        entries.sort(
            key=lambda e: (
                "9999" if e["is_current"] else e["end"] or e["start"] or "0000",
                e["start"] or "0000",
            ),
            reverse=True,
        )
        statuses = [item.get("cache_status", "miss") for item in usable]
        metadata = {
            "cache_status": "stale"
            if failures or "stale" in statuses
            else "miss"
            if "miss" in statuses
            else "hit",
            "observed_at": min(item["observed_at"] for item in usable),
        }
        if failures:
            metadata["cache_failure"] = failures[0]
        return {"entries": entries, "sources": sources, "warnings": errors, **metadata}
