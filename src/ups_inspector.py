import asyncio
import os
import re
import shutil
import socket
import subprocess
import time
from collections.abc import Callable, Mapping
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DOTENV_PATH = str(REPO_ROOT / ".env")
DEFAULT_UPSMON_PATH = "/etc/ups/upsmon.conf"
DEFAULT_NUT_CONF_PATH = "/etc/ups/nut.conf"
DEFAULT_WAIT_NETWORK_DROPIN = "/etc/systemd/system/nut-monitor.service.d/wait-network.conf"
DEFAULT_NUT_PORT = 3493
MAX_NUT_RESPONSE_BYTES = 65536
LOW_BATTERY_WARN_PERCENT = 20

RE_UPS_NAME = re.compile(r"^[A-Za-z0-9._-]+$")
RE_HOST = re.compile(r"^[A-Za-z0-9._:\[\]-]+$")
RE_VAR_LINE = re.compile(r'^VAR\s+\S+\s+(\S+)\s+"((?:[^"\\]|\\.)*)"\s*$')
RE_NUT_MODE = re.compile(r'^\s*MODE\s*=\s*["\']?([A-Za-z0-9_-]+)["\']?\s*(?:#.*)?$')


def parse_ups_target(raw: str) -> tuple[str, str, int]:
    """Parse '<ups_name>@<host>[:<port>]' and validate characters to prevent protocol injection."""
    text = (raw or "").strip()
    if not text or any(c.isspace() or ord(c) < 32 for c in text):
        raise ValueError("Invalid UPS target format")
    if text.count("@") != 1:
        raise ValueError("UPS target must be in '<ups>@<host>[:<port>]' format")

    ups_name, host_port = text.split("@", 1)
    if not ups_name or not RE_UPS_NAME.match(ups_name):
        raise ValueError("Invalid UPS name in target")

    port = DEFAULT_NUT_PORT
    host = host_port
    if host_port.startswith("["):
        # Bracketed IPv6 literal, e.g. [::1]:3493
        end_bracket = host_port.find("]")
        if end_bracket == -1:
            raise ValueError("Malformed IPv6 host in UPS target")
        host = host_port[1:end_bracket]
        rest = host_port[end_bracket + 1 :]
        if rest:
            if not rest.startswith(":"):
                raise ValueError("Malformed port in UPS target")
            port = _parse_port(rest[1:])
    elif ":" in host_port:
        host, port_str = host_port.rsplit(":", 1)
        port = _parse_port(port_str)

    if not host or not RE_HOST.match(host):
        raise ValueError("Invalid host in UPS target")

    return ups_name, host, port


def _parse_port(port_str: str) -> int:
    if not port_str.isdigit():
        raise ValueError("UPS port must be numeric")
    port = int(port_str)
    if port < 1 or port > 65535:
        raise ValueError("UPS port out of range")
    return port


def _read_dotenv_var(dotenv_path: str, key: str) -> str | None:
    if not dotenv_path or not os.path.isfile(dotenv_path):
        return None
    try:
        with open(dotenv_path, "r", encoding="utf-8", errors="replace") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("export "):
                    line = line[len("export ") :].strip()
                if "=" not in line:
                    continue
                k, val = line.split("=", 1)
                if k.strip() != key:
                    continue
                val = val.strip()
                if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                    val = val[1:-1]
                return val.strip() or None
    except OSError:
        return None
    return None


def _read_upsmon_target(upsmon_path: str) -> tuple[str | None, bool]:
    """Read only the MONITOR target (<ups>@<host>) from upsmon.conf; never touch credentials."""
    if not upsmon_path or not os.path.exists(upsmon_path):
        return None, False
    try:
        with open(upsmon_path, "r", encoding="utf-8", errors="replace") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = line.split()
                if len(parts) >= 2 and parts[0].upper() == "MONITOR":
                    return parts[1].strip(), False
    except PermissionError:
        return None, True
    except OSError:
        return None, False
    return None, False


def resolve_ups_target(
    env: Mapping[str, str] | None = None,
    dotenv_path: str = DEFAULT_DOTENV_PATH,
    upsmon_path: str = DEFAULT_UPSMON_PATH,
) -> dict:
    """Locate the NUT target from env -> local .env -> /etc/ups/upsmon.conf."""
    source_env = os.environ if env is None else env
    env_val = (source_env.get("NUC_PULSE_UPS_TARGET") or "").strip()
    if env_val:
        return {"target": env_val, "source": "env", "upsmon_unreadable": False}

    dotenv_val = _read_dotenv_var(dotenv_path, "NUC_PULSE_UPS_TARGET")
    if dotenv_val:
        return {"target": dotenv_val, "source": "dotenv", "upsmon_unreadable": False}

    upsmon_val, unreadable = _read_upsmon_target(upsmon_path)
    if upsmon_val:
        return {"target": upsmon_val, "source": "upsmon.conf", "upsmon_unreadable": False}

    return {"target": None, "source": None, "upsmon_unreadable": unreadable}


def parse_nut_list_var(raw_text: str) -> tuple[dict[str, str], str | None]:
    """Parse NUT RFC 9271 'LIST VAR <ups>' output into a dict of variable names to values."""
    variables: dict[str, str] = {}
    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("ERR "):
            return {}, line
        if line.startswith("END LIST VAR"):
            break
        match = RE_VAR_LINE.match(line)
        if match:
            key = match.group(1)
            val = match.group(2).replace('\\"', '"').replace("\\\\", "\\")
            variables[key] = val
    return variables, None


def query_nut_vars(
    ups_name: str,
    host: str,
    port: int = DEFAULT_NUT_PORT,
    timeout: float = 3.0,
) -> tuple[dict[str, str], str | None]:
    """Query a NUT server over TCP (read-only LIST VAR) without exposing host IPs in errors."""
    deadline = time.monotonic() + timeout
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            remaining = max(0.05, deadline - time.monotonic())
            sock.settimeout(remaining)
            sock.sendall(f"LIST VAR {ups_name}\n".encode("ascii"))

            chunks: list[bytes] = []
            total = 0
            while total < MAX_NUT_RESPONSE_BYTES:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return {}, f"NUT server timed out on TCP port {port}"
                sock.settimeout(remaining)
                try:
                    data = sock.recv(4096)
                except socket.timeout:
                    return {}, f"NUT server timed out on TCP port {port}"
                if not data:
                    break
                chunks.append(data)
                total += len(data)
                joined = b"".join(chunks)
                if (
                    b"\nEND LIST VAR " in joined
                    or joined.startswith(b"END LIST VAR ")
                    or b"\nERR " in joined
                    or joined.startswith(b"ERR ")
                ):
                    break

            try:
                sock.settimeout(0.5)
                sock.sendall(b"LOGOUT\n")
            except OSError:
                pass
    except socket.timeout:
        return {}, f"NUT server timed out on TCP port {port}"
    except OSError:
        return {}, f"Cannot reach NUT server on TCP port {port}"

    text = b"".join(chunks).decode("utf-8", errors="replace")
    if not text.strip():
        return {}, f"Empty response from NUT server on TCP port {port}"
    return parse_nut_list_var(text)


def _safe_float(val: str | None) -> float | None:
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _safe_int(val: str | None) -> int | None:
    num = _safe_float(val)
    return int(round(num)) if num is not None else None


def _format_runtime(seconds: int | None) -> str:
    if seconds is None:
        return "—"
    if seconds <= 0:
        return "0 min"
    if seconds < 60:
        return "< 1 min"
    mins = seconds // 60
    if mins < 60:
        return f"{mins} min"
    hours = mins // 60
    rem_mins = mins % 60
    return f"{hours}h {rem_mins}m" if rem_mins else f"{hours}h"


def _default_systemctl_runner(args: list[str]) -> tuple[int, str]:
    if not shutil.which("systemctl"):
        return 127, "systemctl unavailable"
    try:
        proc = subprocess.run(
            ["systemctl", *args],
            capture_output=True,
            text=True,
            timeout=3.0,
            check=False,
        )
        out = (proc.stdout or proc.stderr or "").strip()
        return proc.returncode, out
    except Exception:
        return 1, "systemctl check failed"


def _check_nut_service(
    systemctl_runner: Callable[[list[str]], tuple[int, str]],
) -> tuple[dict, bool, bool]:
    """Return (check_dict, unit_installed, unit_active)."""
    rc_active, out_active = systemctl_runner(["is-active", "nut-monitor.service"])
    rc_enabled, out_enabled = systemctl_runner(["is-enabled", "nut-monitor.service"])

    active = rc_active == 0 and out_active.strip() == "active"
    enabled = rc_enabled == 0 and out_enabled.strip() in ("enabled", "static", "indirect")
    installed = not (
        "not-found" in out_active.lower()
        or "no such file" in out_enabled.lower()
        or "not-found" in out_enabled.lower()
        or rc_active == 127
    )

    if active and enabled:
        return (
            {
                "id": "nut_service",
                "label": "nut-monitor service",
                "passed": True,
                "detail": "Active & enabled on boot",
            },
            True,
            True,
        )
    if active and not enabled:
        return (
            {
                "id": "nut_service",
                "label": "nut-monitor service",
                "passed": False,
                "detail": f"Running, but not enabled on boot ({out_enabled or 'disabled'})",
            },
            True,
            True,
        )
    return (
        {
            "id": "nut_service",
            "label": "nut-monitor service",
            "passed": False,
            "detail": f"Not running ({out_active or 'inactive'})",
        },
        installed,
        False,
    )


def _check_boot_order(
    wait_network_dropin_path: str,
    systemctl_runner: Callable[[list[str]], tuple[int, str]],
) -> dict:
    has_dropin = False
    if wait_network_dropin_path and os.path.isfile(wait_network_dropin_path):
        try:
            content = Path(wait_network_dropin_path).read_text(encoding="utf-8", errors="replace")
            if "network-online.target" in content and "After=" in content:
                has_dropin = True
        except OSError:
            pass

    if not has_dropin:
        rc, out = systemctl_runner(["show", "-p", "After", "--value", "nut-monitor.service"])
        if rc == 0 and "network-online.target" in out.split():
            has_dropin = True

    return {
        "id": "boot_order",
        "label": "Boot network-order drop-in",
        "passed": has_dropin,
        "detail": (
            "Waits for network-online.target on reboot"
            if has_dropin
            else "Missing wait-network.conf (After=network-online.target)"
        ),
    }


def _check_nut_mode(nut_conf_path: str, service_active: bool = False) -> tuple[dict, bool]:
    """Return (check_dict, file_exists)."""
    if not nut_conf_path or not os.path.exists(nut_conf_path):
        return (
            {
                "id": "nut_mode",
                "label": "NUT client mode",
                "passed": False,
                "detail": "/etc/ups/nut.conf not found",
            },
            False,
        )
    try:
        content = Path(nut_conf_path).read_text(encoding="utf-8", errors="replace")
    except PermissionError:
        if service_active:
            return (
                {
                    "id": "nut_mode",
                    "label": "NUT client mode",
                    "passed": True,
                    "detail": "Active via nut-monitor (nut.conf restricted to root:nut)",
                },
                True,
            )
        return (
            {
                "id": "nut_mode",
                "label": "NUT client mode",
                "passed": False,
                "detail": "Cannot read /etc/ups/nut.conf (permission denied) and nut-monitor is not running",
            },
            True,
        )
    except OSError:
        return (
            {
                "id": "nut_mode",
                "label": "NUT client mode",
                "passed": False,
                "detail": "Cannot read /etc/ups/nut.conf",
            },
            True,
        )

    mode = None
    for line in content.splitlines():
        m = RE_NUT_MODE.match(line)
        if m:
            mode = m.group(1)

    if mode == "netclient":
        return (
            {
                "id": "nut_mode",
                "label": "NUT client mode",
                "passed": True,
                "detail": "MODE=netclient",
            },
            True,
        )
    return (
        {
            "id": "nut_mode",
            "label": "NUT client mode",
            "passed": False,
            "detail": f"Expected MODE=netclient (found {mode or 'unset'})",
        },
        True,
    )


def _interpret_status(status_raw: str) -> tuple[str, set[str]]:
    tokens = {tok.upper() for tok in status_raw.split() if tok.strip()}
    if "FSD" in tokens:
        return "Forced Shutdown", tokens
    if "OB" in tokens and "LB" in tokens:
        return "Low Battery — Shutting Down", tokens
    if "OB" in tokens:
        return "On Battery", tokens
    if "OFF" in tokens:
        return "UPS Off", tokens
    if "RB" in tokens:
        return "Replace Battery", tokens
    if "OVER" in tokens:
        return "Overload", tokens
    if "OL" in tokens and "CHRG" in tokens:
        return "On Mains (Charging)", tokens
    if "OL" in tokens:
        return "On Mains", tokens
    return (status_raw or "Unknown"), tokens


def _inspect_ups_sync(
    env: Mapping[str, str] | None,
    dotenv_path: str,
    upsmon_path: str,
    nut_conf_path: str,
    wait_network_dropin_path: str,
    systemctl_runner: Callable[[list[str]], tuple[int, str]],
    timeout: float,
) -> dict:
    resolved = resolve_ups_target(env=env, dotenv_path=dotenv_path, upsmon_path=upsmon_path)
    target = resolved["target"]
    upsmon_unreadable = resolved["upsmon_unreadable"]

    svc_check, svc_installed, svc_active = _check_nut_service(systemctl_runner)
    mode_check, nut_conf_exists = _check_nut_mode(nut_conf_path, service_active=svc_active)
    boot_check = _check_boot_order(wait_network_dropin_path, systemctl_runner)

    nut_present = svc_installed or nut_conf_exists or upsmon_unreadable
    if not target and not nut_present:
        return {
            "configured": False,
            "healthy": True,
            "state_label": "Not configured",
            "status_raw": None,
            "status_text": "No UPS configured (add NUC_PULSE_UPS_TARGET in .env or install nut-client)",
            "model": None,
            "manufacturer": None,
            "battery_charge": None,
            "runtime_seconds": None,
            "runtime_text": "—",
            "load_percent": None,
            "load_watts": None,
            "nominal_power_w": None,
            "input_voltage": None,
            "battery_voltage": None,
            "low_battery_charge": None,
            "low_battery_runtime": None,
            "test_result": None,
            "checks": [],
            "checks_passed": 0,
            "checks_total": 0,
            "issues": [],
        }

    issues: list[str] = []
    variables: dict[str, str] = {}
    link_err: str | None = None
    ups_name = "ups"
    port = DEFAULT_NUT_PORT

    if not target:
        if upsmon_unreadable:
            link_err = (
                "Cannot read /etc/ups/upsmon.conf (permission denied) — "
                "add NUC_PULSE_UPS_TARGET=ups@<NAS-IP> to .env"
            )
        else:
            link_err = "UPS target not configured — add NUC_PULSE_UPS_TARGET=ups@<NAS-IP> to .env"
    else:
        try:
            ups_name, host, port = parse_ups_target(target)
        except ValueError as exc:
            link_err = f"Invalid NUC_PULSE_UPS_TARGET ({exc})"
        else:
            variables, link_err = query_nut_vars(ups_name, host, port=port, timeout=timeout)
            if not link_err and "ups.status" not in variables:
                link_err = f"NUT server responded without ups.status for '{ups_name}'"

    link_ok = link_err is None
    nas_link_check = {
        "id": "nas_link",
        "label": "Synology NUT link",
        "passed": link_ok,
        "detail": f"Connected via NUT ({ups_name}, TCP {port})" if link_ok else link_err,
    }

    checks = [svc_check, boot_check, mode_check, nas_link_check]
    checks_passed = sum(1 for c in checks if c["passed"])
    checks_total = len(checks)

    # Parse telemetry if available
    status_raw = variables.get("ups.status")
    battery_charge = _safe_int(variables.get("battery.charge"))
    runtime_seconds = _safe_int(variables.get("battery.runtime"))
    runtime_text = _format_runtime(runtime_seconds)
    load_percent = _safe_int(variables.get("ups.load"))
    nominal_power_w = _safe_int(variables.get("ups.realpower.nominal"))
    direct_watts = _safe_int(variables.get("ups.realpower"))
    if direct_watts is not None:
        load_watts = direct_watts
    elif load_percent is not None and nominal_power_w is not None:
        load_watts = int(round((nominal_power_w * load_percent) / 100.0))
    else:
        load_watts = None

    input_voltage = _safe_float(variables.get("input.voltage"))
    battery_voltage = _safe_float(variables.get("battery.voltage"))
    low_battery_charge = _safe_int(variables.get("battery.charge.low"))
    low_battery_runtime = _safe_int(variables.get("battery.runtime.low"))
    model = variables.get("ups.model") or variables.get("device.model")
    manufacturer = variables.get("ups.mfr") or variables.get("device.mfr")
    test_result = variables.get("ups.test.result")

    if not link_ok:
        state_label = "Target Needed" if not target else "Unreachable"
        status_text = link_err or "UPS unreachable"
        issues.append(f"UPS: {status_text}")
    else:
        state_label, tokens = _interpret_status(status_raw or "")
        if "FSD" in tokens:
            issues.append("UPS forced shutdown in progress")
        elif "OB" in tokens and "LB" in tokens:
            issues.append(
                f"UPS LOW BATTERY ({battery_charge if battery_charge is not None else '?'}% charge, "
                f"{runtime_text} left) — graceful shutdown imminent"
            )
        elif "OB" in tokens:
            charge_str = f"{battery_charge}%" if battery_charge is not None else "unknown"
            issues.append(f"UPS on battery power ({charge_str} charge, ~{runtime_text} left)")
        elif "OFF" in tokens:
            issues.append("UPS output is switched off")

        if "RB" in tokens:
            issues.append("UPS battery needs replacement (RB flag)")
        if "OVER" in tokens:
            issues.append("UPS load overloaded (OVER flag)")
        if (
            battery_charge is not None
            and battery_charge < LOW_BATTERY_WARN_PERCENT
            and "OB" not in tokens
        ):
            issues.append(f"UPS battery critically low ({battery_charge}%)")

        parts = [state_label]
        if battery_charge is not None:
            parts.append(f"{battery_charge}% battery")
        if runtime_seconds is not None:
            parts.append(f"{runtime_text} runtime")
        if load_percent is not None:
            load_str = f"{load_percent}% load"
            if load_watts is not None:
                load_str += f" (~{load_watts}W)"
            parts.append(load_str)
        status_text = " · ".join(parts)

    # Surface local setup check failures as attention items
    for chk in (svc_check, boot_check, mode_check):
        if not chk["passed"]:
            issues.append(f"UPS setup ({chk['label']}): {chk['detail']}")

    return {
        "configured": True,
        "healthy": len(issues) == 0,
        "state_label": state_label,
        "status_raw": status_raw,
        "status_text": status_text,
        "model": model,
        "manufacturer": manufacturer,
        "battery_charge": battery_charge,
        "runtime_seconds": runtime_seconds,
        "runtime_text": runtime_text,
        "load_percent": load_percent,
        "load_watts": load_watts,
        "nominal_power_w": nominal_power_w,
        "input_voltage": input_voltage,
        "battery_voltage": battery_voltage,
        "low_battery_charge": low_battery_charge,
        "low_battery_runtime": low_battery_runtime,
        "test_result": test_result,
        "checks": checks,
        "checks_passed": checks_passed,
        "checks_total": checks_total,
        "issues": issues,
    }


async def inspect_ups(
    env: Mapping[str, str] | None = None,
    dotenv_path: str = DEFAULT_DOTENV_PATH,
    upsmon_path: str = DEFAULT_UPSMON_PATH,
    nut_conf_path: str = DEFAULT_NUT_CONF_PATH,
    wait_network_dropin_path: str = DEFAULT_WAIT_NETWORK_DROPIN,
    systemctl_runner: Callable[[list[str]], tuple[int, str]] = _default_systemctl_runner,
    timeout: float = 3.0,
) -> dict:
    """Non-blocking inspection of UPS telemetry via NUT and local failover setup verification."""
    return await asyncio.to_thread(
        _inspect_ups_sync,
        env,
        dotenv_path,
        upsmon_path,
        nut_conf_path,
        wait_network_dropin_path,
        systemctl_runner,
        timeout,
    )
