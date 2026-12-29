"""Other websites must not control the relay through a viewer's browser (CSRF, DNS rebinding)."""
import base64

import pytest

from relay.web import create_app
from stubs import StubClient, StubRelay, make_game

TUNNEL = {"Cf-Connecting-Ip": "203.0.113.7", "Cf-Ray": "abc-FRA", "Host": "huskies.example.de"}
AUTH = {"Authorization": "Basic " + base64.b64encode(b"tv:geheim").decode()}


async def make_tv(aiohttp_client, tmp_path, remote_password="geheim"):
    (tmp_path / "index.html").write_text("<!doctype html>")
    relay = StubRelay()
    relay.text = "#EXTM3U\n"
    app = create_app(StubClient([make_game("live-1")]), relay, tmp_path, remote_password=remote_password)
    return await aiohttp_client(app)


@pytest.mark.parametrize("path", ["/api/play", "/api/stop"])
@pytest.mark.parametrize("headers", [
    {"Origin": "https://evil.example"},
    {"Origin": "null"},
    {"Origin": "http://192.168.0.90:9999", "Host": "192.168.0.90:8099"},
    {"Sec-Fetch-Site": "cross-site"},
    {"Sec-Fetch-Site": "same-site", **TUNNEL, **AUTH},
    {"Origin": "https://evil.example", **TUNNEL, **AUTH},
])
async def test_cross_site_post_is_rejected(aiohttp_client, tmp_path, path, headers):
    tv = await make_tv(aiohttp_client, tmp_path)
    assert (await tv.post(path, json={"game_id": "live-1"}, headers=headers)).status == 403


@pytest.mark.parametrize("headers", [
    {},  # curl, Home Assistant
    {"Origin": "http://192.168.0.90:8099", "Host": "192.168.0.90:8099"},
    {"Origin": "https://huskies.example.de", **TUNNEL, **AUTH},
    # a tunnel that rewrites Host: the browser itself says the request is same-origin
    {"Origin": "https://huskies.example.de", "Sec-Fetch-Site": "same-origin", **TUNNEL, **AUTH, "Host": "192.168.0.90:8099"},
])
async def test_own_page_may_play_and_stop(aiohttp_client, tmp_path, headers):
    tv = await make_tv(aiohttp_client, tmp_path)
    assert (await tv.post("/api/play", json={"game_id": "live-1"}, headers=headers)).status == 200
    assert (await tv.post("/api/stop", headers=headers)).status == 200


async def test_play_needs_json(aiohttp_client, tmp_path):
    tv = await make_tv(aiohttp_client, tmp_path)
    resp = await tv.post("/api/play", data='{"game_id":"live-1"}', headers={"Content-Type": "text/plain"})
    assert resp.status == 415


@pytest.mark.parametrize("host", ["rebind.evil.example", "rebind.evil.example:8099", "evil.example.", "local.evil.example", "", "[bad"])
@pytest.mark.parametrize("path", ["/", "/api/stream-url", "/live.m3u8"])
async def test_public_host_name_needs_password_even_from_the_lan(aiohttp_client, tmp_path, host, path):
    tv = await make_tv(aiohttp_client, tmp_path)
    assert (await tv.get(path, headers={"Host": host})).status == 401


async def test_public_host_name_is_blocked_without_password(aiohttp_client, tmp_path):
    tv = await make_tv(aiohttp_client, tmp_path, remote_password="")
    assert (await tv.get("/api/stream-url", headers={"Host": "rebind.evil.example"})).status == 403


@pytest.mark.parametrize("host", ["192.168.0.90:8099", "[fd00::1]:8099", "homeassistant:8099", "homeassistant.local:8099",
                                  "HomeAssistant.LOCAL.", "ha.fritz.box", "localhost"])
async def test_home_network_names_need_no_password(aiohttp_client, tmp_path, host):
    tv = await make_tv(aiohttp_client, tmp_path)
    assert (await tv.get("/", headers={"Host": host})).status == 200
