import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from src.app_inspector import inspect_apps_and_containers
from src.backup_inspector import inspect_backups
from src.changelog import latest_release
from src.mock_data import get_mock_scenario
from src.report_builder import build_diagnostic_markdown
from src.system_collector import collect_fast_vitals, collect_os_updates
from src.ups_inspector import inspect_ups

logger = logging.getLogger(__name__)

CACHED_STATE = {}
MOCK_MODE = os.environ.get("NUC_PULSE_MOCK", "0") in ["1", "true", "yes"]
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
CHANGELOG_PATH = Path(__file__).resolve().parent.parent / "CHANGELOG.md"
REFRESH_COOLDOWN_SECONDS = 5.0

_refresh_lock = asyncio.Lock()
_last_refresh_at = 0.0


def _initializing_state() -> dict:
    return {
        "timestamp": 0.0,
        "is_mock": False,
        "overall_healthy": False,
        "attention_count": 1,
        "attention_items": ["Dashboard is still initializing; first poll in progress"],
        "system": {},
        "ups": {"configured": False, "healthy": True, "checks": [], "issues": []},
        "backups": {"all_healthy": False, "local_pipelines": [], "offsite": [], "timers": []},
        "apps": {"docker_available": False, "all_healthy": False, "core_apps": [], "watchtowers": [], "containers": []},
    }


async def update_cached_state():
    """Poll live system data into CACHED_STATE."""
    global CACHED_STATE, _last_refresh_at
    async with _refresh_lock:
        try:
            vitals = await collect_fast_vitals()
            updates = await collect_os_updates()
            vitals["updates"] = updates

            ups = await inspect_ups()
            backups = await inspect_backups()
            apps = await inspect_apps_and_containers()

            # Compute overall status
            attention_items = []
            if not vitals["disk"]["healthy"]:
                attention_items.append(f"Disk storage critically low ({vitals['disk']['percent']}% used)")
            if not updates["healthy"]:
                attention_items.append(f"{updates['security_updates']} OS security updates pending")
            if vitals["reboot_required"]:
                attention_items.append("Server reboot required")
            if ups.get("configured") and not ups.get("healthy", True):
                ups_issues = ups.get("issues") or []
                if ups_issues:
                    attention_items.extend(ups_issues)
                else:
                    attention_items.append("UPS power protection needs attention")
            if not backups["all_healthy"]:
                attention_items.append("One or more backup pipelines or sync jobs failed/stale")
            if not apps["all_healthy"]:
                attention_items.append("One or more containers or core apps unhealthy")

            overall_healthy = len(attention_items) == 0

            CACHED_STATE = {
                "timestamp": asyncio.get_running_loop().time(),
                "is_mock": False,
                "overall_healthy": overall_healthy,
                "attention_count": len(attention_items),
                "attention_items": attention_items,
                "system": vitals,
                "ups": ups,
                "backups": backups,
                "apps": apps,
            }
        except Exception as e:
            logger.exception("Failed to poll live system state")
            CACHED_STATE = {
                "overall_healthy": False,
                "attention_count": 1,
                "attention_items": [f"Collector error ({type(e).__name__})"],
                "error": f"Collector error ({type(e).__name__})",
            }
        finally:
            _last_refresh_at = time.monotonic()


async def background_poll_loop():
    """Background polling worker running every 30 seconds."""
    while True:
        await update_cached_state()
        await asyncio.sleep(30.0)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize state
    if not MOCK_MODE:
        await update_cached_state()
        task = asyncio.create_task(background_poll_loop())
    yield
    if not MOCK_MODE and 'task' in locals():
        task.cancel()


app = FastAPI(
    title="NUC Pulse",
    lifespan=lifespan,
    docs_url="/docs" if MOCK_MODE else None,
    redoc_url="/redoc" if MOCK_MODE else None,
    openapi_url="/openapi.json" if MOCK_MODE else None,
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; "
        "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
    )
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def root():
    index_file = STATIC_DIR / "index.html"
    if index_file.is_file():
        return FileResponse(index_file)
    return JSONResponse({"status": "running", "dashboard": "NUC Pulse API"})


@app.get("/api/status")
async def get_status(scenario: str = Query(default="nominal")):
    """Instant status snapshot."""
    if MOCK_MODE:
        return get_mock_scenario(scenario)
    return CACHED_STATE or _initializing_state()


@app.get("/api/report")
async def get_diagnostic_report(scenario: str = Query(default="nominal")):
    """Generate a ready-to-paste, sanitized Markdown diagnostic report."""
    state = get_mock_scenario(scenario) if MOCK_MODE else (CACHED_STATE or _initializing_state())
    return {
        "overall_healthy": state.get("overall_healthy", False),
        "attention_count": state.get("attention_count", 0),
        "markdown": build_diagnostic_markdown(state),
    }


@app.get("/api/release")
async def get_release():
    """Running version and its changelog entry, read from CHANGELOG.md."""
    return latest_release(CHANGELOG_PATH) or {"version": None, "date": None, "changes": []}


def _verify_same_origin(request: Request) -> None:
    sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
    if sec_fetch_site and sec_fetch_site not in ("same-origin", "none"):
        raise HTTPException(status_code=403, detail="Cross-origin refresh rejected")

    origin = (request.headers.get("origin") or "").strip()
    host = (request.headers.get("host") or "").strip().lower()
    if origin and host and urlsplit(origin).netloc.lower() != host:
        raise HTTPException(status_code=403, detail="Cross-origin refresh rejected")


@app.post("/api/refresh")
async def force_refresh(request: Request):
    """Force an immediate re-poll."""
    _verify_same_origin(request)
    if not MOCK_MODE:
        if CACHED_STATE and (time.monotonic() - _last_refresh_at) < REFRESH_COOLDOWN_SECONDS:
            return {"refreshed": False, "throttled": True, "mock": False}
        await update_cached_state()
    return {"refreshed": True, "mock": MOCK_MODE}
