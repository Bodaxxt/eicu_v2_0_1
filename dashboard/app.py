"""
ICU Guard v5.0 — Main NiceGUI Dashboard Application
Configures routes, assets, the white presentation theme, and starts WebSocket runtime.
"""

import sys
import io
import os
import secrets
import base64
from typing import Optional
from pathlib import Path
from nicegui import ui, app

if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response, JSONResponse

from dashboard.config import config
from dashboard.pages.patient_selection import patient_selection_page
from dashboard.pages.live_monitor import live_monitor_page
from dashboard.pages.final_assessment import final_assessment_page
from dashboard.pages.hl7_stream import hl7_stream_page
from dashboard.pages.live_prediction import live_prediction_page

# -----------------------------------------------------------------------------
# Static Assets & Styling Mounting
# -----------------------------------------------------------------------------
if config.ASSETS_DIR.exists():
    app.add_static_files("/assets", str(config.ASSETS_DIR))


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Permissive CSP that Plotly and Vue need locally. Not a security boundary; do not expose this server."""
    async def dispatch(self, request: Request, call_next):
        response: Response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src * 'unsafe-inline' 'unsafe-eval' data: blob:; "
            "script-src * 'unsafe-inline' 'unsafe-eval'; "
            "style-src * 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src * data: https://fonts.gstatic.com; "
            "connect-src * ws: wss:; "
            "img-src * data: blob:;"
        )
        return response


class BasicAuthMiddleware(BaseHTTPMiddleware):
    """Optional shared-password gate for hosted demos.

    Set ICU_GUARD_ACCESS_PASSWORD in the host environment. The username is
    ICU_GUARD_ACCESS_USERNAME (default: doctor). /healthz stays public so
    Render can check liveness without receiving the password.
    """
    async def dispatch(self, request: Request, call_next):
        password = os.environ.get("ICU_GUARD_ACCESS_PASSWORD", "")
        if not password or request.url.path == "/healthz":
            return await call_next(request)
        username = os.environ.get("ICU_GUARD_ACCESS_USERNAME", "doctor")
        header = request.headers.get("authorization", "")
        valid = False
        if header.lower().startswith("basic "):
            try:
                decoded = base64.b64decode(header[6:]).decode("utf-8")
                supplied_user, supplied_password = decoded.split(":", 1)
                valid = secrets.compare_digest(supplied_user, username) and secrets.compare_digest(supplied_password, password)
            except Exception:
                valid = False
        if not valid:
            return Response("Authentication required", status_code=401, headers={"WWW-Authenticate": 'Basic realm="ICU Guard demo"'})
        return await call_next(request)


app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(BasicAuthMiddleware)


def init_theme():
    """Initialise the white presentation theme and its motion stylesheet."""
    ui.dark_mode().disable()
    ui.colors(
        primary="#0b2530",
        secondary="#008c95",
        accent="#e63946",
        positive="#178a50",
        negative="#e63946",
        info="#008c95",
        warning="#f2a541",
    )
    ui.add_head_html("""
        <link rel="stylesheet" href="/assets/style.css?v=editorial-instrument-3">
    """)


# -----------------------------------------------------------------------------
# Health check (public; no patient data)
# -----------------------------------------------------------------------------
@app.get("/healthz")
async def healthz():
    return JSONResponse({"status": "ok", "service": "icu-guard", "clinical_use": False})


# -----------------------------------------------------------------------------
# Application Page Routes
# -----------------------------------------------------------------------------
@ui.page("/")
def index():
    """Default Root Page -> Patient Selection Registry."""
    init_theme()
    patient_selection_page()


@ui.page("/patient_selection")
def route_patient_selection():
    """Explicit route for patient selection page."""
    init_theme()
    patient_selection_page()


@ui.page("/simulation")
def route_simulation(patient_id: Optional[str] = None):
    """Synthetic vital-signs generator with rule flags."""
    init_theme()
    live_monitor_page(patient_id=patient_id)


@ui.page("/live_monitor")
def route_live_monitor(patient_id: Optional[str] = None):
    """Same synthetic simulation."""
    init_theme()
    live_monitor_page(patient_id=patient_id)


@ui.page("/final_assessment")
def route_final_assessment(patient_id: Optional[str] = None):
    """Model scores and rule flags for one historical record."""
    init_theme()
    final_assessment_page(patient_id=patient_id)


@ui.page("/hl7_stream")
def route_hl7_stream():
    """HL7 sample messages parsed locally; nothing connected."""
    init_theme()
    hl7_stream_page()


@ui.page("/live_prediction")
def route_live_prediction(patient_id: Optional[str] = None):
    """One fixed synthetic scenario, replayed."""
    init_theme()
    live_prediction_page(patient_id=patient_id)


def _storage_secret() -> str:
    """
    Return the NiceGUI storage secret from the environment.

    The previously hard-coded value was published in git history and must be
    treated as compromised; it is not reused here in any form.

    - Normal use: set ICU_GUARD_STORAGE_SECRET (see .env.example). Generate
      one with: python -c "import secrets; print(secrets.token_hex(32))"
    - Local development only: set ICU_GUARD_ALLOW_EPHEMERAL_SECRET=1 to use a
      random per-process secret. Sessions will not survive a restart, and
      this mode must never be used for any shared or production deployment.
    - Otherwise the app refuses to start, rather than falling back silently
      to a known secret.
    """
    secret = os.environ.get("ICU_GUARD_STORAGE_SECRET", "").strip()
    if secret:
        return secret
    if os.environ.get("ICU_GUARD_ALLOW_EPHEMERAL_SECRET", "").strip() == "1":
        print(
            "WARNING: ICU_GUARD_STORAGE_SECRET is not set; using a random "
            "ephemeral secret for this process only (local development). "
            "Sessions will not survive a restart."
        )
        return secrets.token_hex(32)
    raise RuntimeError(
        "ICU_GUARD_STORAGE_SECRET is not set. Generate one with "
        "'python -c \"import secrets; print(secrets.token_hex(32))\"' and "
        "put it in your environment (see .env.example), or set "
        "ICU_GUARD_ALLOW_EPHEMERAL_SECRET=1 for local development only."
    )


def main():
    """Entry point to start the NiceGUI application server."""
    print("=" * 70)
    print(" ICU GUARD v5.0 — RESEARCH PROTOTYPE DASHBOARD (not for clinical use)")
    print(f" URL: http://{config.HOST}:{config.PORT}")
    print("=" * 70)

    ui.run(
        title=config.APP_TITLE,
        host=config.HOST,
        port=config.PORT,
        dark=config.DARK_MODE,
        reload=config.RELOAD,
        storage_secret=_storage_secret(),
    )


if __name__ in {"__main__", "__mp_main__"}:
    main()
