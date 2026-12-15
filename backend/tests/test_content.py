import asyncio

import httpx
import pytest


@pytest.mark.asyncio
async def test_career_tool_cites_public_resume_without_changing_timeline_sources(monkeypatch):
    from app.config import Settings
    from app.tools.cache import AsyncTTLCache
    from app.tools.content import GitContentLoader
    from app.tools.registry import create_registry

    entries = [
        {"source": "resume", "url": "https://github.com/adityataps/resume/blob/abc/content/role.md"},
        {"source": "resume", "url": "https://example.com/research"},
        {"source": "website", "url": "https://github.com/adityataps/tapshalkar.com/blob/abc/entry.md"},
    ]

    async def timeline(self):
        return {"entries": entries, "sources": [], "warnings": []}

    monkeypatch.setattr(GitContentLoader, "timeline", timeline)
    async with httpx.AsyncClient() as client:
        registry = create_registry(Settings(_env_file=None), client, AsyncTTLCache())
        result = await registry.execute("search_career", {})
    assert result["data"][0]["url"] == "https://adityataps.github.io/resume/resume.pdf"
    assert result["data"][1]["url"] == "https://example.com/research"
    assert result["data"][2]["url"] == entries[2]["url"]
    assert entries[0]["url"].startswith("https://github.com/adityataps/resume/")


@pytest.mark.asyncio
async def test_cache_coalesces_parallel_reads_and_keeps_last_good_data():
    from app.tools.cache import AsyncTTLCache

    cache = AsyncTTLCache()
    count = 0

    async def load():
        nonlocal count
        count += 1
        await asyncio.sleep(0)
        return {"data": ["one"], "observed_at": "2026-12-11T12:00:00Z"}

    results = await asyncio.gather(*(cache.get("shared", load, ttl=60) for _ in range(5)))
    assert count == 1
    assert all(r["data"] == ["one"] for r in results)

    async def unavailable():
        raise httpx.ConnectError("offline")

    cache.entries["shared"].expires_at = 0
    result = await cache.get("shared", unavailable, ttl=60)
    assert result["data"] == ["one"]
    assert result["cache_status"] == "stale"


@pytest.mark.asyncio
async def test_resume_reads_are_pinned_and_profile_excludes_alternate_roles():
    from app.tools.cache import AsyncTTLCache
    from app.tools.content import GitContentLoader

    requests = []
    files = {
        "profiles/default.yaml": "sections:\n- title: Professional Experience\n  entries: [engineer]\n- title: Education\n  entries: [degree]\n",
        "content/engineer.md": "---\nid: engineer\ntitle: Engineer\nsubtitle: Example Co\ndates: May 2022 – Present\n---\nBuilt systems.",
        "content/degree.md": "---\nid: degree\ntitle: MS Computer Science\ndates: May 2022\n---\nStudied ML.",
    }

    def respond(request):
        requests.append(str(request.url))
        path = request.url.path
        if "/commits/" in path:
            return httpx.Response(200, json={"sha": "abc123"})
        if "/git/trees/" in path:
            return httpx.Response(
                200,
                json={
                    "tree": [
                        {"path": p, "type": "blob"}
                        for p in [*files, "content/engineer-expanded.md"]
                    ]
                },
            )
        if "/contents/" in path:
            assert request.url.params["ref"] == "abc123"
            filename = path.split("/contents/", 1)[1]
            return httpx.Response(200, text=files.get(filename, ""))
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        loader = GitContentLoader(client, AsyncTTLCache())
        result = await loader.resume_entries()
    assert {e["id"] for e in result["entries"]} == {"resume:engineer", "resume:degree"}
    role = next(e for e in result["entries"] if e["id"] == "resume:engineer")
    assert role["start"] == "2022-05"
    assert role["is_current"] is True
    assert role["source_commit"] == "abc123"
    assert not any("engineer-expanded.md?" in url for url in requests)


def test_combined_education_and_partial_dates_are_normalized_without_guessing():
    from app.tools.content import normalize_entry

    raw = "---\nid: education\n---\n***Georgia Tech | Atlanta***\n\n- **Master of Science**\t***May 2022***\n- **Bachelor of Science**\t***May 2021***"
    entries = normalize_entry(
        raw, "education", "education", "resume", "abc", "https://github.com/a/b"
    )
    assert len(entries) == 2
    assert [e["start"] for e in entries] == ["2022-05", "2021-05"]
    assert entries[0]["organization"] == "Georgia Tech | Atlanta"
    assert "Master of Science" in entries[0]["title"]


def test_education_ids_survive_formatting_only_changes():
    from app.tools.content import normalize_entry

    raw = "---\nid: education\n---\n***Georgia Tech***\n- **Master of Science** ***May 2022***"
    before = normalize_entry(raw, "education", "education", "resume", "a", "https://example.com")
    after = normalize_entry(
        raw.replace("- **", "\n\n- **"),
        "education",
        "education",
        "resume",
        "b",
        "https://example.com",
    )
    assert before[0]["id"] == after[0]["id"]
