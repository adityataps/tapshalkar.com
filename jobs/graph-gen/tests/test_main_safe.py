"""Tests for the _safe per-source fetch wrapper in main."""
import asyncio

from main import _safe


def test_safe_returns_fetched_value():
    async def ok():
        return 42

    assert asyncio.run(_safe("X", ok(), 0)) == 42


def test_safe_degrades_to_fallback_on_exception():
    async def boom():
        raise RuntimeError("dead token")

    assert asyncio.run(_safe("Spotify", boom(), "fallback")) == "fallback"


def test_safe_fallback_is_passed_through_unwrapped():
    sentinel = object()

    async def boom():
        raise ValueError("nope")

    assert asyncio.run(_safe("X", boom(), sentinel)) is sentinel