"""Tool registration checks: every tool declares all four MCP annotation hints, on every banner."""

from __future__ import annotations

import asyncio
import importlib

import pytest

from metro_inc_mcp.config import BANNERS

HINTS = ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")


def _tools(monkeypatch: pytest.MonkeyPatch, banner: str) -> dict:
    # server.py reads METRO_BANNER at import time (tool set and INSTRUCTIONS depend on it).
    monkeypatch.setenv("METRO_BANNER", banner)
    from metro_inc_mcp import server

    server = importlib.reload(server)
    return {t.name: t for t in asyncio.run(server.mcp.list_tools())}


@pytest.mark.parametrize("banner", sorted(BANNERS))
def test_every_tool_sets_all_four_hints(monkeypatch: pytest.MonkeyPatch, banner: str) -> None:
    for name, tool in _tools(monkeypatch, banner).items():
        wire = tool.annotations.model_dump(by_alias=True, exclude_none=True)
        assert all(isinstance(wire.get(h), bool) for h in HINTS), f"{banner}/{name}: {wire}"


def test_hint_values(monkeypatch: pytest.MonkeyPatch) -> None:
    tools = _tools(monkeypatch, "superc")
    ann = {name: t.annotations for name, t in tools.items()}
    assert "book_timeslot" in ann
    # add_to_cart increments the quantity on each call.
    assert not ann["add_to_cart"].read_only_hint and not ann["add_to_cart"].idempotent_hint
    # These remove or replace something: a cart line, a favorite, or a booked timeslot.
    for name in ["remove_from_cart", "clear_cart", "remove_from_favorites", "set_pickup_store", "book_timeslot"]:
        assert ann[name].destructive_hint, name
    for name in ["quick_search", "view_cart", "get_timeslots", "view_order"]:
        assert ann[name].read_only_hint and not ann[name].destructive_hint, name
