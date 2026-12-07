import time


def get_mock_scenario(scenario: str = "nominal") -> dict:
    now = time.time()
    is_nominal = scenario == "nominal"

    attention_items = []
    if not is_nominal:
        attention_items.append("UPS on battery power (38% charge, ~14 min left)")
        attention_items.append(
            "UPS setup (Boot network-order drop-in): Missing wait-network.conf (After=network-online.target)"
        )
        attention_items.append("Google Drive Sync: FAILED to upload (connection timeout)")
        attention_items.append("UK Expense Tracker: HTTP 500 Server Error")
        attention_items.append("Jellyfin Server: container not found")
        attention_items.append("sleep_watchtower: watching no containers")
        attention_items.append("OS Updates: 3 security updates pending")

    ups_checks = [
        {
            "id": "nut_service",
            "label": "nut-monitor service",
            "passed": True,
            "detail": "Active & enabled on boot",
        },
        {
            "id": "boot_order",
            "label": "Boot network-order drop-in",
            "passed": is_nominal,
            "detail": (
                "Waits for network-online.target on reboot"
                if is_nominal
                else "Missing wait-network.conf (After=network-online.target)"
            ),
        },
        {
            "id": "nut_mode",
            "label": "NUT client mode",
            "passed": True,
            "detail": "MODE=netclient",
        },
        {
            "id": "nas_link",
            "label": "Synology NUT link",
            "passed": True,
            "detail": "Connected via NUT (ups, TCP 3493)",
        },
    ]

    return {
        "timestamp": now,
        "is_mock": True,
        "scenario": scenario,
        "overall_healthy": is_nominal,
        "attention_count": len(attention_items),
        "attention_items": attention_items,
        "system": {
            "hostname": "nuc-server",
            "os_name": "Ubuntu 24.04.1 LTS",
            "uptime_text": "up 14 days, 6 hours",
            "cpu_percent": 14.2 if is_nominal else 84.5,
            "load_avg": [0.45, 0.52, 0.48] if is_nominal else [4.12, 3.80, 2.95],
            "memory": {
                "used_gb": 6.4,
                "total_gb": 32.0,
                "percent": 20.0,
                "healthy": True,
            },
            "disk": {
                "used_gb": 412.0,
                "total_gb": 1000.0,
                "free_gb": 588.0,
                "percent": 41.2,
                "healthy": True,
            },
            "reboot_required": False if is_nominal else True,
            "internet_ok": True,
            "tailscale_ok": True,
            "updates": {
                "total_updates": 0 if is_nominal else 7,
                "security_updates": 0 if is_nominal else 3,
                "healthy": is_nominal,
                "summary": "All updates installed" if is_nominal else "7 updates pending (3 security)",
            },
        },
        "ups": {
            "configured": True,
            "healthy": is_nominal,
            "state_label": "On Mains" if is_nominal else "On Battery",
            "status_raw": "OL" if is_nominal else "OB DISCHRG",
            "status_text": (
                "On Mains · 100% battery · 41 min runtime · 18% load (~94W)"
                if is_nominal
                else "On Battery · 38% battery · 14 min runtime · 22% load (~114W)"
            ),
            "model": "Back-UPS ES 850G2",
            "manufacturer": "American Power Conversion",
            "battery_charge": 100 if is_nominal else 38,
            "runtime_seconds": 2460 if is_nominal else 840,
            "runtime_text": "41 min" if is_nominal else "14 min",
            "load_percent": 18 if is_nominal else 22,
            "load_watts": 94 if is_nominal else 114,
            "nominal_power_w": 520,
            "input_voltage": 238.0 if is_nominal else 0.0,
            "battery_voltage": 13.6 if is_nominal else 12.1,
            "low_battery_charge": 10,
            "low_battery_runtime": 120,
            "test_result": "Done and passed",
            "checks": ups_checks,
            "checks_passed": sum(1 for c in ups_checks if c["passed"]),
            "checks_total": len(ups_checks),
            "issues": []
            if is_nominal
            else [
                "UPS on battery power (38% charge, ~14 min left)",
                "UPS setup (Boot network-order drop-in): Missing wait-network.conf (After=network-online.target)",
            ],
        },
        "backups": {
            "all_healthy": is_nominal,
            "offsite": [
                {
                    "name": "Synology NAS Mirror",
                    "healthy": True,
                    "status_text": "Completed (1h 15m ago)",
                    "last_run": now - 4500,
                    "age_hours": 1.25,
                    "log_tail": "[2026-11-02T06:30:00Z] push_srv_to_synology: Completed with 0 errors\n[2026-11-02T06:31:12Z] Verified NAS permissions mode 700\n",
                },
                {
                    "name": "Google Drive Sync",
                    "healthy": is_nominal,
                    "status_text": "Completed (3h 40m ago)" if is_nominal else "FAILED (Error: connection timeout)",
                    "last_run": now - 13200 if is_nominal else now - 100000,
                    "age_hours": 3.7 if is_nominal else 27.8,
                    "log_tail": "[2026-11-02T04:10:00Z] sync_backups_to_google: OK: newest archives verified\n" if is_nominal else "ERROR: rclone connection timeout to gdrive-crypt:\n",
                },
            ],
            "local_pipelines": [
                {
                    "name": "sleepdb",
                    "display_name": "Sleep Wellness Database",
                    "healthy": True,
                    "status_text": "Fresh (1h 10m ago)",
                    "version_count": 14,
                    "latest_file": "sleepdb_20261102T060000Z.dump",
                    "latest_size_bytes": 14285900,
                    "last_run": now - 4200,
                    "age_hours": 1.2,
                    "threshold_hours": 14.0,
                },
                {
                    "name": "scrobbler",
                    "display_name": "Audio Scrobbler Database",
                    "healthy": True,
                    "status_text": "Fresh (2h 15m ago)",
                    "version_count": 12,
                    "latest_file": "scrobbler-20261102T060000Z.dump",
                    "latest_size_bytes": 8920100,
                    "last_run": now - 8100,
                    "age_hours": 2.25,
                    "threshold_hours": 14.0,
                },
                {
                    "name": "expense_tracker_data",
                    "display_name": "UK Expense Tracker Data",
                    "healthy": True,
                    "status_text": "Fresh (5h 30m ago)",
                    "version_count": 14,
                    "latest_file": "expense_tracker_data_20261102T030000Z.tar.gz",
                    "latest_size_bytes": 482019,
                    "last_run": now - 19800,
                    "age_hours": 5.5,
                    "threshold_hours": 26.0,
                },
                {
                    "name": "mood_images",
                    "display_name": "Sleepwell Mood Images",
                    "healthy": True,
                    "status_text": "Fresh (2h 10m ago)",
                    "version_count": 14,
                    "latest_file": "mood_images_20261102T060000Z.tar.gz",
                    "latest_size_bytes": 8492019,
                    "last_run": now - 7800,
                    "age_hours": 2.2,
                    "threshold_hours": 14.0,
                },
                {
                    "name": "host_config",
                    "display_name": "NUC Host Configuration Snapshot",
                    "healthy": True,
                    "status_text": "Fresh (4h 20m ago)",
                    "version_count": 14,
                    "latest_file": "host_config_20261102T040000Z.tar.gz",
                    "latest_size_bytes": 128900,
                    "last_run": now - 15600,
                    "age_hours": 4.3,
                    "threshold_hours": 26.0,
                },
                {
                    "name": "pre_deploy",
                    "healthy": True,
                    "status_text": "One-off copy (186d 16h ago)",
                    "version_count": 2,
                    "latest_file": "pre_deploy_20260429_202400pgdata.tar.gz",
                    "latest_size_bytes": 15500000,
                    "last_run": now - 186 * 86400,
                    "age_hours": 4480.2,
                    "threshold_hours": None,
                },
            ],
            "timers": [
                {
                    "unit": "audio-scrobbler-backup.timer",
                    "active": True,
                    "next_run": "in 3h 45m",
                    "last_trigger": "2h 15m ago",
                }
            ],
        },
        "apps": {
            "docker_available": True,
            "all_healthy": is_nominal,
            "core_apps": [
                {
                    "id": "audio_scrobbler",
                    "name": "Audio Scrobbler",
                    "healthy": True,
                    "status_text": "HTTP 200 OK",
                    "port": 8010,
                    "container_name": "audio-scrobbler-app-backend-1",
                    "probe_target": ":8010/health",
                    "notes": [],
                },
                {
                    "id": "expense_tracker",
                    "name": "UK Expense Tracker",
                    "healthy": is_nominal,
                    "status_text": "HTTP 200 OK" if is_nominal else "Up 8 hours - HTTP 500 Error",
                    "port": 8502,
                    "container_name": "uk_expense_tracker_web",
                    "probe_target": ":8502/",
                    "notes": [],
                },
                {
                    "id": "sleepwell",
                    "name": "Sleep Wellness Tracker",
                    "healthy": True,
                    "status_text": "HTTP 200 OK",
                    "port": 8510,
                    "container_name": "sleep_frontend_web",
                    "probe_target": ":8510/",
                    "notes": [] if is_nominal
                    else ["not auto-updated: no Watchtower is watching sleep_frontend_web"],
                },
                {
                    "id": "jellyfin",
                    "name": "Jellyfin Server",
                    "healthy": is_nominal,
                    "status_text": "HTTP 200 OK" if is_nominal
                    else "Container not found (expected jellyfin / jellyfin)",
                    "port": 8096,
                    "container_name": "jellyfin" if is_nominal else None,
                    "probe_target": ":8096/health" if is_nominal else None,
                    "notes": [],
                },
                {
                    "id": "cloudflared",
                    "name": "Cloudflare Tunnel",
                    "healthy": True,
                    "status_text": "Up 8 hours",
                    "port": None,
                    "container_name": "cloudflared",
                    "probe_target": None,
                    "notes": [],
                },
            ],
            "watchtowers": [
                {
                    "id": "wt1",
                    "name": "sleep_watchtower",
                    "healthy": is_nominal,
                    "running": True,
                    "scope": "sleep-wellness-tracker",
                    "watching": ["sleep_backend", "sleep_frontend_web"] if is_nominal else [],
                    "status_text": "Up 52 minutes (healthy)" if is_nominal
                    else "Watching no containers — no running container carries the scope label "
                    "`sleep-wellness-tracker`, so nothing will be updated",
                    "log_tail": "time=\"2026-11-02T19:30:45Z\" level=info msg=\"Session done\" "
                    f"Failed=0 Scanned={2 if is_nominal else 0} Updated=0 notify=no\n",
                },
                {
                    "id": "wt2",
                    "name": "watchtower_expense_tracker",
                    "healthy": True,
                    "running": True,
                    "scope": "expense_tracker",
                    "watching": ["e24ad8b74e3c_uk_expense_tracker", "uk_expense_tracker_web"],
                    "status_text": "Up 7 hours (healthy)",
                    "log_tail": "time=\"2026-11-02T19:30:00Z\" level=info msg=\"Session done\" "
                    "Failed=0 Scanned=2 Updated=0 notify=no\n",
                },
                {
                    "id": "wt3",
                    "name": "audio-scrobbler-app-watchtower-1",
                    "healthy": True,
                    "running": True,
                    "scope": "audio-scrobbler-app",
                    "watching": [
                        "audio-scrobbler-app-backend-1",
                        "audio-scrobbler-app-frontend-1",
                        "audio-scrobbler-app-worker-1",
                    ],
                    "status_text": "Up 8 hours (healthy)",
                    "log_tail": "time=\"2026-11-02T19:30:00Z\" level=info msg=\"Session done\" "
                    "Failed=0 Scanned=3 Updated=0 notify=no\n",
                },
            ],
            "containers": [
                {"name": "audio-scrobbler-app-backend-1", "state": "running", "healthy": True, "ports": [8010]},
                {"name": "audio-scrobbler-app-frontend-1", "state": "running", "healthy": True, "ports": [5173]},
                {"name": "audio-scrobbler-app-worker-1", "state": "running", "healthy": True, "ports": []},
                {"name": "sleep_backend", "state": "running", "healthy": True, "ports": [8000]},
                {"name": "sleep_frontend_web", "state": "running", "healthy": True, "ports": [8510]},
                {"name": "sleep_db", "state": "running", "healthy": True, "ports": []},
                {"name": "e24ad8b74e3c_uk_expense_tracker", "state": "running", "healthy": True, "ports": [8501]},
                {"name": "uk_expense_tracker_web", "state": "running", "healthy": is_nominal, "ports": [8502]},
                {"name": "cloudflared", "state": "running", "healthy": True, "ports": []},
            ] + ([{"name": "jellyfin", "state": "running", "healthy": True, "ports": [8096]}]
                 if is_nominal else []),
        },
    }
