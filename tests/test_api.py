import httpx
import pytest

from src.main import app


@pytest.mark.asyncio
async def test_api_status_mock_mode_nominal():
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
async def test_api_status_mock_mode_degraded():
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
async def test_api_refresh_endpoint():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/api/refresh")
        assert resp.status_code == 200
        data = resp.json()
        assert data.get("refreshed") is True


@pytest.mark.asyncio
async def test_api_report_endpoint_degraded():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/api/report?scenario=degraded")
        assert resp.status_code == 200
        data = resp.json()
        assert data["overall_healthy"] is False
        assert data["attention_count"] > 0
        assert "# NUC Pulse Diagnostic Report" in data["markdown"]
        assert "Google Drive Sync" in data["markdown"]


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

