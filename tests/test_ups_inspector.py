import socket
import threading
from pathlib import Path

import pytest

from src.ups_inspector import (
    inspect_ups,
    parse_nut_list_var,
    parse_ups_target,
    query_nut_vars,
    resolve_ups_target,
)


def _start_fake_nut_server(response_lines: list[str]):
    """Spin up a minimal TCP server on 127.0.0.1 speaking the NUT protocol."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def _serve():
        try:
            conn, _ = srv.accept()
            with conn:
                conn.settimeout(2.0)
                conn.recv(1024)
                payload = "\n".join(response_lines) + "\n"
                conn.sendall(payload.encode("utf-8"))
        finally:
            srv.close()

    t = threading.Thread(target=_serve, daemon=True)
    t.start()
    return port, t


SAMPLE_APC_RESPONSE = [
    "BEGIN LIST VAR ups",
    'VAR ups battery.charge "100"',
    'VAR ups battery.charge.low "10"',
    'VAR ups battery.runtime "2460"',
    'VAR ups battery.runtime.low "120"',
    'VAR ups battery.voltage "13.6"',
    'VAR ups device.mfr "American Power Conversion"',
    'VAR ups device.model "Back-UPS ES 850G2"',
    'VAR ups input.voltage "238.0"',
    'VAR ups ups.load "18"',
    'VAR ups ups.mfr "American Power Conversion"',
    'VAR ups ups.model "Back-UPS ES 850G2"',
    'VAR ups ups.realpower.nominal "520"',
    'VAR ups ups.status "OL"',
    'VAR ups ups.test.result "Done and passed"',
    "END LIST VAR ups",
]


def test_parse_ups_target_valid_and_invalid():
    assert parse_ups_target("ups@192.0.2.10") == ("ups", "192.0.2.10", 3493)
    assert parse_ups_target("my-ups_1@nas.local:3494") == ("my-ups_1", "nas.local", 3494)

    for bad in [
        "",
        "no-at-sign",
        "@192.0.2.10",
        "ups@",
        "ups@192.0.2.10:99999",
        "ups@192.0.2.10:0",
        "ups@192.0.2.10:abc",
        "ups\nLIST@192.0.2.10",
        "ups bad@192.0.2.10",
        "ups@192.0.2.10 extra",
    ]:
        with pytest.raises(ValueError):
            parse_ups_target(bad)


def test_resolve_ups_target_precedence_and_no_credential_leak(tmp_path):
    dotenv_path = tmp_path / ".env"
    dotenv_path.write_text(
        '# Local config\nexport NUC_PULSE_UPS_TARGET="ups@192.0.2.20"\nOTHER_SECRET=supersecret\n',
        encoding="utf-8",
    )
    upsmon_path = tmp_path / "upsmon.conf"
    upsmon_path.write_text(
        "# NUT monitor config\nMONITOR ups@192.0.2.30 1 monuser my_top_secret secondary\n",
        encoding="utf-8",
    )

    # 1. Explicit env wins over .env and upsmon.conf
    res = resolve_ups_target(
        env={"NUC_PULSE_UPS_TARGET": "ups@192.0.2.10"},
        dotenv_path=str(dotenv_path),
        upsmon_path=str(upsmon_path),
    )
    assert res == {"target": "ups@192.0.2.10", "source": "env", "upsmon_unreadable": False}

    # 2. .env wins over upsmon.conf when env var absent
    res = resolve_ups_target(
        env={},
        dotenv_path=str(dotenv_path),
        upsmon_path=str(upsmon_path),
    )
    assert res == {"target": "ups@192.0.2.20", "source": "dotenv", "upsmon_unreadable": False}

    # 3. Falls back to upsmon.conf and strips username/password
    res = resolve_ups_target(
        env={},
        dotenv_path=str(tmp_path / "missing.env"),
        upsmon_path=str(upsmon_path),
    )
    assert res == {"target": "ups@192.0.2.30", "source": "upsmon.conf", "upsmon_unreadable": False}
    assert "my_top_secret" not in str(res)
    assert "monuser" not in str(res)


def test_resolve_ups_target_records_unreadable_upsmon(tmp_path, monkeypatch):
    upsmon_path = tmp_path / "upsmon.conf"
    upsmon_path.write_text("MONITOR ups@192.0.2.30 1 user pass secondary\n", encoding="utf-8")

    real_open = open

    def _deny_upsmon(path, *args, **kwargs):
        if str(path) == str(upsmon_path):
            raise PermissionError("Permission denied")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr("builtins.open", _deny_upsmon)
    res = resolve_ups_target(
        env={},
        dotenv_path=str(tmp_path / "missing.env"),
        upsmon_path=str(upsmon_path),
    )
    assert res == {"target": None, "source": None, "upsmon_unreadable": True}


def test_parse_nut_list_var_handles_values_and_errors():
    parsed, err = parse_nut_list_var("\n".join(SAMPLE_APC_RESPONSE))
    assert err is None
    assert parsed["battery.charge"] == "100"
    assert parsed["ups.model"] == "Back-UPS ES 850G2"
    assert parsed["ups.status"] == "OL"

    parsed_err, err_msg = parse_nut_list_var("ERR UNKNOWN-UPS\n")
    assert parsed_err == {}
    assert "UNKNOWN-UPS" in err_msg


def test_query_nut_vars_against_local_tcp_server():
    port, thread = _start_fake_nut_server(SAMPLE_APC_RESPONSE)
    variables, err = query_nut_vars("ups", "127.0.0.1", port, timeout=2.0)
    thread.join(timeout=2.0)

    assert err is None
    assert variables["ups.status"] == "OL"
    assert variables["battery.charge"] == "100"
    assert variables["ups.realpower.nominal"] == "520"


def _write_healthy_nut_files(tmp_path):
    nut_conf = tmp_path / "nut.conf"
    nut_conf.write_text("# NUT mode\nMODE=netclient\n", encoding="utf-8")
    dropin = tmp_path / "wait-network.conf"
    dropin.write_text("[Unit]\nAfter=network-online.target\nWants=network-online.target\n", encoding="utf-8")
    return str(nut_conf), str(dropin)


@pytest.mark.asyncio
async def test_inspect_ups_all_healthy(tmp_path):
    nut_conf, dropin = _write_healthy_nut_files(tmp_path)
    port, thread = _start_fake_nut_server(SAMPLE_APC_RESPONSE)

    result = await inspect_ups(
        env={"NUC_PULSE_UPS_TARGET": f"ups@127.0.0.1:{port}"},
        dotenv_path=str(tmp_path / ".env"),
        upsmon_path=str(tmp_path / "upsmon.conf"),
        nut_conf_path=nut_conf,
        wait_network_dropin_path=dropin,
        systemctl_runner=lambda args: (0, "active" if "is-active" in args else "enabled"),
    )
    thread.join(timeout=2.0)

    assert result["configured"] is True
    assert result["healthy"] is True
    assert result["state_label"] == "On Mains"
    assert result["battery_charge"] == 100
    assert result["runtime_seconds"] == 2460
    assert result["runtime_text"] == "41 min"
    assert result["load_percent"] == 18
    assert result["load_watts"] == 94
    assert result["model"] == "Back-UPS ES 850G2"
    assert result["checks_passed"] == 4
    assert result["checks_total"] == 4
    assert result["issues"] == []


@pytest.mark.asyncio
async def test_inspect_ups_charging_on_mains_is_healthy(tmp_path):
    nut_conf, dropin = _write_healthy_nut_files(tmp_path)
    charging_lines = [
        line.replace('"OL"', '"OL CHRG"').replace('"100"', '"82"')
        for line in SAMPLE_APC_RESPONSE
    ]
    port, thread = _start_fake_nut_server(charging_lines)

    result = await inspect_ups(
        env={"NUC_PULSE_UPS_TARGET": f"ups@127.0.0.1:{port}"},
        dotenv_path=str(tmp_path / ".env"),
        upsmon_path=str(tmp_path / "upsmon.conf"),
        nut_conf_path=nut_conf,
        wait_network_dropin_path=dropin,
        systemctl_runner=lambda args: (0, "active" if "is-active" in args else "enabled"),
    )
    thread.join(timeout=2.0)

    assert result["healthy"] is True
    assert result["state_label"] == "On Mains (Charging)"
    assert result["battery_charge"] == 82
    assert result["issues"] == []


@pytest.mark.asyncio
async def test_inspect_ups_on_battery_and_low_battery_unhealthy(tmp_path):
    nut_conf, dropin = _write_healthy_nut_files(tmp_path)
    ob_lines = [
        "BEGIN LIST VAR ups",
        'VAR ups battery.charge "38"',
        'VAR ups battery.runtime "840"',
        'VAR ups ups.load "22"',
        'VAR ups ups.status "OB DISCHRG"',
        "END LIST VAR ups",
    ]
    port, thread = _start_fake_nut_server(ob_lines)
    res_ob = await inspect_ups(
        env={"NUC_PULSE_UPS_TARGET": f"ups@127.0.0.1:{port}"},
        dotenv_path=str(tmp_path / ".env"),
        upsmon_path=str(tmp_path / "upsmon.conf"),
        nut_conf_path=nut_conf,
        wait_network_dropin_path=dropin,
        systemctl_runner=lambda args: (0, "active" if "is-active" in args else "enabled"),
    )
    thread.join(timeout=2.0)

    assert res_ob["healthy"] is False
    assert res_ob["state_label"] == "On Battery"
    assert any("battery" in issue.lower() for issue in res_ob["issues"])

    lb_lines = [
        "BEGIN LIST VAR ups",
        'VAR ups battery.charge "9"',
        'VAR ups battery.runtime "110"',
        'VAR ups ups.status "OB LB"',
        "END LIST VAR ups",
    ]
    port2, thread2 = _start_fake_nut_server(lb_lines)
    res_lb = await inspect_ups(
        env={"NUC_PULSE_UPS_TARGET": f"ups@127.0.0.1:{port2}"},
        dotenv_path=str(tmp_path / ".env"),
        upsmon_path=str(tmp_path / "upsmon.conf"),
        nut_conf_path=nut_conf,
        wait_network_dropin_path=dropin,
        systemctl_runner=lambda args: (0, "active" if "is-active" in args else "enabled"),
    )
    thread2.join(timeout=2.0)

    assert res_lb["healthy"] is False
    assert "Low Battery" in res_lb["state_label"]
    assert any("low battery" in issue.lower() for issue in res_lb["issues"])


@pytest.mark.asyncio
async def test_inspect_ups_detects_setup_check_failures(tmp_path):
    nut_conf = tmp_path / "nut.conf"
    nut_conf.write_text("MODE=none\n", encoding="utf-8")
    port, thread = _start_fake_nut_server(SAMPLE_APC_RESPONSE)

    result = await inspect_ups(
        env={"NUC_PULSE_UPS_TARGET": f"ups@127.0.0.1:{port}"},
        dotenv_path=str(tmp_path / ".env"),
        upsmon_path=str(tmp_path / "upsmon.conf"),
        nut_conf_path=str(nut_conf),
        wait_network_dropin_path=str(tmp_path / "missing-wait-network.conf"),
        systemctl_runner=lambda args: (3, "inactive") if "is-active" in args else (1, "disabled"),
    )
    thread.join(timeout=2.0)

    assert result["healthy"] is False
    assert result["checks_passed"] == 1  # only nas_link passed
    assert result["checks_total"] == 4
    by_id = {c["id"]: c for c in result["checks"]}
    assert by_id["nut_service"]["passed"] is False
    assert by_id["boot_order"]["passed"] is False
    assert by_id["nut_mode"]["passed"] is False
    assert by_id["nas_link"]["passed"] is True
    assert len(result["issues"]) == 3


@pytest.mark.asyncio
async def test_inspect_ups_not_configured_is_calm(tmp_path):
    result = await inspect_ups(
        env={},
        dotenv_path=str(tmp_path / ".env"),
        upsmon_path=str(tmp_path / "upsmon.conf"),
        nut_conf_path=str(tmp_path / "nut.conf"),
        wait_network_dropin_path=str(tmp_path / "wait-network.conf"),
        systemctl_runner=lambda args: (4, "not-found"),
    )

    assert result["configured"] is False
    assert result["healthy"] is True
    assert result["state_label"] == "Not configured"
    assert result["issues"] == []


@pytest.mark.asyncio
async def test_inspect_ups_nut_installed_but_upsmon_unreadable_gives_hint(tmp_path, monkeypatch):
    nut_conf, dropin = _write_healthy_nut_files(tmp_path)
    upsmon_path = tmp_path / "upsmon.conf"
    upsmon_path.write_text("MONITOR ups@192.0.2.50 1 monuser secret secondary\n", encoding="utf-8")

    real_open = open

    def _deny(path, *args, **kwargs):
        if str(path) == str(upsmon_path):
            raise PermissionError("Permission denied")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr("builtins.open", _deny)

    result = await inspect_ups(
        env={},
        dotenv_path=str(tmp_path / ".env"),
        upsmon_path=str(upsmon_path),
        nut_conf_path=nut_conf,
        wait_network_dropin_path=dropin,
        systemctl_runner=lambda args: (0, "active" if "is-active" in args else "enabled"),
    )

    assert result["configured"] is True
    assert result["healthy"] is False
    assert "NUC_PULSE_UPS_TARGET" in result["status_text"]
    assert "192.0.2.50" not in str(result)
    assert "secret" not in str(result)


@pytest.mark.asyncio
async def test_inspect_ups_never_leaks_target_ip_on_connection_error(tmp_path):
    nut_conf, dropin = _write_healthy_nut_files(tmp_path)
    # Grab an unused port so connection fails immediately without exposing any IP
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        unused_port = s.getsockname()[1]

    result = await inspect_ups(
        env={"NUC_PULSE_UPS_TARGET": f"ups@127.0.0.1:{unused_port}"},
        dotenv_path=str(tmp_path / ".env"),
        upsmon_path=str(tmp_path / "upsmon.conf"),
        nut_conf_path=nut_conf,
        wait_network_dropin_path=dropin,
        systemctl_runner=lambda args: (0, "active" if "is-active" in args else "enabled"),
        timeout=0.5,
    )

    assert result["configured"] is True
    assert result["healthy"] is False
    assert result["state_label"] == "Unreachable"
    assert "127.0.0.1" not in str(result)


@pytest.mark.asyncio
async def test_inspect_ups_replace_battery_and_missing_optional_fields(tmp_path):
    nut_conf, dropin = _write_healthy_nut_files(tmp_path)
    minimal_rb_lines = [
        "BEGIN LIST VAR ups",
        'VAR ups ups.status "OL RB"',
        'VAR ups battery.charge "100"',
        "END LIST VAR ups",
    ]
    port, thread = _start_fake_nut_server(minimal_rb_lines)

    result = await inspect_ups(
        env={"NUC_PULSE_UPS_TARGET": f"ups@127.0.0.1:{port}"},
        dotenv_path=str(tmp_path / ".env"),
        upsmon_path=str(tmp_path / "upsmon.conf"),
        nut_conf_path=nut_conf,
        wait_network_dropin_path=dropin,
        systemctl_runner=lambda args: (0, "active" if "is-active" in args else "enabled"),
    )
    thread.join(timeout=2.0)

    assert result["healthy"] is False
    assert result["state_label"] == "Replace Battery"
    assert result["runtime_text"] == "—"
    assert result["load_percent"] is None
    assert result["load_watts"] is None
    assert result["input_voltage"] is None
    assert any("replacement" in i.lower() for i in result["issues"])


@pytest.mark.asyncio
async def test_inspect_ups_boot_order_accepts_systemctl_after_property(tmp_path):
    nut_conf = tmp_path / "nut.conf"
    nut_conf.write_text("MODE=netclient\n", encoding="utf-8")
    port, thread = _start_fake_nut_server(SAMPLE_APC_RESPONSE)

    def _systemctl(args):
        if "is-active" in args:
            return 0, "active"
        if "is-enabled" in args:
            return 0, "enabled"
        if "show" in args:
            return 0, "sysinit.target network-online.target"
        return 1, ""

    result = await inspect_ups(
        env={"NUC_PULSE_UPS_TARGET": f"ups@127.0.0.1:{port}"},
        dotenv_path=str(tmp_path / ".env"),
        upsmon_path=str(tmp_path / "upsmon.conf"),
        nut_conf_path=str(nut_conf),
        wait_network_dropin_path=str(tmp_path / "missing-dropin.conf"),
        systemctl_runner=_systemctl,
    )
    thread.join(timeout=2.0)

    assert result["healthy"] is True
    assert result["checks_passed"] == 4


def test_query_nut_vars_enforces_total_deadline():
    import time

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def _slow_drip():
        try:
            conn, _ = srv.accept()
            with conn:
                conn.settimeout(2.0)
                conn.recv(1024)
                conn.sendall(b"BEGIN LIST VAR ups\n")
                for _ in range(10):
                    time.sleep(0.1)
                    try:
                        conn.sendall(b'VAR ups ups.status "OL"\n')
                    except OSError:
                        break
        finally:
            srv.close()

    t = threading.Thread(target=_slow_drip, daemon=True)
    t.start()

    start = time.monotonic()
    variables, err = query_nut_vars("ups", "127.0.0.1", port, timeout=0.25)
    elapsed = time.monotonic() - start
    t.join(timeout=2.0)

    assert variables == {}
    assert err is not None and "timed out" in err.lower()
    assert elapsed < 0.8


@pytest.mark.asyncio
async def test_inspect_ups_unreadable_nut_conf_passes_when_nut_monitor_active(tmp_path, monkeypatch):
    nut_conf, dropin = _write_healthy_nut_files(tmp_path)
    port, thread = _start_fake_nut_server(SAMPLE_APC_RESPONSE)

    real_read_text = Path.read_text

    def _deny_nut_conf(self, *args, **kwargs):
        if str(self) == nut_conf:
            raise PermissionError("Permission denied")
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", _deny_nut_conf)

    result = await inspect_ups(
        env={"NUC_PULSE_UPS_TARGET": f"ups@127.0.0.1:{port}"},
        dotenv_path=str(tmp_path / ".env"),
        upsmon_path=str(tmp_path / "upsmon.conf"),
        nut_conf_path=nut_conf,
        wait_network_dropin_path=dropin,
        systemctl_runner=lambda args: (0, "active" if "is-active" in args else "enabled"),
    )
    thread.join(timeout=2.0)

    by_id = {c["id"]: c for c in result["checks"]}
    assert result["healthy"] is True
    assert result["checks_passed"] == 4
    assert result["checks_total"] == 4
    assert result["issues"] == []
    assert by_id["nut_mode"]["passed"] is True
    assert "root:nut" in by_id["nut_mode"]["detail"]


@pytest.mark.asyncio
async def test_inspect_ups_unreadable_nut_conf_fails_when_nut_monitor_inactive(tmp_path, monkeypatch):
    nut_conf, dropin = _write_healthy_nut_files(tmp_path)
    port, thread = _start_fake_nut_server(SAMPLE_APC_RESPONSE)

    real_read_text = Path.read_text

    def _deny_nut_conf(self, *args, **kwargs):
        if str(self) == nut_conf:
            raise PermissionError("Permission denied")
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", _deny_nut_conf)

    result = await inspect_ups(
        env={"NUC_PULSE_UPS_TARGET": f"ups@127.0.0.1:{port}"},
        dotenv_path=str(tmp_path / ".env"),
        upsmon_path=str(tmp_path / "upsmon.conf"),
        nut_conf_path=nut_conf,
        wait_network_dropin_path=dropin,
        systemctl_runner=lambda args: (3, "inactive") if "is-active" in args else (1, "disabled"),
    )
    thread.join(timeout=2.0)

    by_id = {c["id"]: c for c in result["checks"]}
    assert result["healthy"] is False
    assert by_id["nut_mode"]["passed"] is False
    assert "not running" in by_id["nut_mode"]["detail"].lower()
    assert any("NUT client mode" in issue for issue in result["issues"])


@pytest.mark.asyncio
async def test_inspect_ups_readable_wrong_nut_mode_still_fails_when_nut_monitor_active(tmp_path):
    nut_conf = tmp_path / "nut.conf"
    nut_conf.write_text("MODE=none\n", encoding="utf-8")
    dropin = tmp_path / "wait-network.conf"
    dropin.write_text("[Unit]\nAfter=network-online.target\n", encoding="utf-8")
    port, thread = _start_fake_nut_server(SAMPLE_APC_RESPONSE)

    result = await inspect_ups(
        env={"NUC_PULSE_UPS_TARGET": f"ups@127.0.0.1:{port}"},
        dotenv_path=str(tmp_path / ".env"),
        upsmon_path=str(tmp_path / "upsmon.conf"),
        nut_conf_path=str(nut_conf),
        wait_network_dropin_path=str(dropin),
        systemctl_runner=lambda args: (0, "active" if "is-active" in args else "enabled"),
    )
    thread.join(timeout=2.0)

    by_id = {c["id"]: c for c in result["checks"]}
    assert result["healthy"] is False
    assert by_id["nut_mode"]["passed"] is False
    assert "Expected MODE=netclient" in by_id["nut_mode"]["detail"]



