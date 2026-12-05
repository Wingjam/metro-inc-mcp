"""GroceryClient: Cloudflare challenge diagnosis (offline, the session is faked)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from curl_cffi.requests.exceptions import Timeout

from metro_inc_mcp.client import NETWORK_BAN_PROBE_URL, GroceryClient, is_network_ban
from metro_inc_mcp.config import Settings
from metro_inc_mcp.errors import CloudflareBlocked

BAN_BODY = "error code: 1005"
BAN_HTML = """<title>Access denied | product-images.metro.ca used Cloudflare to restrict access</title>
<h1 data-translate="block_headline"><span data-translate="error">Error</span>
                        <span>1005</span>
                    </h1>"""


def response(status, text="", headers=None, url="https://www.superc.ca/recherche"):
    return SimpleNamespace(status_code=status, text=text, headers=headers or {}, url=url)


CHALLENGE = response(403, "<title>Just a moment...</title>", {"cf-mitigated": "challenge"})


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("METRO_BANNER", "superc")
    monkeypatch.setenv("METRO_MIN_INTERVAL", "0")
    c = GroceryClient(Settings.from_env())

    async def challenged(*args, **kwargs):
        return CHALLENGE

    monkeypatch.setattr(c.session, "request", challenged)
    return c


def probe_answers(monkeypatch, client, answer):
    calls = []

    async def get(url, **kwargs):
        calls.append(url)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(client.session, "get", get)
    return calls


def test_is_network_ban():
    assert is_network_ban(403, BAN_BODY)
    assert is_network_ban(403, BAN_HTML)
    assert not is_network_ban(200, "<html>")
    assert not is_network_ban(403, BAN_HTML.replace("1005", "1020"))
    assert not is_network_ban(403, "<title>Just a moment...</title>")


def test_challenge_on_banned_network_says_vpn(monkeypatch, client):
    calls = probe_answers(monkeypatch, client, response(403, BAN_HTML))
    with pytest.raises(CloudflareBlocked, match="disconnect the VPN") as e:
        asyncio.run(client.request("GET", "/recherche"))
    assert e.value.network_banned is True
    assert "METRO_IMPERSONATE" not in str(e.value)
    assert calls == [NETWORK_BAN_PROBE_URL]


def test_challenge_on_open_network_suggests_impersonation(monkeypatch, client):
    probe_answers(monkeypatch, client, response(200, "<html>"))
    with pytest.raises(CloudflareBlocked, match="METRO_IMPERSONATE") as e:
        asyncio.run(client.request("GET", "/recherche"))
    assert e.value.network_banned is False


def test_failed_probe_keeps_the_generic_message(monkeypatch, client):
    probe_answers(monkeypatch, client, Timeout("timed out"))
    with pytest.raises(CloudflareBlocked, match="VPN.*METRO_IMPERSONATE") as e:
        asyncio.run(client.request("GET", "/recherche"))
    assert e.value.network_banned is None


def test_ban_page_on_the_site_itself(monkeypatch, client):
    # metro.ca serves the ban page itself, without a challenge.
    calls = probe_answers(monkeypatch, client, response(200, "<html>"))

    async def banned(*args, **kwargs):
        return response(403, BAN_HTML.replace("product-images.metro.ca", "www.metro.ca"))

    monkeypatch.setattr(client.session, "request", banned)
    with pytest.raises(CloudflareBlocked, match="disconnect the VPN") as e:
        asyncio.run(client.request("GET", "/recherche"))
    assert e.value.network_banned is True
    assert calls == []


def test_no_probe_without_challenge(monkeypatch, client):
    calls = probe_answers(monkeypatch, client, response(403, BAN_BODY))

    async def ok(*args, **kwargs):
        return response(200, "<html>")

    monkeypatch.setattr(client.session, "request", ok)
    assert asyncio.run(client.request("GET", "/")).status_code == 200
    assert calls == []
