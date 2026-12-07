from src.mock_data import get_mock_scenario
from src.report_builder import build_diagnostic_markdown


def test_build_diagnostic_markdown_degraded():
    state = get_mock_scenario("degraded")
    # Inject an IP (reserved documentation range) and a healthcheck URL to verify automatic scrubbing
    state["backups"]["offsite"][1]["log_tail"] += (
        "Connecting to 192.0.2.10 and pinging https://hc-ping.com/12345678-abcd-ef00\n"
    )
    md = build_diagnostic_markdown(state)

    assert "# NUC Pulse Diagnostic Report" in md
    assert "ATTENTION ITEMS" in md
    assert "Google Drive Sync" in md
    assert "UK Expense Tracker" in md
    assert "HTTP 500 Server Error" in md
    assert "3 security" in md
    # Verify redaction of private IP and secret URL
    assert "192.0.2.10" not in md
    assert "<redacted-ip>" in md
    assert "12345678-abcd-ef00" not in md
    assert "hc-ping.com/<redacted>" in md


def test_build_diagnostic_markdown_nominal():
    state = get_mock_scenario("nominal")
    md = build_diagnostic_markdown(state)

    assert "# NUC Pulse Diagnostic Report" in md
    assert "ALL SYSTEMS NOMINAL" in md
    assert "No failing or stale backups detected" in md
    assert "No unhealthy applications or containers detected" in md


def test_report_shows_watchtower_reason_and_watching():
    md = build_diagnostic_markdown(get_mock_scenario("degraded"))
    assert "sleep_watchtower" in md
    assert "no running container carries the scope label" in md
    assert "**Watching:** none" in md


def test_report_lists_app_notes():
    md = build_diagnostic_markdown(get_mock_scenario("degraded"))
    assert "Container not found (expected jellyfin / jellyfin)" in md
    assert "not auto-updated" in md


def test_report_includes_ups_power_protection():
    nominal_md = build_diagnostic_markdown(get_mock_scenario("nominal"))
    assert "## 3. Power & UPS Protection" in nominal_md
    assert "On Mains" in nominal_md
    assert "4/4" in nominal_md

    degraded_md = build_diagnostic_markdown(get_mock_scenario("degraded"))
    assert "## 3. Power & UPS Protection" in degraded_md
    assert "On Battery" in degraded_md
    assert "wait-network.conf" in degraded_md

