import time

import httpx
import pytest

import src.main as main_module
from src.main import app


@pytest.mark.asyncio
async def test_api_status_mock_mode_nominal(monkeypatch):
    monkeypatch.setattr(main_module, "MOCK_MODE", True)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/api/status?scenario=nominal")
        assert resp.status_code == 200
        data = resp.json()
        assert "overall_healthy" in data
        assert data["overall_healthy"] is True
        assert data["attention_count"] == 0
        assert "system" in data
        assert "ups" in data
        assert data["ups"]["configured"] is True
        assert data["ups"]["healthy"] is True
        assert data["ups"]["checks_passed"] == data["ups"]["checks_total"] == 4
        assert "backups" in data
        assert "apps" in data


@pytest.mark.asyncio
async def test_api_status_mock_mode_degraded(monkeypatch):
    monkeypatch.setattr(main_module, "MOCK_MODE", True)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/api/status?scenario=degraded")
        assert resp.status_code == 200
        data = resp.json()
        assert data["overall_healthy"] is False
        assert data["attention_count"] > 0
        assert len(data["attention_items"]) > 0
        assert data["ups"]["configured"] is True
        assert data["ups"]["healthy"] is False
        assert any("UPS" in item for item in data["attention_items"])


@pytest.mark.asyncio
async def test_api_status_non_mock_empty_state_is_not_nominal(monkeypatch):
    monkeypatch.setattr(main_module, "MOCK_MODE", False)
    monkeypatch.setattr(main_module, "CACHED_STATE", {})
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/api/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["is_mock"] is False
        assert data["overall_healthy"] is False
        assert data["attention_count"] == 1
        assert "initializing" in data["attention_items"][0].lower()


@pytest.mark.asyncio
async def test_api_refresh_endpoint(monkeypatch):
    monkeypatch.setattr(main_module, "MOCK_MODE", True)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/api/refresh")
        assert resp.status_code == 200
        data = resp.json()
        assert data.get("refreshed") is True


@pytest.mark.asyncio
async def test_api_refresh_rejects_cross_origin():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        resp1 = await client.post("/api/refresh", headers={"Sec-Fetch-Site": "cross-site"})
        assert resp1.status_code == 403

        resp2 = await client.post(
            "/api/refresh",
            headers={"Host": "localhost:8520", "Origin": "https://evil.example"},
        )
        assert resp2.status_code == 403


@pytest.mark.asyncio
async def test_api_refresh_throttles_rapid_calls(monkeypatch):
    monkeypatch.setattr(main_module, "MOCK_MODE", False)
    monkeypatch.setattr(main_module, "CACHED_STATE", {"overall_healthy": True})
    monkeypatch.setattr(main_module, "_last_refresh_at", time.monotonic())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/api/refresh")
        assert resp.status_code == 200
        data = resp.json()
        assert data["refreshed"] is False
        assert data["throttled"] is True


@pytest.mark.asyncio
async def test_api_report_endpoint_degraded(monkeypatch):
    monkeypatch.setattr(main_module, "MOCK_MODE", True)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/api/report?scenario=degraded")
        assert resp.status_code == 200
        data = resp.json()
        assert data["overall_healthy"] is False
        assert data["attention_count"] > 0
        assert "# NUC Pulse Diagnostic Report" in data["markdown"]
        assert "Google Drive Sync" in data["markdown"]


@pytest.mark.asyncio
async def test_api_security_headers_present(monkeypatch):
    monkeypatch.setattr(main_module, "MOCK_MODE", True)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/api/status")
        assert resp.headers.get("x-content-type-options") == "nosniff"
        assert resp.headers.get("x-frame-options") == "DENY"
        assert resp.headers.get("referrer-policy") == "no-referrer"
        assert "default-src 'self'" in resp.headers.get("content-security-policy", "")
        assert resp.headers.get("cache-control") == "no-store"


def test_mock_nominal_mirrors_real_layout():
    from src.mock_data import get_mock_scenario

    apps = get_mock_scenario("nominal")["apps"]
    by_id = {a["id"]: a for a in apps["core_apps"]}
    assert all("probe_target" in a and a["notes"] == [] for a in by_id.values())
    assert by_id["sleepwell"]["container_name"] == "sleep_frontend_web"
    assert by_id["audio_scrobbler"]["container_name"] == "audio-scrobbler-app-backend-1"
    assert all(w["watching"] for w in apps["watchtowers"])


@pytest.mark.asyncio
async def test_root_html_includes_ups_section():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/")
        assert resp.status_code == 200
        assert 'id="ups-container"' in resp.text
        assert "Power & UPS Protection" in resp.text

